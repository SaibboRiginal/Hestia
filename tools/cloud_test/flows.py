#!/usr/bin/env python3
"""Real-run flows on the cloud test bench: what Marko would do by hand, driven through the real doors.

  python tools/cloud_test.py flows            # after `all` (stack up): every flow, report + screenshots
  python tools/cloud_test.py flows hygieia    # only the named areas (hercules hygieia wardrobe hermes …)

Doors used, like the clients do:
- module APIs through the WebUI plugin proxy  (/api/webui/plugins/<module>/call/<path> → Hub → module → Archive)
- chat through Oracle /api/chat with the fake LLM's scripted tools (`#tool name {args}`) → Hestia-MCP → module
- notifications through the WebUI inbox (/api/webui/notifications → Hermes) and its answer buttons
- pages through Chromium (Playwright) on the real WebUI, desk and phone
Every run creates its own data with a «Banco» prefix; nothing is deleted from the volumes.
Output: .cloud-test/flows.md + .cloud-test/flows/*.png. SPEC: docs/work/2026-10-19-bench-real-runs/SPEC.md
"""
from __future__ import annotations

import base64
import json
import os
import re
import struct
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".cloud-test"
SHOTS = OUT / "flows"
WEBUI = "http://localhost:19015"
ORACLE = "http://localhost:19004"
HUB = "http://localhost:19001"
THEMIS = "http://localhost:19016"
MCP = "http://localhost:19013"
RUN = datetime.now().strftime("%H%M%S")
TODAY = date.today()


# ── plumbing ─────────────────────────────────────────────────────────────────

def http(method: str, url: str, body=None, timeout: float = 30.0, headers: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw, status = resp.read().decode("utf-8", "replace"), resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read().decode("utf-8", "replace"), exc.code
    except (urllib.error.URLError, OSError) as exc:
        return 0, str(exc)
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


class Fail(Exception):
    pass


_UI: dict | None = None


def ui(text: str) -> str:
    """A WebUI text as the page shows it: the English source in the stack's language (/api/webui/i18n)."""
    global _UI
    if _UI is None:
        code, out = http("GET", f"{WEBUI}/api/webui/i18n", timeout=10)
        _UI = (out.get("messages") or {}) if code == 200 and isinstance(out, dict) else {}
    return _UI.get(text) or text


def need(cond, msg: str):
    if not cond:
        raise Fail(msg)
    return cond


def api(module: str, method: str, path: str, body=None, query: dict | None = None, ok: tuple = (200, 201)):
    """Call a module like its WebUI plugin does (host.api)."""
    url = f"{WEBUI}/api/webui/plugins/{module}/call/{path.lstrip('/')}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    code, out = http(method, url, body)
    if ok and code not in ok:
        raise Fail(f"{method} {path} → {code} {str(out)[:300]}")
    return out


def hub(service: str, method: str, path: str, body=None, query: dict | None = None) -> tuple[int, object]:
    """Service → service door (what a module does): POST {HUB}/api/route/<svc>/<path> with the envelope."""
    env = {"method": method, **({"body": body} if body is not None else {}), **({"query": query} if query else {})}
    code, out = http("POST", f"{HUB}/api/route/{service}/{path.lstrip('/')}", env)
    if code != 200 or not isinstance(out, dict):
        return code, out
    return out.get("status_code", 0), out.get("payload")


def chat(message: str, session: str = "", mode: str = "") -> dict:
    """Oracle chat (NDJSON). Returns {reply, tools:[{tool, ok, preview}], events}."""
    body = {"message": message, "session_id": session or f"banco-{RUN}", "client": "webui"}
    if mode:
        body["mode"] = mode
    req = urllib.request.Request(f"{ORACLE}/api/chat", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    events = []
    with opener.open(req, timeout=180) as resp:
        for line in resp:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    final = next((e for e in reversed(events) if e.get("type") == "final"), {})
    tools = [{"tool": e.get("tool"), "ok": (e.get("metadata") or {}).get("ok"), "preview": e.get("content", "")}
             for e in events if e.get("type") == "thinking" and e.get("action") == "tool_result"]
    return {"reply": final.get("reply", ""), "tools": tools, "events": events}


def inbox(source: str = "", filter_: str = "all", limit: int = 50) -> list[dict]:
    q = {"filter": filter_, "limit": limit, **({"source": source} if source else {})}
    code, out = http("GET", f"{WEBUI}/api/webui/notifications?" + urllib.parse.urlencode(q))
    need(code == 200, f"inbox → {code} {str(out)[:200]}")
    return out.get("items", out) if isinstance(out, dict) else out


def answer(nid: str, action_id: str) -> tuple[int, object]:
    return http("POST", f"{WEBUI}/api/webui/notifications/{nid}/answer", {"actionId": action_id})


def png(color=(200, 60, 60), size=64) -> str:
    """A small solid PNG as data URL (a 'photo' for pieces and products)."""
    raw = b"".join(b"\x00" + bytes(color) * size for _ in range(size))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(data).decode()


# ── report ───────────────────────────────────────────────────────────────────

RESULTS: list[dict] = []


def step(area: str, name: str):
    """Decorator-ish runner: step(area, name)(fn) → records ok/fail/detail; returns fn's value or None."""
    def run(fn):
        t0 = time.time()
        try:
            out = fn()
            detail = out if isinstance(out, str) else ""
            RESULTS.append({"area": area, "name": name, "ok": True, "detail": detail, "ms": int((time.time() - t0) * 1000)})
            print(f"✅ [{area}] {name} {detail[:160]}", flush=True)
            return out
        except Exception as exc:  # noqa: BLE001 — a failing step is a finding, never a crash
            msg = str(exc) if isinstance(exc, Fail) else f"{exc.__class__.__name__}: {exc}"
            if not isinstance(exc, Fail):
                traceback.print_exc()
            RESULTS.append({"area": area, "name": name, "ok": False, "detail": msg[:600], "ms": int((time.time() - t0) * 1000)})
            print(f"❌ [{area}] {name}: {msg[:400]}", flush=True)
            return None
    return run


def write_report(notes: list[str]) -> Path:
    lines = [f"# Real runs on the bench — {datetime.now():%Y-%m-%d %H:%M}", "",
             f"Steps: {sum(r['ok'] for r in RESULTS)} ✅ · {sum(not r['ok'] for r in RESULTS)} ❌", ""]
    area = None
    for r in RESULTS:
        if r["area"] != area:
            area = r["area"]
            lines += ["", f"## {area}", ""]
        lines.append(f"- {'✅' if r['ok'] else '❌'} {r['name']}" + (f" — {r['detail']}" if r["detail"] else ""))
    if notes:
        lines += ["", "## Note", ""] + [f"- {n}" for n in notes]
    OUT.mkdir(exist_ok=True)
    path = OUT / "flows.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ── Hercules (Training) ──────────────────────────────────────────────────────

def flow_hercules(ctx: dict) -> None:
    A = "Training (Hercules)"
    M = "hercules"

    def pick(q: str) -> str:
        items = api(M, "GET", "api/hercules/exercises", query={"q": q, "limit": 5})["items"]
        return need(items, f"exercise «{q}» not found")[0]["id"]

    def template():
        bench, row = pick("panca piana"), pick("row")
        for old in api(M, "GET", "api/hercules/templates")["items"]:  # earlier runs: Home shows at most 6 favourites
            if str(old.get("name", "")).startswith("Banco Push "):
                api(M, "DELETE", f"api/hercules/templates/{old['id']}")
        t = api(M, "POST", "api/hercules/templates", {"name": f"Banco Push {RUN}", "favorite": True, "items": [
            {"exercise_id": bench, "rest_seconds": 120, "sets": [{"reps_min": 6, "reps_max": 8, "weight_kg": 60}] * 3},
            {"exercise_id": row, "sets": [{"reps_min": 8, "reps_max": 12}] * 3}]})
        ctx["tpl"], ctx["bench"], ctx["row"] = t["id"], bench, row
        need(len(t.get("items") or []) == 2, f"template with {len(t.get('items') or [])} items")
        return f"template {t['name']} with 2 exercises"
    act = api(M, "GET", "api/hercules/sessions/active")["session"]
    if act:   # a previous run left one open: the real UI would offer «Resume» or «Discard»
        api(M, "POST", f"api/hercules/sessions/{act['id']}/discard")
    step(A, "Create a template (2 exercises, 3 sets)")(template)
    if "tpl" not in ctx:
        return

    def session():
        s = api(M, "POST", "api/hercules/sessions", {"template_id": ctx["tpl"]})
        sid = s.get("id") or s.get("session", {}).get("id")
        need(sid, f"no session id: {str(s)[:200]}")
        ctx["sid"] = sid
        for w, r in ((60, 8), (60, 8), (62.5, 6)):
            api(M, "POST", f"api/hercules/sessions/{sid}/sets", {"exercise_id": ctx["bench"], "weight_kg": w, "reps": r})
        for r in (10, 10, 9):
            api(M, "POST", f"api/hercules/sessions/{sid}/sets", {"exercise_id": ctx["row"], "weight_kg": 40, "reps": r})
        act = api(M, "GET", "api/hercules/sessions/active")["session"]
        need(act and act["id"] == sid, "the active session is not the one just started")
        fin = api(M, "POST", f"api/hercules/sessions/{sid}/finish", {"perceived_effort": 7})
        det = api(M, "GET", f"api/hercules/sessions/{sid}")
        sets = sum(len(b.get("sets") or []) for b in det.get("blocks") or [])
        need(sets == 6, f"{sets} sets saved instead of 6")
        need(det.get("status") == "done", f"status {det.get('status')}")
        return f"6 sets saved, session closed: {str(det.get('summary'))[:120]} · PR {len(det.get('prs') or [])}"
    step(A, "Live workout: start, 6 sets, finish")(session)

    def last_time():
        det = api(M, "GET", f"api/hercules/exercises/{ctx['bench']}")
        hist = json.dumps(det)[:20000]
        need("62.5" in hist or "62,5" in hist, "the exercise detail does not show the 62.5 kg set")
        t = api(M, "GET", f"api/hercules/templates/{ctx['tpl']}")
        text = json.dumps(t)
        need("last" in text or "suggest" in text, "the template has no «last time» or suggestions")
        return "exercise detail and template with last time/suggestion"
    step(A, "«Last time» and suggestion for the next one")(last_time)

    def records():
        r = api(M, "GET", "api/hercules/records", query={"exercise_id": ctx["bench"]})
        st = api(M, "GET", "api/hercules/stats", query={"per": "week", "count": 4})
        need(r, "no record")
        return f"bench record: {str(r)[:120]} · stats keys {sorted(st)[:6]}"
    step(A, "Records and statistics")(records)

    def offline_sync():
        boot = api(M, "GET", "api/hercules/bootstrap", query={"days": 30})
        cursor = boot.get("cursor") or 0
        sid = f"bancooffline{RUN}"
        started = datetime.now().astimezone().replace(microsecond=0).isoformat()
        ops = [{"op_id": "o0", "kind": "session", "id": sid,
                "fields": {"name": "Banco offline", "status": "active", "started_at": started, "template_id": ctx["tpl"],
                         "exercises": [{"id": "se1", "exercise_id": ctx["bench"], "position": 0}]}}]
        for i in range(3):
            ops.append({"op_id": f"o{i + 1}", "kind": "set", "id": f"{sid}s{i}", "fields": {
                "session_id": sid, "session_exercise_id": "se1", "exercise_id": ctx["bench"], "weight_kg": 50,
                "reps": 10, "position": i, "completed": True}})
        out1 = api(M, "POST", "api/hercules/sync", {"device_id": "banco-phone", "cursor": cursor, "ops": ops})
        out2 = api(M, "POST", "api/hercules/sync", {"device_id": "banco-phone", "cursor": cursor, "ops": ops})  # retry
        api(M, "POST", f"api/hercules/sessions/{sid}/finish", {})
        det = api(M, "GET", f"api/hercules/sessions/{sid}")
        sets = sum(len(b.get("sets") or []) for b in det.get("blocks") or [])
        need(sets == 3, f"after two equal syncs there are {sets} sets (3 expected: no duplicates)")
        return f"syncs applied {str(out1.get('applied', out1))[:60]} / repeated {str(out2.get('applied', out2))[:60]}, 3 sets, no duplicate"
    step(A, "Offline → online: repeated sync without duplicates")(offline_sync)

    def quick():
        chips = api(M, "GET", "api/hercules/quick/templates")
        items = chips.get("items", chips) if isinstance(chips, dict) else chips
        need(any(c.get("id") == ctx["tpl"] for c in items), "the favourite template is not among the Home chips")
        out = api(M, "POST", f"api/hercules/quick/{ctx['tpl']}", {})
        api(M, "DELETE", f"api/hercules/quick/{ctx['tpl']}")
        return f"«{out.get('label')}» and Undo"
    step(A, "Home: «Mark done» with one tap + Undo")(quick)

    def adapt_chat():
        r = chat("Oggi sono a pezzi e ho 30 minuti #tool fitness_adapt_today "
                 + json.dumps({"energy": 1, "time_minutes": 30, "template_id": ctx["tpl"]}))
        need(r["tools"] and r["tools"][0]["tool"] == "fitness_adapt_today", f"tools called: {r['tools']}")
        need(r["tools"][0]["ok"], f"fitness_adapt_today failed: {r['tools'][0]['preview'][:300]}")
        prev = r["tools"][0]["preview"]
        ctx["adapt_preview"] = prev
        return f"adapted plan: {prev[:200]}"
    step(A, "Chat «I'm worn out, 30 minutes» → fitness_adapt_today")(adapt_chat)

    def apply_restore():
        ad = api(M, "POST", "api/hercules/adapt", {"energy": 1, "time_minutes": 30, "template_id": ctx["tpl"]})
        aid = need(ad.get("id") or ad.get("adaptation_id"), f"no adaptation id: {str(ad)[:200]}")
        ap = api(M, "POST", f"api/hercules/adapt/{aid}/apply")
        sid = ap.get("session_id") or ap.get("id")
        planned = sum(len(e.get("planned") or []) for e in ap.get("exercises") or [] if not e.get("skipped"))
        rs = api(M, "POST", "api/hercules/restore", {"session_id": sid})
        restored = sum(len(e.get("planned") or []) for e in rs.get("exercises") or [] if not e.get("skipped"))
        need(restored > planned, f"«restore» does not put back the removed sets: {planned} → {restored}")
        api(M, "POST", f"api/hercules/sessions/{sid}/discard")
        need(not rs.get("adaptation_id"), "after «restore» the session is still adapted")
        return f"planned sets: adapted {planned} → restored {restored}"
    step(A, "Adaptation: apply and «restore»")(apply_restore)

    def body_goal():
        api(M, "POST", "api/hercules/measurements", {"kind": "bodyweight", "value": 78.4})
        g = api(M, "POST", "api/hercules/goals", {"scope": "any", "times": 3, "per": "week", "label": "Banco 3/settimana"})
        s = api(M, "GET", "api/hercules/summary")
        return f"weight + goal {g.get('label')} · summary: {s.get('text', '')[:100]}"
    step(A, "Weight, goal «3 times a week», summary")(body_goal)


# ── Hygieia (Self care) ──────────────────────────────────────────────────────

def flow_hygieia(ctx: dict) -> None:
    A = "Self care (Hygieia)"
    M = "hygieia"
    P = "api/selfcare"

    def products():
        t0 = time.time()
        cleanser = api(M, "POST", f"{P}/products", {"name": f"Banco Detergente schiumoso {RUN}", "brand": "CeraVe",
                                                    "areas": ["face"], "category": "cleanser", "size": 236,
                                                    "pao_months": 12, "status": "in_use"})
        secs = time.time() - t0
        need(cleanser.get("opened_at") == TODAY.isoformat(), f"opened_at {cleanser.get('opened_at')} (today expected)")
        need(cleanser.get("expires_at") or cleanser.get("pao_expires_at") or "pao" in json.dumps(cleanser),
             "no PAO countdown")
        ret = api(M, "POST", f"{P}/products", {"name": f"Banco Siero retinolo {RUN}", "brand": "Banco", "areas": ["face"],
                                               "category": "serum", "actives": ["retinol"], "status": "in_use"})
        aha = api(M, "POST", f"{P}/products", {"name": f"Banco Tonico glicolico {RUN}", "brand": "Banco", "areas": ["face"],
                                               "category": "toner", "actives": ["aha_glycolic"], "status": "in_use"})
        ctx.update(cleanser=cleanser["id"], retinol=ret["id"], aha=aha["id"])
        return f"3 products; the first saved in {secs:.1f} s, opened today, PAO 12 months"
    step(A, "Add products (cleanser with PAO, retinol, AHA)")(products)
    if "retinol" not in ctx:
        return

    def routine():
        r = api(M, "POST", f"{P}/routines", {"name": f"Banco Viso sera {RUN}", "areas": ["face"], "slot": "evening",
                                             "cadence": {"mode": "daily"}, "reminder": True, "steps": [
            {"product_id": ctx["cleanser"]},
            {"product_id": ctx["retinol"], "cadence": {"mode": "target", "times": 3, "per": "week"}},
            {"product_id": ctx["aha"], "cadence": {"mode": "target", "times": 1, "per": "week"}}]})
        ctx["routine"] = r["id"]
        warn = json.dumps(r.get("warnings") or r.get("conflicts") or r.get("check") or "")
        ck = api(M, "GET", f"{P}/check", query={"routine_id": r["id"]})
        text = json.dumps(ck, ensure_ascii=False)
        need("AHA" in text or "aha" in text, f"selfcare_check does not warn about retinol+AHA: {text[:300]}")
        return f"routine with 3 steps; warning: {(warn if warn not in ('""', '[]') else text)[:160]}"
    step(A, "Routine «Evening face»: retinol 3/week, AHA 1/week, conflict warning")(routine)
    if "routine" not in ctx:
        return

    def retinol_evening():
        api(M, "POST", f"{P}/routines/{ctx['routine']}/done", {"steps": None})
        plan = api(M, "GET", f"{P}/routines/{ctx['routine']}/plan", query={"date": TODAY.isoformat()})
        text = json.dumps(plan, ensure_ascii=False)
        steps = plan.get("steps") or []
        aha = next((s for s in steps if (s.get("product") or {}).get("id") == ctx["aha"]), {})
        need(aha, f"AHA step missing in the plan: {text[:300]}")
        need(not aha.get("include") and "retinol" in (aha.get("reason") or ""),
             f"AHA: include={aha.get('include')} state={aha.get('state')} reason «{aha.get('reason')}»")
        return f"AHA after the retinol evening: {aha.get('state')} · {aha.get('reason') or aha.get('hint')}"
    step(A, "After the retinol evening the AHA says «not today»")(retinol_evening)

    def versions():
        old = api(M, "GET", f"{P}/routines/{ctx['routine']}")
        api(M, "PUT", f"{P}/routines/{ctx['routine']}", {"steps": (old.get("steps") or [])[:2], "reason": "bench: AHA removed"})
        new = api(M, "GET", f"{P}/routines/{ctx['routine']}")
        vers = new.get("versions") or new.get("history") or []
        per = api(M, "GET", f"{P}/period", query={"date": TODAY.isoformat()})
        need(len(vers) >= 2 or new.get("version", 1) >= 2, f"no new version: {json.dumps(new)[:300]}")
        api(M, "POST", f"{P}/routines/{ctx['routine']}/undo")
        return f"versions {len(vers) or new.get('version')}, today's period: {str(per)[:100]}; undone"
    step(A, "Changing the routine creates a version (+ «as it was» in the period, undo)")(versions)

    def quick_and_streak():
        chips = api(M, "GET", f"{P}/quick/routines")
        items = chips.get("items", chips) if isinstance(chips, dict) else chips
        need(any(c.get("id") == ctx["routine"] for c in items), f"routine not among the Home chips: {str(items)[:200]}")
        out = api(M, "POST", f"{P}/quick/product/{ctx['cleanser']}", {})
        api(M, "DELETE", f"{P}/quick/product/{ctx['cleanser']}")
        st = api(M, "GET", f"{P}/stats", query={"days": 30})
        return f"«{out.get('label')}» + Undo; stats keys {sorted(st)[:6]}"
    step(A, "Home: one tap on product and routine, Undo, statistics")(quick_and_streak)

    def tools_chat():
        r = chat("cosa uso stasera? #tool selfcare_today {}")
        need(r["tools"] and r["tools"][0]["ok"], f"selfcare_today: {r['tools']}")
        r2 = chat("ho finito il detergente #tool selfcare_product_update "
                  + json.dumps({"product": ctx["cleanser"], "status": "finished"}))
        need(r2["tools"] and r2["tools"][0]["ok"], f"selfcare_product_update: {r2['tools'][:1]}")
        p = api(M, "GET", f"{P}/products/{ctx['cleanser']}")
        need(p.get("status") == "finished", f"after the chat the cleanser is «{p.get('status')}»")
        shop = api(M, "GET", f"{P}/shopping")
        in_shop = ctx["cleanser"] in json.dumps(shop)
        return f"tonight: {r['tools'][0]['preview'][:90]} · cleanser finished (UI: {p.get('status')}), shopping list: {in_shop}"
    step(A, "Chat «what do I use tonight?» / «I finished the cleanser» → tools → UI")(tools_chat)

    def reminder_chain():
        code, _ = http("PUT", f"{THEMIS}/api/settings/key/hygieia.reminder.enabled", {"value": True, "actor": "banco"})
        need(code == 200, f"Themis does not accept hygieia.reminder.enabled → {code}")
        time.sleep(2)                       # the module gets the new value right after
        r = api(M, "POST", f"{P}/routines", {"name": f"Banco Crema mani {RUN}", "areas": ["hands"], "slot": "anytime",
                                             "cadence": {"mode": "daily"}, "reminder": True,
                                             "steps": [{"label": "crema mani"}]})
        ctx["hands"] = r["id"]
        key = f"selfcare.reminder.{r['id']}"
        out = api(M, "POST", f"{P}/reminders/run")
        mine = [i for i in out.get("items", []) if i.get("routine_id") == r["id"]]
        need(mine and mine[0].get("send"), f"the job does not send the reminder for a daily routine to do: {out}")
        again = api(M, "POST", f"{P}/reminders/run")
        twice = [i for i in again.get("items", []) if i.get("routine_id") == r["id"]]
        need(twice and not twice[0].get("send"), f"second round on the same day: {twice}")
        time.sleep(2)
        live = [n for n in inbox() if r["id"] in json.dumps(n.get("link") or {})]
        need(len(live) == 1, f"notifications for the routine in the WebUI inbox: {len(live)}")
        ctx["hands_key"], ctx["hands_note"] = key, live[0]
        return f"1 reminder sent, the second round says «{twice[0].get('why')}», 1 notification in the WebUI inbox"
    step(A, "Reminder (switch on in Themis): one send a day, notification in the WebUI")(reminder_chain)
    if "hands_key" in ctx:
        hermes_chain(A, M, ctx["hands"], ctx["hands_key"], ctx["hands_note"])


def hermes_chain(A: str, module: str, rid: str, key: str, first: dict) -> None:
    """Hermes `replaces` (SPEC 2026-10-17-hermes-repeat-notifications §4) on a real module reminder: the next two
    days are emulated by sending the same thread again through the Hub, as the module job would."""
    from_module = {"event_type": "service.action_required", "domain": "system", "entity_id": key, "payload": {
        "kind": "selfcare.reminder", "service": module, "source": module, "domain": "selfcare", "_source": module,
        "_title": "Self care", "target": "owner", "replaces": key, "level": "info", "_message": first.get("message"),
        "_actions": [
            {"id": "done", "label": "Done", "style": "primary", "service": module, "method": "POST",
             "path": f"/api/selfcare/quick/routine/{rid}", "body": {"source": "reminder_button"}, "resolves": True},
            {"id": "skip", "label": "Skip", "service": module, "method": "POST",
             "path": f"/api/selfcare/routines/{rid}/skip", "body": {"source": "reminder_button"}}],
        "_link": {"module": module, "page": f"routine/{rid}"}}}

    def three_days():
        for _ in range(2):
            code, out = hub("hermes", "POST", "api/events/ingest", from_module)
            need(code == 200, f"ingest → {code} {str(out)[:200]}")
            time.sleep(1)
        live = [n for n in inbox() if rid in json.dumps(n.get("link") or {}) and n.get("pending")]
        need(len(live) == 1, f"live notifications {len(live)} (1 expected)")
        rep = json.dumps(live[0].get("repeat"), ensure_ascii=False)
        need("2" in rep, f"«skipped» counter missing: repeat={rep}")
        code, out = answer(first["id"], "done")
        need(code == 409, f"the button on the replaced notification answers {code} (409 expected): {str(out)[:200]}")
        hermes_chain.live = live[0]
        return f"1 live notification, repeat={rep}; button on the old one → 409"
    step(A, "Hermes: same reminder for 3 days → one notification «Skipped 2 times», the old one says «already replaced»")(three_days)
    live = getattr(hermes_chain, "live", None)
    if not live:
        return

    def done_button():
        code, out = answer(live["id"], "done")
        need(code == 200, f"Done → {code} {str(out)[:300]}")
        logs = api(module, "GET", "api/selfcare/logs", query={"routine_id": rid, "days": 2})["items"]
        need(any(l.get("status") == "done" for l in logs), "after «Done» the routine is not done today")
        code, _ = hub("hermes", "POST", "api/events/ingest", from_module)
        time.sleep(1)
        fresh = [n for n in inbox() if rid in json.dumps(n.get("link") or {}) and n.get("pending")]
        need(len(fresh) == 1 and not fresh[0].get("repeat"), f"after Done the chain does not start again from zero: {fresh[:1]}")
        return f"«Done» run by the module ({str(out)[:80]}), routine done, the next reminder starts from zero"
    step(A, "Hermes: «Done» closes the chain and logs the routine")(done_button)


# ── Wardrobe ───────────────────────────────────────────────────────────────

def flow_wardrobe(ctx: dict) -> None:
    A = "Wardrobe"
    M = "wardrobe"
    P = "api/wardrobe"

    def pieces():
        made = {}
        spec = [("shirt", "Camicia azzurra", ["light_blue"], 2, 3, ["office"], (120, 170, 230)),
                ("polo", "Polo bianca", ["white"], 2, 2, ["casual"], (240, 240, 240)),
                ("longsleeve", "Maglia righe", ["blue"], 2, 2, ["office"], (60, 80, 160)),
                ("trousers", "Pantaloni grigi lana", ["gray"], 3, 4, ["office"], (120, 120, 120)),
                ("sweater", "Maglione blu scuro", ["blue"], 4, 3, ["office", "casual"], (20, 30, 80)),
                ("raincoat", "Impermeabile nero", ["black"], 3, 3, ["office", "casual"], (10, 10, 10)),
                ("coat", "Cappotto pesante antracite", ["gray"], 5, 4, ["office"], (50, 50, 55)),
                ("boots", "Stivaletti marroni", ["brown"], 3, 3, ["office", "casual"], (110, 70, 30)),
                ("sandals", "Sandali estivi", ["beige"], 1, 1, ["casual"], (230, 210, 170))]
        for cat, name, colors, warmth, formality, occ, rgb in spec:
            seasons = ["summer"] if cat == "sandals" else ["autumn", "winter", "spring"]
            body = {"name": f"Banco {name} {RUN}", "category": cat, "colors": colors, "warmth": warmth,
                    "formality": formality, "occasions": occ, "seasons": seasons,
                    **({"weather": {"rain_ok": cat != "sandals"}} if cat in ("raincoat", "boots", "sandals") else {})}
            if cat == "shirt":
                body["photo"] = {"name": "shirt.png", "mime": "image/png", "data_b64": png(rgb).split(",", 1)[1]}
            made[cat] = api(M, "POST", f"{P}/pieces", body)
        ctx["w"] = {k: v["id"] for k, v in made.items()}
        shirt = made["shirt"]
        need(shirt.get("photos"), f"the shirt has no photo: {str(shirt)[:200]}")
        ph = shirt["photos"][0]
        pid = ph.get("id") if isinstance(ph, dict) else ph
        code = http("GET", f"{WEBUI}/api/webui/plugins/wardrobe/image?" + urllib.parse.urlencode(
            {"path": f"{P}/files/{pid}?size=thumb"}))[0]
        need(code == 200, f"the thumbnail through the WebUI answers {code}")
        kinds = []                    # the size asked must reach the module: the original is a JPEG, the small ones WebP
        for size in ("thumb", "original"):
            url = f"{WEBUI}/api/webui/plugins/wardrobe/image?" + urllib.parse.urlencode({"path": f"{P}/files/{pid}?size={size}"})
            with urllib.request.urlopen(url, timeout=30) as r:
                kinds.append(r.headers.get_content_type())
        need(kinds[0] != kinds[1], f"the WebUI ignores the size of the photo: {kinds}")
        return f"{len(made)} pieces in a few seconds, the shirt with photo (thumbnail served by the WebUI)"
    step(A, "Add pieces (one with photo) and see the thumbnail")(pieces)
    if "w" not in ctx:
        return
    w = ctx["w"]

    def filters():
        found = api(M, "GET", f"{P}/pieces", query={"category": "shirt", "season": "autumn", "q": "light_blue"})
        need(any(i["id"] == w["shirt"] for i in found.get("items") or []), "category/season/text filter does not find the shirt")
        sem = chat("trova la giacca pesante scura #tool wardrobe_search " + json.dumps({"query": "giacca pesante scura"}))
        need(sem["tools"] and sem["tools"][0]["ok"], f"wardrobe_search: {sem['tools'][:1]}")
        hit = f"Cappotto pesante antracite {RUN}" in sem["tools"][0]["preview"]
        return f"filters ok · semantic search through chat run; finds the coat: {hit} (with the fake LLM the embeddings are random)"
    step(A, "Filters and search «heavy dark jacket» (chat → wardrobe_search)")(filters)

    def suggest():
        api(M, "PATCH", f"{P}/pieces/{w['coat']}", {"status": "laundry"})
        out = api(M, "POST", f"{P}/suggest", {"occasion": "office", "temp_c": 8, "rain": True, "count": 3,
                                              "date": (TODAY + timedelta(days=1)).isoformat()})
        items = out.get("items") or out.get("suggestions") or []
        need(len(items) == 3, f"{len(items)} suggestions instead of 3: {str(out)[:300]}")
        need(out.get("occasion") == "office", f"«ufficio» does not become the vocabulary occasion «office»: {out.get('occasion')}")
        text = json.dumps(items, ensure_ascii=False)
        need(w["coat"] not in text, "suggested the coat that is in the laundry")
        need(w["sandals"] not in text, "suggested the summer sandals with 8 degrees and rain")
        why = items[0].get("reasons") or items[0].get("why") or ""
        r = chat("Cosa mi metto domani per ufficio, 8 gradi, pioggia #tool wardrobe_suggest "
                 + json.dumps({"occasion": "office", "temp_c": 8, "rain": True}))
        need(r["tools"] and r["tools"][0]["ok"], f"wardrobe_suggest from the chat: {r['tools'][:1]}")
        api(M, "PATCH", f"{P}/pieces/{w['coat']}", {"status": "active"})
        return f"{len(items)} suggestions without laundry or sandals; reasons: {str(why)[:120]}"
    step(A, "«What do I wear tomorrow, office, 8 degrees, rain» (API and chat)")(suggest)

    def outfit_and_worn():
        o = api(M, "POST", f"{P}/outfits", {"name": f"Banco Ufficio pioggia {RUN}", "rating": 4, "favorite": True,
                                            "slots": [{"slot": "top", "piece_id": w["shirt"]},
                                                      {"slot": "mid", "piece_id": w["sweater"]},
                                                      {"slot": "outer", "piece_id": w["raincoat"]},
                                                      {"slot": "bottom", "piece_id": w["trousers"]},
                                                      {"slot": "shoes", "piece_id": w["boots"]}]})
        ctx["outfit"] = o["id"]
        chips = api(M, "GET", f"{P}/quick/outfits")
        items = chips.get("items", chips) if isinstance(chips, dict) else chips
        need(any(c.get("id") == o["id"] for c in items), f"the favourite outfit is not among the Home chips: {str(items)[:200]}")
        out = api(M, "POST", f"{P}/quick/{o['id']}", {})
        shirt = api(M, "GET", f"{P}/pieces/{w['shirt']}")
        need(str(shirt.get("last_worn") or shirt.get("stats", {}).get("last_worn") or "").startswith(TODAY.isoformat()),
             f"the shirt is not worn today: {str({k: shirt.get(k) for k in ('last_worn', 'stats')})[:200]}")
        return f"outfit of 5 pieces, «{out.get('label', out)}» with one tap, last use updated"
    step(A, "Outfit by slot, «Worn» with one tap from Home")(outfit_and_worn)

    def donate():
        api(M, "PATCH", f"{P}/pieces/{w['raincoat']}", {"status": "donated"})
        o = api(M, "GET", f"{P}/outfits/{ctx['outfit']}")
        flag = json.dumps(o, ensure_ascii=False)
        need(o.get("complete") is False, f"the outfit is not «to review» (complete={o.get('complete')}): {flag[:200]}")
        return "outfit marked «to review» after giving away the raincoat"
    step(A, "Giving a piece away marks its outfits «to review»")(donate)

    def stats_and_packing():
        st = api(M, "GET", f"{P}/stats")
        need(st, "empty statistics")
        pk = api(M, "POST", f"{P}/collections/packing", {"name": f"Banco Milano {RUN}", "from": TODAY.isoformat(),
                                                         "to": (TODAY + timedelta(days=2)).isoformat(),
                                                         "occasion": "office", "temp_c": 9, "rain": True})
        n = len(pk.get("piece_ids") or pk.get("items") or [])
        need(n >= 3, f"suitcase with {n} pieces: {str(pk)[:300]}")
        code, mc = http("GET", "http://localhost:19017/api/module/context")
        return f"stats keys {sorted(st)[:6]} · suitcase with {n} items · context: {str((mc or {}).get('text', mc))[:90]}"
    step(A, "Statistics, suitcase for 3 days, context for the assistant")(stats_and_packing)


# ── System: agenda, presence, settings, plugins, external MCP ────────────────

def setting(key: str, value) -> tuple[int, object]:
    """Like the WebUI settings panel (actor = webui)."""
    return http("PUT", f"{WEBUI}/api/webui/central-settings/key/{key}", {"value": value})


def flow_agenda(ctx: dict) -> None:
    A = "Reminders and agenda (Chronos)"

    def registered():
        items = api("chronos", "GET", "api/agenda/items")["items"]
        keys = {i["key"] for i in items}
        want = {"hercules.reminder", "hygieia.planner", "hygieia.alerts", "wardrobe.reminder", "wardrobe.review"}
        need(want <= keys, f"missing in the agenda: {sorted(want - keys)}")
        return f"{len(items)} rules; the new modules registered {', '.join(sorted(want))}"
    step(A, "The modules register their jobs in the assistant agenda")(registered)

    def run_now():
        out = api("chronos", "POST", "api/agenda/items/hygieia.planner/run")
        time.sleep(3)
        runs = api("chronos", "GET", "api/agenda/runs", query={"owner": "hygieia", "limit": 5})
        rows = runs.get("items") or runs.get("runs") or []
        need(rows, f"no run recorded: {str(runs)[:300]}")
        last = rows[0]
        need(last.get("status") == "ok", f"last hygieia run: {str(last)[:300]}")
        return f"«Run now» → {str(out)[:80]}; run {last.get('key') or last.get('item_key')} {last.get('status')}"
    step(A, "«Run now» of hygieia.planner from Chronos → run ok")(run_now)


RESTING = ("idle", "sleep", "deep_sleep")      # the same silence has another name at night


def flow_presence(ctx: dict) -> None:
    A = "Assistant presence"

    def awake_from_chat():
        chat("ciao, sono qui")
        st = http("GET", f"{WEBUI}/api/webui/presence")[1]
        need(isinstance(st, dict) and st.get("base") == "awake", f"after the chat the state is {str(st)[:200]}")
        return f"{st.get('emoji')} {st.get('label')} · effects {st.get('effects')}"
    step(A, "Chat → state «Awake» (WebUI badge)")(awake_from_chat)

    def dnd():
        code, _ = http("POST", f"{WEBUI}/api/webui/presence/dnd", {"minutes": 5})
        need(code == 200, f"DND → {code}")
        st = http("GET", f"{WEBUI}/api/webui/presence")[1]
        need(st.get("base") == "dnd" and st["effects"].get("notify.level") == "urgent", f"DND: {str(st)[:200]}")
        http("DELETE", f"{WEBUI}/api/webui/presence/dnd")
        back = http("GET", f"{WEBUI}/api/webui/presence")[1]
        need(back.get("base") != "dnd", "DND does not turn off")
        return f"DND → urgent notifications only; off → {back.get('label')}"
    step(A, "Do not disturb from the WebUI: urgent notifications only, then off")(dnd)

    def idle_live_setting():
        code, out = setting("chronos.presence.idle_after", 1)
        need(code == 200, f"setting → {code} {str(out)[:200]}")
        deadline, st = time.time() + 150, {}
        while time.time() < deadline:
            st = http("GET", f"{WEBUI}/api/webui/presence")[1]
            if st.get("base") in RESTING:
                break
            time.sleep(10)
        waited = int(150 - (deadline - time.time()))
        setting("chronos.presence.idle_after", 5)
        need(st.get("base") in RESTING, f"with idle_after=1 after {waited} s the state is {st.get('base')}")
        chat("eccomi di nuovo")
        again = http("GET", f"{WEBUI}/api/webui/presence")[1]
        need(again.get("base") == "awake", f"after the chat: {again.get('base')}")
        return f"threshold 1 min from the panel → «Waiting» after ~{waited} s; the chat brings back «Awake»; threshold back to 5"
    step(A, "«idle» threshold changed from the panel applies at once; the chat wakes up")(idle_live_setting)

    def tool_and_context():
        r = chat("come stai? #tool presence_status {}")
        need(r["tools"] and r["tools"][0]["ok"], f"status: {r['tools'][:1]}")
        return f"status → {r['tools'][0]['preview'][:120]}"
    step(A, "Tool «status» from the chat (how are you?)")(tool_and_context)


def flow_settings(ctx: dict) -> None:
    A = "Central settings (Themis)"

    def set_history_undo():
        key = "hygieia.default_pao_months"
        code, out = setting(key, 18)
        time.sleep(1)
        need(code == 200, f"PUT → {code} {str(out)[:200]}")
        items = http("GET", f"{WEBUI}/api/webui/central-settings/items?module=hygieia")[1]["items"]
        val = next(i for i in items if i["key"] == key)
        need(val["value"] == 18 and val.get("updated_by") == "webui", f"value {val['value']} by {val.get('updated_by')}")
        p18 = api("hygieia", "POST", "api/selfcare/products", {"name": f"Banco crema senza PAO {RUN}", "status": "in_use"})
        hist = http("GET", f"{WEBUI}/api/webui/central-settings/key/{key}/history")[1]
        code, _ = http("POST", f"{WEBUI}/api/webui/central-settings/key/{key}/undo", {})
        time.sleep(1)                       # the module gets it a quarter of a second later
        items = http("GET", f"{WEBUI}/api/webui/central-settings/items?module=hygieia")[1]["items"]
        back = next(i for i in items if i["key"] == key)["value"]
        need(back == 12, f"after Undo the value is {back}")
        p12 = api("hygieia", "POST", "api/selfcare/products", {"name": f"Banco crema senza PAO bis {RUN}", "status": "in_use"})
        need(abs((p18.get("expires_in") or 0) - 547) <= 2 and abs((p12.get("expires_in") or 0) - 365) <= 2,
             f"expiry after opening: with 18 months {p18.get('expires_in')} days, with 12 {p12.get('expires_in')}")
        n = len(hist.get("items", hist)) if isinstance(hist, (dict, list)) else "?"
        return f"18 months saved from the WebUI → new product expires in {p18['expires_in']} d; history {n} items; Undo → 12 → {p12['expires_in']} d"
    step(A, "Change a value from the WebUI, history, Undo; the module uses it at once")(set_history_undo)

    def bad_value():
        code, out = setting("hygieia.default_pao_months", 999)
        need(code in (400, 422), f"out of range value accepted: {code}")
        return f"999 refused ({code}): {str(out)[:100]}"
    step(A, "A value out of the limits is refused")(bad_value)

    def modules():
        mods = http("GET", f"{WEBUI}/api/webui/central-settings/modules")[1]["modules"]
        names = {m["module"] for m in mods}
        want = {"hercules", "hygieia", "wardrobe", "chronos", "oracle", "hermes", "themis"}
        need(want <= names, f"modules without settings in the panel: {sorted(want - names)}")
        return f"{len(names)} modules in the panel"
    step(A, "Every module declares its settings")(modules)


def flow_plugins(ctx: dict) -> None:
    A = "Module plugins in the WebUI"

    def catalog():
        cat = http("GET", f"{WEBUI}/api/webui/plugins/catalog")[1]
        mods = {m["module"]: m for m in cat["modules"]}
        want = {"hercules", "hygieia", "wardrobe", "scout", "hub", "argus", "athena", "chronos", "hermes", "themis",
                "hephaestus", "metis", "oracle", "mcp", "kairos", "hera", "demeter", "calliope", "apollo",
                "aphrodite", "lares", "echo", "hecate", "plutus", "psyche"}
        need(want <= set(mods), f"plugin mancanti: {sorted(want - set(mods))}")
        offline = [m for m, v in mods.items() if not v.get("online")]
        need(not offline, f"plugin offline: {offline}")
        ctx["catalog"] = cat
        c = cat["contributions"]["webui"]
        return (f"{len(mods)} modules · {len(c['page'])} pages · {len(c['widget'])} widgets · "
                f"{len(c['quick_action'])} quick actions")
    step(A, "Catalog: every module online with pages, widgets and quick actions")(catalog)

    def quick_sources():
        c = (ctx.get("catalog") or {}).get("contributions", {}).get("webui", {})
        bad, counts = [], []
        for q in c.get("quick_action") or []:
            if not q.get("source"):
                continue
            code, out = http("GET", f"{WEBUI}/api/webui/plugins/{q['module']}/call{q['source']}")
            items = (out.get("items") if isinstance(out, dict) else out) if code == 200 else None
            if code != 200 or not isinstance(items, list):
                bad.append(f"{q['id']}:{code}")
            else:
                counts.append(f"{q['id']} {len(items)}")
        need(not bad, f"chip sources failing: {bad}")
        return " · ".join(counts)
    step(A, "Home: every quick action with chips has its list")(quick_sources)

    def forbidden_path():
        code, _ = http("GET", f"{WEBUI}/api/webui/plugins/hygieia/call/api/wardrobe/pieces")
        need(code == 403, f"a plugin calls another module and gets {code}")
        code, _ = http("GET", f"{WEBUI}/api/webui/plugins/wardrobe/call/health")
        need(code == 403, f"a plugin calls a path outside its prefix and gets {code}")
        return "outside its own prefix → 403"
    step(A, "A plugin can call only its own module")(forbidden_path)

    def bundles():
        c = (ctx.get("catalog") or {}).get("contributions", {}).get("webui", {})
        bad = []
        for bnd in [b for b in c.get("bundle") or [] if b.get("entry")]:        # a module may bring only cards, no page
            file = bnd["entry"].split("/ui/webui/", 1)[-1]
            code, body = http("GET", f"{WEBUI}/api/webui/plugins/{bnd['module']}/bundle/{file}")
            if code != 200 or len(str(body)) < 500:
                bad.append(f"{bnd['module']}:{code}")
        need(c.get("bundle") and not bad, f"bundles not served: {bad}")
        return f"{len(c['bundle'])} bundle JS serviti"
    step(A, "The plugin bundles are served")(bundles)

    def icons():
        c = (ctx.get("catalog") or {}).get("contributions", {}).get("webui", {})
        used = {x.get("icon") for k in ("page", "widget", "quick_action") for x in c.get(k) or []}
        used |= {m.get("icon") for m in (ctx.get("catalog") or {}).get("modules", [])}
        src = (ROOT / "Hestia-WebUI/frontend/src/app/ui/icon.component.ts").read_text(encoding="utf-8")
        known = set(re.findall(r"^\s+'?([a-z-]+)'?:", src, re.M))
        missing = sorted(i for i in used - known if i)
        need(not missing, f"plugin icons the WebUI does not know (shows «info»): {missing}")
        return f"{len(used - {None, ''})} plugin icons, all drawn"
    step(A, "Every icon used by the plugins exists in the WebUI")(icons)

def flow_mcp(ctx: dict) -> None:
    A = "External MCP (AI access)"
    door = f"{WEBUI}/mcp"

    def rpc(token: str, method: str, params: dict | None = None):
        return http("POST", door, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"})

    def create():
        r = api("mcp", "POST", "api/mcp/accesses", {"name": f"Banco lettura {RUN}", "scope": "read", "expires_days": 1})
        tok = r.get("token")
        need(tok, f"no token: {str(r)[:200]}")
        ctx["mcp_read"], ctx["mcp_read_id"] = tok, (r.get("access") or r).get("access_id") or (r.get("access") or {}).get("id")
        lines = r.get("setup") or r.get("lines") or {}
        claude = lines.get("claude_code") or lines.get("claude") or json.dumps(lines)[:160]
        need("/mcp" in json.dumps(lines), f"configuration line without /mcp: {str(lines)[:200]}")
        return f"token created; line: {re.sub(r'hst_[A-Za-z0-9_-]+', 'hst_…', str(claude))[:140]}"
    step(A, "AI access → new read-only token with the `claude mcp add` line")(create)
    if "mcp_read" not in ctx:
        return

    def list_and_call():
        code, out = rpc(ctx["mcp_read"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                         "clientInfo": {"name": "banco", "version": "1"}})
        need(code == 200, f"initialize → {code} {str(out)[:200]}")
        code, out = rpc(ctx["mcp_read"], "tools/list")
        need(code == 200, f"tools/list → {code}")
        tools = [t["name"] for t in out["result"]["tools"]]
        need("forge_tasks" in tools, f"forge_tasks not exposed: {tools[:20]}")
        code, res = rpc(ctx["mcp_read"], "tools/call", {"name": "forge_tasks", "arguments": {}})
        need(code == 200 and not (res.get("result") or {}).get("isError"), f"forge_tasks → {code} {str(res)[:200]}")
        ctx["mcp_tools"] = tools
        return f"{len(tools)} external tools ({', '.join(tools[:6])}…); forge_tasks answers"
    step(A, "initialize, tools/list (only «external» tools), forge_tasks")(list_and_call)

    def refusals():
        code, _ = rpc("hestia_sbagliato_123", "tools/list")
        need(code == 401, f"token sbagliato → {code}")
        write_tool = next((t for t in ("settings_propose", "forge_task_note", "forge_develop") if t in ctx.get("mcp_tools", [])),
                          "settings_propose")
        code, out = rpc(ctx["mcp_read"], "tools/call", {"name": write_tool, "arguments": {}})
        need(code == 403 or "403" in str(out) or "read" in str(out).lower(),
             f"write tool with read access → {code} {str(out)[:200]}")
        setting("mcp.external.max_calls_per_min", 3)
        time.sleep(1.5)                                  # a changed setting reaches the module a moment later
        codes = [rpc(ctx["mcp_read"], "tools/list")[0] for _ in range(5)]
        setting("mcp.external.max_calls_per_min", 60)
        need(429 in codes, f"over the limit (3/min) the codes are {codes}")
        api("mcp", "POST", f"api/mcp/accesses/{ctx['mcp_read_id']}/revoke")
        code, _ = rpc(ctx["mcp_read"], "tools/list")
        need(code == 401, f"revoked token → {code}")
        return f"wrong 401 · write with read-only refused · limit {codes} · revoked 401"
    step(A, "401 wrong/revoked token, 403 write with read-only, 429 over the limit")(refusals)

    def discovery_page():
        code, meta = http("GET", f"{WEBUI}/.well-known/oauth-authorization-server")
        need(code == 200 and "authorization_endpoint" in str(meta), f"metadati OAuth → {code} {str(meta)[:200]}")
        code, prm = http("GET", f"{WEBUI}/.well-known/oauth-protected-resource")
        need(code == 200, f"protected-resource → {code}")
        code, reg = http("POST", f"{WEBUI}/oauth/register", {"client_name": "Banco connector",
                                                            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
        need(code in (200, 201) and reg.get("client_id"), f"client registration → {code} {str(reg)[:200]}")
        return f"OAuth metadata, protected resource and dynamic registration ok (client {reg['client_id'][:8]}…)"
    step(A, "claude.ai connector: OAuth 2.1 metadata and client registration")(discovery_page)


# ── WebUI in Chromium: pages with data, Home, notifications, chat ────────────

PAGES = ["/today", "/home", "/p/hercules/training", "/p/hercules/plans", "/p/hercules/history", "/p/hercules/progress",
         "/p/hercules/body", "/p/hygieia/today", "/p/hygieia/routine", "/p/hygieia/products", "/p/hygieia/stats",
         "/p/hygieia/groceries", "/p/wardrobe/pieces", "/p/wardrobe/outfit", "/p/wardrobe/what-to-wear",
         "/p/wardrobe/stats", "/p/wardrobe/lists", "/p/hermes/notifications", "/p/hermes/deliveries",
         "/p/chronos/agenda", "/p/chronos/runs", "/p/mcp/accesses", "/p/themis/log", "/settings"]


def browser():
    from playwright.sync_api import sync_playwright  # noqa: PLC0415
    exe = next(iter(sorted(Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome"))), None)
    pw = sync_playwright().start()
    br = pw.chromium.launch(executable_path=str(exe) if exe else None)
    new_page = br.new_page

    def page(**options):
        """The first visit of a browser opens the guided setup until it is finished: here it counts as already seen."""
        pg = new_page(**options)
        pg.add_init_script("sessionStorage.setItem('hestia_setup_seen', '1')")
        return pg
    br.new_page = page
    return pw, br


def _errors_on(page) -> list[str]:
    """Plugin error states and Angular error toasts visible on the page (shadow DOM included)."""
    return page.evaluate("""() => {
      const out = [];
      const walk = (root) => root.querySelectorAll('*').forEach(el => {
        if (el.tagName === 'HXK-STATE' && el.getAttribute('kind') === 'error') out.push((el.getAttribute('message') || el.textContent || 'error').trim().slice(0, 120));
        if (el.shadowRoot) walk(el.shadowRoot);
      });
      walk(document);
      return out;
    }""")


def flow_webui(ctx: dict) -> None:
    A = "WebUI in the browser (desktop, phone, themes)"
    SHOTS.mkdir(parents=True, exist_ok=True)
    try:
        pw, br = browser()
    except Exception as exc:  # noqa: BLE001
        RESULTS.append({"area": A, "name": "Chromium", "ok": False, "detail": str(exc)[:200], "ms": 0})
        return

    def tour(label: str, viewport: dict, scheme: str):
        def run():
            page = br.new_page(viewport=viewport, color_scheme=scheme)
            js: list[str] = []
            page.on("pageerror", lambda e: js.append(str(e)[:160]))
            bad = []
            for href in PAGES:
                page.goto(f"{WEBUI}{href}", wait_until="networkidle", timeout=60000)
                page.wait_for_timeout(1500)
                errs = _errors_on(page)
                wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if errs:
                    bad.append(f"{href}: {errs[0]}")
                if label == "phone" and wide > 4:
                    bad.append(f"{href}: scrolls sideways by {wide}px")
                page.screenshot(path=str(SHOTS / f"{label}-{scheme}-{href.strip('/').replace('/', '_')}.png"), full_page=True)
            page.close()
            need(not bad and not js, f"problems: {bad[:6]} · JS errors: {js[:3]}")
            return f"{len(PAGES)} pages without errors, screenshots {label}-{scheme}-*.png"
        return run
    step(A, "Tour of the pages with the bench data — desktop, light theme")(tour("desk", {"width": 1440, "height": 900}, "light"))
    step(A, "Tour of the pages — phone 360 px, dark theme")(tour("phone", {"width": 360, "height": 780}, "dark"))

    def home_quick():
        # the hygieia flow already logged them today: undo once so the chip is «to do» again
        for c in api("hygieia", "GET", "api/selfcare/quick/routines") or []:
            if c.get("label", "").startswith("Banco Crema mani") and c.get("state") == "done":
                api("hygieia", "DELETE", f"api/selfcare/quick/routine/{c['id']}", ok=())
        page = br.new_page(viewport={"width": 390, "height": 844})
        page.goto(f"{WEBUI}/home", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        chip = page.locator("hx-quick-strip").get_by_text(re.compile(r"Banco Crema mani")).first
        need(chip.count(), "no self care chip on Home")
        before = len(api("hygieia", "GET", "api/selfcare/logs", query={"days": 1})["items"])
        chip.click()
        page.wait_for_timeout(2500)
        page.screenshot(path=str(SHOTS / "phone-home-quick.png"), full_page=True)
        after = len(api("hygieia", "GET", "api/selfcare/logs", query={"days": 1})["items"])
        undo = page.get_by_text(ui("alt::Undo"), exact=True).first
        undone = None
        if undo.count():
            undo.click()
            page.wait_for_timeout(2000)
            undone = len(api("hygieia", "GET", "api/selfcare/logs", query={"days": 1})["items"])
        page.close()
        need(after != before and undone == before, f"logs {before} → tap {after} → Undo {undone}")
        return f"tap on the chip: logs {before}→{after}, Undo → {undone}"
    step(A, "Home on the phone: one tap on a self care chip, then Undo")(home_quick)

    def notification_button():
        rid = ctx.get("hands")
        if rid:
            hub("hermes", "POST", "api/events/ingest", {"event_type": "service.action_required", "domain": "system",
                "entity_id": f"selfcare.reminder.{rid}", "payload": {
                    "kind": "selfcare.reminder", "service": "hygieia", "source": "hygieia", "domain": "selfcare",
                    "_source": "hygieia", "_title": "Self care", "target": "owner", "replaces": f"selfcare.reminder.{rid}",
                    "level": "info", "_message": "Banco: crema mani dal browser", "_link": {"module": "hygieia", "page": f"routine/{rid}"},
                    "_actions": [{"id": "skip", "label": "Skip", "service": "hygieia", "method": "POST",
                                  "path": f"/api/selfcare/routines/{rid}/skip", "body": {}}]}})
        page = br.new_page(viewport={"width": 1280, "height": 900})
        page.goto(f"{WEBUI}/p/hermes/notifications", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        btn = page.get_by_text(ui("Skip"), exact=True).first
        need(btn.count(), "no «Skip» button on the Notifications page")
        btn.click()
        page.wait_for_timeout(2500)
        page.screenshot(path=str(SHOTS / "desk-notifications-answer.png"), full_page=True)
        page.close()
        logs = api("hygieia", "GET", "api/selfcare/logs", query={"routine_id": rid, "days": 1})["items"] if rid else []
        need(not rid or any(l.get("status") == "skipped" for l in logs), "«Skip» from the browser did not log the skip")
        return "«Skip» button on the Notifications page → the module logs the skip"
    step(A, "Notifications: answer with a button from the browser")(notification_button)

    def webui_chat_presence():
        setting("chronos.presence.idle_after", 1)
        deadline = time.time() + 150
        while time.time() < deadline and http("GET", f"{WEBUI}/api/webui/presence")[1].get("base") not in RESTING:
            time.sleep(10)
        page = br.new_page(viewport={"width": 1280, "height": 900})
        page.goto(f"{WEBUI}/chat", wait_until="networkidle", timeout=60000)
        deadline = time.time() + 150      # opening the page may count: wait for idle again, then type
        while time.time() < deadline and http("GET", f"{WEBUI}/api/webui/presence")[1].get("base") not in RESTING:
            time.sleep(10)
        idle = http("GET", f"{WEBUI}/api/webui/presence")[1].get("base")
        box = page.locator("textarea").first
        box.fill("cosa uso stasera? #tool selfcare_today {}")
        box.press("Enter")
        page.wait_for_timeout(12000)
        page.screenshot(path=str(SHOTS / "desk-chat-tool.png"), full_page=True)
        page.close()
        st = http("GET", f"{WEBUI}/api/webui/presence")[1]
        setting("chronos.presence.idle_after", 5)
        need(idle in RESTING, f"before writing the state was {idle}")
        need(st.get("base") == "awake", f"after a message in the WebUI chat the state is still «{st.get('label')}»")
        return "from «Waiting» a message in the WebUI chat brings back «Awake»; answer with the tool in the screenshot"
    step(A, "WebUI chat: writing brings the presence back to «Awake»")(webui_chat_presence)

    br.close()
    pw.stop()


# ── Export and import (docs/work/2026-10-20-import-export) ───────────────────

def flow_transfer(ctx: dict) -> None:
    A = "Export and import"
    T = f"{WEBUI}/api/webui/transfer"
    state: dict = {}

    def modules():
        code, out = http("GET", f"{T}/modules")
        need(code == 200, f"modules → {code} {str(out)[:200]}")
        names = {m["module"] for m in out["modules"]}
        want = {"hercules", "hygieia", "wardrobe", "plutus", "scout", "oracle", "chronos", "themis"}
        need(want <= names, f"modules without export/import: {sorted(want - names)}")
        counts = {}
        for m in sorted(names):
            code, d = http("GET", f"{T}/{m}/describe")
            need(code == 200, f"{m}/describe → {code} {str(d)[:200]}")
            counts[m] = sum(s.get("count") or 0 for s in d["sections"])
        state["modules"] = sorted(names)
        return ", ".join(f"{m} {n}" for m, n in counts.items())
    step(A, "Every module says what it can export")(modules)

    def export_all():
        file = {"hestia": "transfer", "format": 1, "modules": {}, "files": {}}
        for m in state.get("modules") or []:
            code, out = http("POST", f"{T}/{m}/export", {"sections": None, "include_files": True}, timeout=120)
            need(code == 200, f"{m}/export → {code} {str(out)[:200]}")
            file["modules"][m] = out
            for fid in out.get("files") or []:
                code, f = http("GET", f"{T}/{m}/files/{fid}")
                need(code == 200 and f.get("data_b64"), f"{m}/files/{fid} → {code}")
                file["files"].setdefault(m, {})[fid] = f
        text = json.dumps(file).lower()
        for word in ("api_key", "password", "access_token", "refresh_token", "client_secret"):
            need(word not in text, f"the file holds «{word}»")
        state["file"] = file
        OUT.mkdir(exist_ok=True)
        (OUT / "banco.hestia.json").write_text(json.dumps(file), encoding="utf-8")
        recs = sum(len(b["records"]) for m in file["modules"].values() for b in m["sections"].values())
        return f"{recs} records, {sum(len(v) for v in file['files'].values())} files, no key or password"
    step(A, "Export everything (with the photos), without secrets")(export_all)

    def preview_same():
        file = state["file"]
        changed = []
        for m, payload in file["modules"].items():
            code, rep = http("POST", f"{T}/{m}/import", {"data": payload, "mode": "merge", "dry_run": True}, timeout=120)
            need(code == 200, f"{m}/import → {code} {str(rep)[:200]}")
            t = rep["totals"]
            if t["added"] or t["updated"] or t["deleted"]:
                changed.append(f"{m}: {t}")
        need(not changed, f"the same file on the same Hestia would change something: {changed[:3]}")
        return "Merge preview of the same file: no change"
    step(A, "Preview on the same Hestia: nothing to change")(preview_same)

    def settings_roundtrip():
        key = "hygieia.default_pao_months"
        setting(key, 15)
        code, exp = http("POST", f"{T}/themis/export", {"sections": {"hygieia": {}}})
        need(code == 200 and exp["sections"].get("hygieia"), f"settings export → {code} {str(exp)[:200]}")
        setting(key, 20)
        merge = http("POST", f"{T}/themis/import", {"data": exp, "mode": "merge", "dry_run": True})[1]
        need(merge["sections"]["hygieia"]["skipped"] >= 1, f"Merge does not skip the newer value: {merge['totals']}")
        rep = http("POST", f"{T}/themis/import", {"data": exp, "mode": "replace", "dry_run": False})[1]
        items = http("GET", f"{WEBUI}/api/webui/central-settings/items?module=hygieia")[1]["items"]
        val = next(i for i in items if i["key"] == key)
        setting(key, 12)
        need(val["value"] == 15 and val.get("updated_by") == "import", f"after Replace: {val['value']} by {val.get('updated_by')}")
        return f"15 exported, 20 here: Merge leaves it, Replace puts back 15 (author «import»); {rep['totals']}"
    step(A, "Settings: Merge keeps the newer value, Replace puts back the file's one")(settings_roundtrip)

    def restore_points():
        file = {"hestia": "transfer", "format": 1, "exported_at": datetime.now().isoformat(), "modules": {}}
        code, out = http("POST", f"{T}/restore-points", {"label": f"Banco {RUN}", "modules": ["themis"], "file": file})
        need(code == 200 and out.get("id"), f"save → {code} {str(out)[:200]}")
        lst = http("GET", f"{T}/restore-points")[1]
        need(any(p["id"] == out["id"] for p in lst["items"]), "the point is not in the list")
        back = http("GET", f"{T}/restore-points/{out['id']}")[1]
        need(isinstance(back, dict) and back.get("hestia") == "transfer", f"riletto: {str(back)[:200]}")
        code, _ = http("DELETE", f"{T}/restore-points/{out['id']}")
        need(code == 200, f"delete → {code}")
        return f"saved, listed (keeps {lst['keep']}), read again and deleted"
    step(A, "Restore points: save, list, read again, delete")(restore_points)

    def page():
        SHOTS.mkdir(parents=True, exist_ok=True)
        pw, br = browser()
        try:
            pg = br.new_page(viewport={"width": 1280, "height": 900})
            js: list[str] = []
            pg.on("pageerror", lambda e: js.append(str(e)[:160]))
            pg.goto(f"{WEBUI}/settings?tab=transfer", wait_until="networkidle", timeout=60000)
            pg.wait_for_timeout(2500)
            first = pg.locator(".mod .name").first
            need(first.count(), "no module on the Export page")
            first.click()
            pg.wait_for_timeout(800)
            pg.screenshot(path=str(SHOTS / "desk-transfer-export.png"), full_page=True)
            page_ = pg.locator("app-transfer-settings")
            page_.get_by_text(ui("Import"), exact=True).first.click()
            pg.wait_for_timeout(500)
            page_.locator("input[type=file]").set_input_files(str(OUT / "banco.hestia.json"))
            pg.wait_for_timeout(1500)
            page_.get_by_text(ui("Preview"), exact=True).first.click()
            pg.wait_for_timeout(8000)
            pg.screenshot(path=str(SHOTS / "desk-transfer-preview.png"), full_page=True)
            phone = br.new_page(viewport={"width": 360, "height": 780}, color_scheme="dark")
            phone.goto(f"{WEBUI}/settings?tab=transfer", wait_until="networkidle", timeout=60000)
            phone.wait_for_timeout(2000)
            wide = phone.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            phone.screenshot(path=str(SHOTS / "phone-dark-transfer.png"), full_page=True)
            need(not js, f"JS errors: {js[:3]}")
            need(wide <= 4, f"on the phone it scrolls sideways by {wide}px")
            return "Export, Import with preview, phone: screenshots desk-transfer-*.png, phone-dark-transfer.png"
        finally:
            br.close()
            pw.stop()
    step(A, "Page Settings → Export and import in the browser")(page)


# ── New modules (dossier 2026-10-24-whole-cindy-brainstorm W5–W7) ────────────

def flow_life(ctx: dict) -> None:
    A = "New modules: Deadlines, People, Nutrition, Documents, Look, Images, Home"
    soon = (TODAY + timedelta(days=5)).isoformat()

    def kairos():
        d = api("kairos", "POST", "api/deadlines", {"title": f"Banco bollo auto {RUN}", "due": soon, "amount": 120.5,
                                                   "recurrence": "yearly"})
        did = d.get("id") or (d.get("deadline") or {}).get("id")
        need(did, f"no id: {str(d)[:200]}")
        items = api("kairos", "GET", "api/deadlines", query={"days": 30})["items"]
        need(any(i["id"] == did for i in items), "the deadline is not in the list of the next 30 days")
        cal = api("chronos", "GET", "api/agenda/items")["items"]
        need(any(i["key"] == f"kairos.{did}" for i in cal), f"no event kairos.{did} in the calendar")
        done = api("kairos", "POST", f"api/deadlines/{did}/done")
        nxt = (done.get("deadline") or done).get("due", "")
        need(nxt[:4] == str(TODAY.year + 1) or nxt > soon, f"«Done» on a yearly one does not move it: {str(done)[:200]}")
        return f"created, in the calendar as kairos.{did[:8]}…, «Done» → next {nxt[:10]}"
    step(A, "Deadlines: new yearly → list + calendar; «Done» moves it to the next year")(kairos)

    def hera():
        bday = (TODAY + timedelta(days=3)).isoformat()
        p = api("hera", "POST", "api/people", {"name": f"Banco Anna {RUN}", "relation": "friend", "birthday": bday,
                                               "likes": ["tè verde"]})
        pid = p.get("id") or (p.get("person") or {}).get("id")
        need(pid, f"no id: {str(p)[:200]}")
        up = api("hera", "GET", "api/people/upcoming", query={"days": 7})
        rows = up.get("items") or up.get("upcoming") or []
        need(any(pid in json.dumps(r) for r in rows), f"the birthday in 3 days is not in «Upcoming»: {str(up)[:300]}")
        api("hera", "POST", f"api/people/{pid}/gift", {"idea": "Banco libro"})
        api("hera", "POST", f"api/people/{pid}/contact", {"note": "talked to on the bench"})
        got = api("hera", "GET", f"api/people/{pid}")
        need("Banco libro" in json.dumps(got), "the gift idea is not saved")
        return "person created, birthday in the next 7 days, gift idea and contact saved"
    step(A, "People: birthday coming, gift idea, last contact")(hera)

    def demeter():
        api("demeter", "POST", "api/food/meals", {"text": f"Banco pasta al pomodoro {RUN}", "slot": "lunch",
                                                  "kcal": 650, "protein": 20})
        today = api("demeter", "GET", "api/food/today")
        need(f"Banco pasta al pomodoro {RUN}" in json.dumps(today, ensure_ascii=False), f"the meal is not in «Today»: {str(today)[:300]}")
        s = api("demeter", "POST", "api/food/supplements", {"name": f"Banco vitamina D {RUN}", "dose": "1000 UI",
                                                            "moments": ["morning"]})
        sid = s.get("id") or (s.get("supplement") or {}).get("id")
        need(sid, f"supplement without id: {str(s)[:200]}")
        api("demeter", "POST", f"api/food/supplements/{sid}/take")
        return "meal in «Today», supplement created and taken"
    step(A, "Nutrition: today's meal and supplement taken")(demeter)

    def calliope():
        out = {}
        for fmt in ("pdf", "docx", "xlsx"):
            html = ("<h1>Banco preventivo</h1><p>Totale lavori</p>"
                    "<table><tr><th>Voce</th><th>Euro</th></tr><tr><td>Pittura</td><td>300</td></tr></table>")
            d = api("calliope", "POST", "api/office", {"title": f"Banco preventivo {RUN}", "html": html, "format": fmt,
                                                       "must_contain": ["Pittura"]})
            need(d.get("created", True) and (d.get("id") or (d.get("document") or {}).get("id")), f"{fmt}: {str(d)[:300]}")
            did = d.get("id") or d["document"]["id"]
            b = api("calliope", "GET", f"api/office/{did}/b64")
            need(len(b.get("data_b64") or "") > 200, f"{fmt}: empty file")
            out[fmt] = len(base64.b64decode(b["data_b64"]))
        return " · ".join(f"{k} {v} byte" for k, v in out.items()) + " (checked after creation)"
    step(A, "Documents: real PDF, Word and Excel, checked again and downloadable")(calliope)

    def aphrodite():
        now = api("aphrodite", "GET", "api/appearance/now", query={"client": "webui"})
        prof = now.get("profile") or {}
        need((prof.get("palette") or {}).get("accent"), f"no palette: {str(now)[:300]}")
        profiles = api("aphrodite", "GET", "api/appearance/profiles")
        n = len(profiles.get("items") or profiles.get("profiles") or [])
        return f"today «{prof.get('name')}» (effect {prof.get('effect') or 'none'}), {n} styles; why: {str(now.get('why'))[:80]}"
    step(A, "Look: today's style with palette and effect")(aphrodite)

    def apollo():
        st = api("apollo", "GET", "api/images/status")
        need("configured" in st, f"status without «configured»: {str(st)[:200]}")
        return ("ComfyUI not configured (expected on the bench): the requests stay queued" if not st["configured"]
                else f"ComfyUI reachable: {st.get('reachable')}")
    step(A, "Images: engine status (ComfyUI)")(apollo)

    def lares():
        st = api("lares", "GET", "api/home/status")
        need(isinstance(st, dict), f"status: {str(st)[:200]}")
        return f"Home Assistant: {str(st)[:140]}"
    step(A, "Home: Home Assistant status (not linked on the bench)")(lares)

    def by_chat():
        r = chat('#tool deadlines_list {}')
        t = next((x for x in r["tools"] if x["tool"] == "deadlines_list"), None)
        need(t and t["ok"] is not False, f"the tool was not called: {[x['tool'] for x in r['tools']]}")
        need("Banco bollo" in (t["preview"] or "") or ui("Deadlines") in (t["preview"] or "") or '"count"' in (t["preview"] or ""), f"preview: {str(t)[:200]}")
        return "chat → deadlines_list (the same tool Telegram uses) ok"
    step(A, "Chat: the assistant uses the tools of the new modules")(by_chat)


def flow_shell(ctx: dict) -> None:
    A = "New WebUI: Now, Discover, conversations and labels, push notifications"

    def taps_and_now():
        at = datetime.now().isoformat(timespec="seconds")
        api("metis", "POST", "api/metis/usage", {"taps": [
            {"client": "webui", "kind": "tool", "ref": "deadlines_list", "label": "Deadlines", "at": at},
            {"client": "webui", "kind": "page", "ref": "/p/kairos/deadlines", "label": "Deadlines", "at": at}]})
        a = api("metis", "GET", "api/metis/now", query={"client": "webui"})
        s = api("metis", "GET", "api/metis/discover", query={"limit": 20})
        na, ns = len(a.get("items") or []), len(s.get("items") or [])
        need(ns, f"«Discover» empty: {str(s)[:200]}")
        return f"taps recorded; Now {na} suggestions, Discover {ns} ideas"
    step(A, "WebUI taps → Now and Discover")(taps_and_now)

    def chats():
        sid = f"banco-tag-{RUN}"
        chat("Ciao, questa è una conversazione di prova del banco", session=sid)
        r = chat('#tool chat_tag {"tags": "banco", "session_id": "%s"}' % sid, session=sid)
        t = next((x for x in r["tools"] if x["tool"] == "chat_tag"), None)
        need(t and t["ok"] is not False, f"chat_tag not called: {[x['tool'] for x in r['tools']]}")
        undo_frame = next((e for e in r["events"] if e.get("type") == "changes"), None)
        lst = api("oracle", "GET", "api/ui/chats", query={"tag": "banco"})
        need(any(i["session_id"] == sid for i in lst.get("items") or []), f"the conversation has no label: {str(lst)[:300]}")
        api("oracle", "PUT", f"api/ui/chats/{sid}", {"pinned": True, "title": f"Banco conversazione {RUN}"})
        top = api("oracle", "GET", "api/ui/chats", query={"limit": 1})["items"][0]
        need(top["session_id"] == sid and top["pinned"], f"the pinned one is not on top: {str(top)[:200]}")
        msgs = api("oracle", "GET", f"api/ui/chats/{sid}/messages")
        need(len(msgs.get("items") or []) >= 2, "the messages do not come back")
        api("oracle", "PUT", f"api/ui/chats/{sid}", {"pinned": False})
        return (f"label «bench» from the chat, pinned on top, {len(msgs['items'])} messages opened again"
                + ("; «Done» row with Undo" if undo_frame else "; no «Done» frame"))
    step(A, "Conversations: label from the chat, pin, title, open again")(chats)

    def asks():
        def mood() -> str:
            return api("psyche", "POST", "api/mood", {"mood": 4, "note": f"bench {RUN}"})["id"]

        def there(mid: str) -> bool:
            return mid in json.dumps(api("psyche", "GET", "api/mood/history", query={"days": 2}))

        def delete(mid: str, sid: str, words: str = "") -> dict | None:
            r = chat('cancella questo umore%s #tool mood_delete {"id": "%s", "confirm_text": "umore di prova"}' % (words, mid), session=sid)
            return next((e for e in r["events"] if e.get("type") == "question"), None)

        def tap(q: dict, value: str) -> dict:
            code, out = http("POST", f"{ORACLE}/api/chat/question-answer",
                             {"session_id": "x", "question_id": q["question_id"], "answer": value, "client": "webui"})
            need(code == 200, f"the answer to the card → {code} {str(out)[:200]}")
            return out["action"]
        one, two, sid = mood(), mood(), f"bench-ask-{RUN}"
        q = delete(one, sid)
        need(q and there(one), "deleted without asking")
        need("umore di prova" in q["prompt"] and len(q["options"]) == 3, f"card: {str(q)[:300]}")
        need(tap(q, "no")["approved"] is False and there(one), "«No» deleted it")
        q = delete(one, sid)
        reply = chat("sì", session=sid)["reply"]
        need(not there(one), f"«sì» written in the chat did not delete it: {reply[:120]}")
        q = delete(two, sid)
        need(tap(q, "chat")["ok"] and not there(two), "«for this chat» did not delete it")
        three, four = mood(), mood()
        need(delete(three, sid) is None and not there(three), "it asked again in the same chat")
        need(delete(four, sid + "b", ", fallo senza chiedere") is None and not there(four), "it asked although told not to")
        return "asks before deleting, «No», «Yes», «sì» written, «for this chat» and «do it without asking» respected"
    step(A, "Deleting from the chat asks first")(asks)

    def push_key():
        code, out = http("GET", f"{WEBUI}/api/webui/plugins/hermes/call/api/ui/push/key")
        need(code in (200, 503), f"push key → {code} {str(out)[:200]}")
        return "VAPID key ready" if code == 200 and (out or {}).get("public_key") else f"push not configured ({code})"
    step(A, "Push notifications: browser key")(push_key)

    def pages():
        try:
            pw, br = browser()
        except Exception as exc:  # noqa: BLE001
            raise Fail(f"Chromium not available: {exc}") from None
        SHOTS.mkdir(parents=True, exist_ok=True)
        bad, seen, js = [], [], []
        try:
            pg = br.new_page(viewport={"width": 1366, "height": 860})
            pg.on("pageerror", lambda e: js.append(str(e)[:160]))
            for path in ("/home", "/discover", "/system", "/chat", "/p/kairos/deadlines", "/p/hera/people",
                         "/p/demeter/today", "/p/calliope/documents", "/p/aphrodite/look", "/p/apollo/images",
                         "/p/lares/home"):
                pg.goto(WEBUI + path, wait_until="networkidle", timeout=60000)
                pg.wait_for_timeout(1200)
                errs = _errors_on(pg)
                name = path.strip("/").replace("/", "_") or "root"
                pg.screenshot(path=str(SHOTS / f"new_{name}.png"), full_page=False)
                (bad if errs else seen).append(f"{path}: {errs[:2]}" if errs else path)
        finally:
            br.close()
            pw.stop()
        need(not bad and not js, f"pages with errors: {bad} · JS errors: {js[:3]}")
        return f"{len(seen)} pages opened without errors (screenshots new_*.png)"
    step(A, "New pages in the browser (Discover, System, new modules)")(pages)


from flows_house import flow_house  # noqa: E402  (the house hunt has its own stand-in portals: one file)
from flows_telegram import flow_telegram  # noqa: E402
from flows_buttons import flow_buttons, flow_knobs, flow_widgets  # noqa: E402
from flows_release import flow_release  # noqa: E402
from flows_mail import flow_mail  # noqa: E402

AREAS = {"hercules": flow_hercules, "hygieia": flow_hygieia, "wardrobe": flow_wardrobe, "agenda": flow_agenda,
         "presence": flow_presence, "settings": flow_settings, "plugins": flow_plugins, "mcp": flow_mcp, "webui": flow_webui,
         "transfer": flow_transfer, "life": flow_life, "shell": flow_shell, "house": flow_house, "telegram": flow_telegram,
         "knobs": flow_knobs, "widgets": flow_widgets, "buttons": flow_buttons, "release": flow_release, "mail": flow_mail}


def main(argv: list[str]) -> int:
    wanted = [a for a in argv if a in AREAS] or [a for a in AREAS if a not in ("knobs", "widgets", "buttons")]      # buttons: long, and it changes the data
    ctx: dict = {"real_model": bool(os.getenv("GEMINI_API_KEY") or os.getenv("ORACLE_KEY_GEMINI"))}
    notes: list[str] = []
    for name in wanted:
        try:
            AREAS[name](ctx)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            notes.append(f"{name}: interrotto da {exc.__class__.__name__}: {exc}")
    path = write_report(notes)
    print(f"event=flows_done ok={sum(r['ok'] for r in RESULTS)} failed={sum(not r['ok'] for r in RESULTS)} report={path}")
    return 1 if any(not r["ok"] for r in RESULTS) else 0


if __name__ == "__main__":
    sys.modules.setdefault("flows", sys.modules["__main__"])     # flows_house shares this run's report
    raise SystemExit(main(sys.argv[1:]))
