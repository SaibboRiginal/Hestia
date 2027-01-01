"""Whole conversations with a real Hestia (a test copy: ``test_copy.py``), followed to the final answer.

``python chats.py seed`` once, then ``python chats.py run NAME [--set short|long|all] [--extra file.json] [--only area]`` for
each model. ``short`` = one thing asked (``chats_it.json``); ``long`` = a whole job over many messages, with second
thoughts and corrections, and at its end what must be really there (``chats_long_it.json``). Seed a clean copy for each.
Every request goes through Oracle's own chat, so the choice of the area, the tools, the modules and the rules are the real
ones. For each answer it checks: a right tool was used, a wrong one was not, the answer says what it must, the thing was
really written (asked to the module), nothing technical is shown. The answers are saved whole, to be read.
"""
import argparse
import json
import re
import statistics
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from test_copy import OUT, TUNNEL, http

ORACLE, MCP, HUB = "http://127.0.0.1:29004", "http://127.0.0.1:29013", "http://127.0.0.1:29001"
DATA = json.loads(Path(__file__).with_name("chats_it.json").read_text(encoding="utf-8"))
LONG = json.loads(Path(__file__).with_name("chats_long_it.json").read_text(encoding="utf-8"))["conversations"]
SITE = "https://www.idealista.it/immobile/"     # external-name: the site's own address
# Never in an answer: JSON, a tool's internal name, an address of the home network, another alphabet.
TECHNICAL = [("JSON", r'\{\s*"|"\s*:\s*[\[{"]'), ("tool name", r"\b[a-z]+_[a-z]+(?:_[a-z]+)*\b(?=\W)"),
             ("home address", r"hestia\.local|192\.168\.|localhost|127\.0\.0\.1|:19\d{3}"),
             ("other alphabet", r"[\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff]"), ("tool call as text", r"<tool_call|<function")]


def when(value):
    """«@+2T10:30» = the day after tomorrow at 10:30."""
    found = re.fullmatch(r"@\+(\d+)(.*)", value) if isinstance(value, str) else None
    return (date.today() + timedelta(days=int(found[1]))).isoformat() + found[2] if found else value


def tool(name: str, args: dict):
    code, out = http("POST", f"{MCP}/api/mcp/ui/tools/call", {"command": name, "args": {k: when(v) for k, v in args.items()}})
    return bool(code == 200 and isinstance(out, dict) and out.get("ok")), out


def archive(path: str, body: dict):
    code, out = http("POST", f"{HUB}/api/route/archive/{path}", {"method": "POST", "body": body})
    return code == 200 and isinstance(out, dict) and int(out.get("status_code", 500)) < 400, out


def seed() -> None:
    for i, (title, price, rooms, m2, energy, fees, balcony, town) in enumerate(DATA["seed"]["houses"]):
        url = f"{SITE}{39000000 + i}"                    # as Scout writes a link: without the last «/»
        ok, out = archive("api/entities", {"entity_id": url, "domain": "real_estate", "status": "active", "payload": {
            "url": url, "source_site": "idealista", "title": title, "price": price, "address": f"{title.split(' ', 1)[1]}, {town}",
            "listing_status": "available", "specs": {"rooms": rooms, "surface_m2": m2, "balcony_or_terrace": balcony},
            "location": {"query": town}, "pricing": {"price": price, "condo_fees_monthly_eur": fees}, "energy": {"energy_class": energy}}})
        print("OK " if ok else "KO ", title, "" if ok else str(out)[:300])
    for name, args in DATA["seed"]["calls"]:
        for _ in range(30):                              # just started: a module may still have to say its tools
            ok, out = tool(name, args)
            if ok or "Unknown tool" not in str(out):
                break
            time.sleep(2)
        print("OK " if ok else "KO ", name, args.get("name") or args.get("title") or args.get("merchant"), "" if ok else str(out)[:400])


LONGEST_SEC = 600


def ask(message: str, session: str, client: str) -> dict:
    body = {"message": message, "session_id": session, "client": client, "mode": "auto"}
    req = urllib.request.Request(f"{ORACLE}/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Hestia-Origin": "user"})
    start, frames, error = time.monotonic(), [], ""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=600) as resp:
            for line in resp:
                if line.strip():
                    frames.append(json.loads(line))
                if time.monotonic() - start > LONGEST_SEC:        # a person presses «Stop» long before
                    http("POST", f"{ORACLE}/api/chat/stop", {"session_id": session})
                    error = f"stopped after {LONGEST_SEC} s"
                    break
    except (OSError, ValueError) as exc:
        error = str(exc)[:300]
    for f in frames:                             # the card «Shall I go ahead?»: the person asked for it, so yes
        if f.get("type") == "question" and str(f.get("question_id")).startswith("confirm:"):
            http("POST", f"{ORACLE}/api/chat/question-answer", {"session_id": session, "question_id": f["question_id"], "answer": "yes"})
    final = next((f for f in reversed(frames) if f.get("type") == "final"), {})
    calls = [{"tool": f.get("tool"), "ok": (f.get("metadata") or {}).get("ok"), "result": str(f.get("content"))[:1500]}
             for f in frames if f.get("type") == "thinking" and f.get("action") == "tool_result"]
    asked = [f"{f.get('content')}"[:600] for f in frames if f.get("type") == "thinking" and f.get("action") == "tool_call"]
    return {"seconds": round(time.monotonic() - start, 1), "reply": final.get("reply") or "", "model": final.get("model"),
            "calls": calls, "asked": asked, "changes": next((f.get("items") for f in frames if f.get("type") == "changes"), []),
            "questions": [f.get("prompt") for f in frames if f.get("type") == "question"], "error": error}


def judge(turn: dict, got: dict) -> list[str]:
    if got["error"]:
        return [f"error: {got['error']}"]
    text, wrong = got["reply"], []
    shown = "\n".join([text, *map(str, got["questions"]), *(str(c.get("detail") or "") for c in got["changes"] or [])])
    if not shown.strip():
        return ["empty answer"]
    used = [c["tool"] for c in got["calls"]]
    want = turn.get("tools") or []
    if want == ["none"]:
        if used:
            wrong.append(f"tools not needed: {used}")
    elif want and not set(want) & set(used):
        wrong.append(f"no right tool: {used or 'none used'}")
    if len(used) < turn.get("min_calls", 0):
        wrong.append(f"{len(used)} actions of {turn['min_calls']}")
    wrong += [f"wrong tool: {t}" for t in turn.get("never", []) if t in used]
    for pattern in turn.get("say", []):
        if pattern == "ALL_HOUSES":
            lost = [h[0] for h in DATA["seed"]["houses"] if h[0].split()[-1].lower() not in text.lower()]
            if lost:
                wrong.append(f"{len(lost)} houses of {len(DATA['seed']['houses'])} left out")
        elif not re.search(re.escape(TUNNEL) if pattern == "TUNNEL" else pattern, shown):
            wrong.append(f"does not say {pattern}")
    wrong += [f"says {p}" for p in turn.get("not_say", []) if re.search(p, shown)]
    bare = re.sub(r"https?://\S+", "", shown)
    wrong += [f"shows {label}: {m[0]}" for label, p in TECHNICAL if (m := re.search(p, bare if label == "tool name" else shown))]
    if turn.get("state"):
        wrong += not_there([turn["state"]])
    return wrong


def not_there(states: list) -> list[str]:
    """What should be in the modules and is not (``!`` before the pattern = it must not be there)."""
    wrong = []
    for name, args, pattern in states:
        ok, out = tool(name, args)
        text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",       # the patterns say the hour the person said
                      lambda m: datetime.fromisoformat(m[0].replace("Z", "+00:00")).astimezone().isoformat(),
                      json.dumps(out, ensure_ascii=False))
        there = re.search(pattern.lstrip("!"), text)
        if not ok or bool(there) == pattern.startswith("!"):
            wrong.append(f"not really done ({name} {pattern})")
    return wrong


def run(a) -> None:
    talks = [*(json.loads(Path(a.extra).read_text(encoding="utf-8")) if a.extra else []), *({"short": DATA["conversations"], "long": LONG}.get(a.set) or [*DATA["conversations"], *LONG])]
    talks = [t for t in talks if not a.only or t["area"] in a.only.split(",")]
    rows, jobs, target = [], {}, OUT / f"chats-{a.name}.json"
    for n, talk in enumerate(talks):
        session = f"try-{n}-{uuid.uuid4().hex[:6]}"
        for turn in talk["turns"]:
            got = ask(turn["m"], session, talk.get("client", "webui"))
            got.update(area=talk["area"], conversation=n, request=turn["m"], wrong=judge(turn, got))
            rows.append(got)
            print(f"{'KO' if got['wrong'] else 'OK'} {got['seconds']:>6}s [{got['area']}] {turn['m'][:60]} -> {[c['tool'] for c in got['calls']]} "
                  f"{'; '.join(got['wrong'])}", flush=True)
            target.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        if talk.get("end"):
            left = not_there(talk["end"])
            jobs[n] = not left
            rows[-1]["goal"], rows[-1]["left"] = talk.get("goal", ""), left
            print(f"   {'DONE' if not left else 'NOT DONE'}: {talk.get('goal', '')} {'; '.join(left)}", flush=True)
            target.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    good, times = sum(not r["wrong"] for r in rows), sorted(r["seconds"] for r in rows)
    whole = {r["conversation"] for r in rows} - {r["conversation"] for r in rows if r["wrong"]}
    print(f"SUMMARY {a.name}: answers {good}/{len(rows)}, conversations {len(whole)}/{len(talks)}, "
          f"jobs finished {sum(jobs.values())}/{len(jobs)}, "
          f"median {statistics.median(times)}s, longest {times[-1]}s -> {target}")
    page = [f"# {a.name}: {good}/{len(rows)}", ""]
    for r in rows:
        page += [f"**{r['area']}** · {r['request']}", "", r["reply"] or r["error"], "",
                 f"_{r['seconds']} s · {', '.join(str(c['tool']) for c in r['calls']) or 'no tool'} · "
                 f"{'; '.join(r['wrong']) or 'right'}_", ""]
        if "left" in r:
            page += [f"**{'Job finished' if not r['left'] else 'JOB NOT FINISHED'}**: {r['goal']} {'; '.join(r['left'])}", ""]
        page += ["---", ""]
    target.with_suffix(".md").write_text("\n".join(page), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["seed", "run"]); ap.add_argument("name", nargs="?", default="model")
    ap.add_argument("--set", choices=["short", "long", "all"], default="all")
    ap.add_argument("--extra", default=""); ap.add_argument("--only", default="")
    a = ap.parse_args()
    seed() if a.what == "seed" else run(a)


if __name__ == "__main__":
    main()
