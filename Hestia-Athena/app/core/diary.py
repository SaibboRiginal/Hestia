"""The assistant's diary and what she knows about the owner (docs/work/2026-12-22-pages-redesign §3.4).

Diary of a day = things already written down elsewhere, put on one line of time; nothing is stored here:

- what the modules say she did (``handled`` of the recap pieces, with ``at``, ``why`` and ``page`` when they know them);
- what she told the owner (Hermes notices); the ones waiting for an answer keep their buttons and come first;
- what she did by herself with a model (Oracle's background jobs, docs/work/2027-01-01-what-i-am-doing): one line for each
  kind of job, which opens its conversation in place;
- what she learned (learning log, with the owner's words), what she noticed (reflection), when she wrote first (talk).

«What I know about you» = the memories (Oracle owns them: read, corrected and forgotten there) grouped by area, each with
the sentence it comes from, plus what waits for a yes: facts just learned and clean-ups proposed.
"""
from __future__ import annotations

import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as clock, timedelta
from typing import Any, Callable
from urllib.parse import quote

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

from .learning import StoreDown

logger = logging.getLogger("hestia_athena.diary")

SKIP_EVENTS = ("assistant.digest", "assistant.pending_reminder")   # they repeat other notices
OWN_KINDS = ("athena.talk",)                                       # told from the talk history, with the reasons
MAX_TEXT = 220
MAX_WAITING = 6
CONFIRM_DAYS = 14
CONFIRM_MAX = 3
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u20E3\u200D]")


def plain(text: Any) -> str:
    """Telegram HTML → plain text without pictographs (web clients draw icons)."""
    text = html.unescape(re.sub(r"<[^>]+>", "", str(text or "")))
    return re.sub(r"[ \t]+", " ", _EMOJI.sub("", text)).strip()


def _when(value: Any) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return ts.astimezone()


def _on(value: Any, day: date) -> bool:
    ts = _when(value)
    return bool(ts and ts.date() == day)


def notice_entry(n: dict) -> dict[str, Any]:
    """A Hermes notice as a line of the diary (its buttons too, while it waits for an answer)."""
    title, text = plain(n.get("title")), plain(n.get("message"))
    if len(text) > MAX_TEXT:
        # A long one is told by its first line when it is a sentence, else by its title; the rest is in the notice.
        first = next((x.strip() for x in text.split("\n") if x.strip() and x.strip().lower() != title.lower()), "")
        if first.endswith(":") and ". " in first:            # «… What is new:» opens a list that is not here
            first = first.rsplit(". ", 1)[0] + "."
        text = first if n.get("pending") and 30 < len(first) <= MAX_TEXT + 80 else title or first[:MAX_TEXT]
    elif title and text.lower().startswith(title.lower() + "\n"):
        text = f"{title}: {text[len(title):].strip()}"
    out = {"id": f"notice:{n.get('id')}", "kind": "told", "at": n.get("created_at"), "text": text or title,
           "tone": "" if n.get("level") in ("info", "", None) else str(n.get("level")), "link": n.get("link"),
           "module": str(n.get("source") or "")}
    if n.get("pending"):
        out.update(kind="ask", notice=n.get("id"), actions=[{**a, "label": plain(a.get("label"))} for a in n.get("actions") or []], question=n.get("question"),
                   form=bool(n.get("secret")))
    elif (n.get("answer") or {}).get("label"):
        out["answer"] = plain(n["answer"]["label"])
    return out


class Diary:
    def __init__(self, runtime: Any, learning: Any, *, now: Callable[[], datetime] | None = None):
        self.runtime = runtime
        self.learning = learning
        self._now = now or (lambda: datetime.now().astimezone())

    # ── reading ─────────────────────────────────────────────────────────────
    def _get(self, service: str, path: str, query: dict | None = None, timeout: float = 8) -> Any:
        status, payload = self.learning._route(service, "GET", path, query=query, timeout=timeout)
        return payload if status and status < 400 else None

    def _page(self, filter_: str, limit: int, **more) -> list[dict]:
        """Notices of the owner. No answer is not «no notices»: the day must say that a part is missing."""
        got = self._get("hermes", "api/notifications", {"filter": filter_, "client": "webui", "limit": limit, **more})
        if not isinstance(got, dict):
            raise StoreDown("notices")
        return got.get("items") or []

    def _notices(self, day: date) -> tuple[list[dict], list[dict]]:
        """(of the day, waiting for an answer whatever their day)."""
        end = datetime.combine(day + timedelta(days=1), clock()).astimezone()
        rows = self._page("all", 100, before=end.isoformat())
        waiting = []
        if day == self._now().date():
            waiting = self._page("pending", 30)
        seen, asks = set(), []
        for n in waiting:                                 # the same question sent again is one question
            key = (n.get("source"), n.get("title"), n.get("message"))
            if key not in seen:
                seen.add(key)
                asks.append(notice_entry(n))
        told = [notice_entry(n) for n in rows
                if _on(n.get("created_at"), day) and n.get("event_type") not in SKIP_EVENTS
                and n.get("kind") not in OWN_KINDS and not n.get("pending")]
        return told, asks

    def _did(self, day: date) -> list[dict]:
        out = []
        for p in self.runtime.recap.collect(day, day + timedelta(days=1)):
            for i, row in enumerate(p.get("handled") or []):
                text = str(row.get("text") or "").strip()
                if text:
                    module = str(p.get("module") or "")
                    out.append({"id": f"did:{module}:{i}", "kind": "did", "at": row.get("at") or None, "text": text,
                                "why": row.get("why") or "", "module": module, "area": str(p.get("title") or ""),
                                "link": {"module": module, "page": row["page"]} if row.get("page") else None})
        return out

    def _log(self, limit: int) -> list[dict]:
        """What was learned, one part of the page: without it the rest is still shown."""
        try:
            return self.learning.log(limit)
        except StoreDown as exc:
            logger.warning("[🔄] event=diary_log_unavailable error=%s", exc)
            return []

    def _learned(self, day: date) -> list[dict]:
        out = []
        for e in self.learning.log(200):
            if not _on(e.get("at"), day) or e.get("undone"):
                continue
            fact = plain(e.get("fact"))
            if not fact or e.get("action") not in ("add", "merge", "retire"):
                continue
            text = tr("I let go of something old: {0}", fact) if e["action"] == "retire" else tr("I learned something: {0}", fact)
            out.append({"id": f"learned:{e['id']}", "kind": "learned", "at": e.get("at"), "text": text, "undo": e["id"],
                        "why": tr("You told me: «{0}»", plain(e["quote"])) if e.get("quote") else ""})
        return out

    def _noticed(self, day: date) -> list[dict]:
        days = (self._now().date() - day).days + 2
        return [{"id": f"noticed:{o.get('id')}", "kind": "noticed", "at": o.get("at"), "text": plain(o.get("text")),
                 "why": plain(o.get("reasoning"))}
                for o in self.runtime.reflection.observations(since_days=days)
                if o.get("day") == day.isoformat() and o.get("text")]

    def _wrote(self, day: date) -> list[dict]:
        from .talk import shown
        days = (self._now().date() - day).days + 2
        return [{"id": f"wrote:{r.get('id')}", "kind": "wrote", "at": r.get("at"),
                 "text": tr("I wrote to you: «{0}»", plain(r.get("text"))[:MAX_TEXT]),
                 "why": " · ".join(shown(x) for x in r.get("reasons") or [])}
                for r in self.runtime.talk.recent(days=days) if _on(r.get("at"), day)]

    def _jobs(self, day: date) -> list[dict]:
        """One line for each kind of job of the day, at the time of the latest; ``runs`` = all of them, newest first. What is
        still running is not here: the page shows it live."""
        got = self._get("oracle", "api/ui/doing", {"day": day.isoformat()}, timeout=12)
        if not isinstance(got, dict):
            raise StoreDown("jobs")
        kinds: dict[tuple, list[dict]] = {}
        for j in got.get("jobs") or []:
            if j.get("ended_at"):
                kinds.setdefault((j["subject"], j["name"]), []).append(j)
        return [{"id": f"job:{subject}:{name}", "kind": "job", "at": datetime.fromtimestamp(runs[0]["at"]).astimezone().isoformat(),
                 "text": name, "area": subject, "icon": runs[0]["icon"], "model": runs[0]["model_label"],
                 "tone": "error" if runs[0]["status"] == "failed" else "", "detail": runs[0]["detail"],
                 "runs": [{"id": r["id"], "at": r["at"], "ok": r["status"] != "failed"} for r in runs]}
                for (subject, name), runs in kinds.items()]

    def day(self, day: date | None = None) -> dict[str, Any]:
        today = self._now().date()
        day = min(day or today, today)
        jobs = {"notices": self._notices, "did": self._did, "learned": self._learned, "noticed": self._noticed,
                "wrote": self._wrote, "jobs": self._jobs}
        got: dict[str, Any] = {}
        missing = False
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            for name, future in {n: pool.submit(f, day) for n, f in jobs.items()}.items():
                try:
                    got[name] = future.result()
                except Exception as exc:  # noqa: BLE001 — a part missing never hides the rest of the day
                    logger.warning("[🔄] event=diary_part_failed part=%s error=%s fallback=without", name, exc)
                    got[name] = ([], []) if name == "notices" else []
                    missing = True
        told, asks = got["notices"]
        entries = told + got["did"] + got["learned"] + got["noticed"] + got["wrote"] + got["jobs"]
        # Newest first; what has no time closes the day.
        entries.sort(key=lambda e: (_when(e.get("at")) or datetime.combine(day, clock()).astimezone()), reverse=True)
        out = {"day": day.isoformat(), "today": day == today, "entries": entries, "waiting": asks[:MAX_WAITING],
               "waiting_total": len(asks), "missing": missing}
        if day == today:
            out["me"] = self._me(asks, len(got["did"]) + len(got["learned"]), missing)
        return out

    def _me(self, asks: list[dict], done: int, missing: bool = False) -> dict[str, Any]:
        presence = self._get("chronos", "api/presence", timeout=4) or {}
        limits = [str(o.get("label")) for o in presence.get("overlays") or [] if isinstance(o, dict) and o.get("label")]
        known = self._get("oracle", "api/ui/memory", timeout=6)
        if asks:
            line = (tr("There is one thing I need to ask you.") if len(asks) == 1
                    else tr("There are {0} things I need to ask you.", len(asks)))
        elif done:
            line = (tr("Today I took care of one thing by myself.") if done == 1
                    else tr("Today I took care of {0} things by myself.", done))
        elif missing:
            line = tr("I can't read everything about this day right now.")
        else:
            line = tr("All quiet for now.")
        return {"line": line, "limits": limits, "done": done, "days": self.runtime.evidence.known_days(),
                "known": len(known["memories"]) if isinstance(known, dict) and "memories" in known else None}

    # ── answering from the diary ────────────────────────────────────────────
    def answer(self, notice_id: str, body: dict) -> tuple[int, Any]:
        if body.get("answer") is not None:
            path, data = "reply", {"answer": body["answer"], "client": "webui"}
        else:
            path, data = "answer", {"action_id": str(body.get("action_id") or ""), "client": "webui"}
        status, payload = self.learning._route("hermes", "POST", f"api/notifications/{notice_id}/{path}", data, timeout=30)
        return status or 502, payload if payload is not None else {"detail": tr("Not available")}

    # ── what I know about you ───────────────────────────────────────────────
    def known(self) -> tuple[int, dict[str, Any]]:
        status, payload = self.learning._route("oracle", "GET", "api/ui/memory", timeout=10)
        if not status or status >= 400 or not isinstance(payload, dict):
            return 502, {"detail": tr("Memory not reachable")}
        log = self._log(500)
        quotes = {str(e.get("memory_id")): e for e in reversed(log) if e.get("quote") and not e.get("undone")}
        items = []
        for m in payload.get("memories") or []:
            e = quotes.get(str(m.get("id"))) or {}
            items.append({**m, "quote": e.get("quote") or ""})
        alive = {str(m["id"]) for m in items}
        since = (self._now() - timedelta(days=CONFIRM_DAYS)).isoformat()
        confirm = [{"id": e["id"], "fact": e.get("fact") or "", "quote": e.get("quote") or "", "memory_id": e.get("memory_id")}
                   for e in log if e.get("action") == "add" and not e.get("undone") and not e.get("confirmed")
                   and str(e.get("at") or "") >= since and str(e.get("memory_id")) in alive]
        return 200, {"items": items, "confirm": confirm[:CONFIRM_MAX], "confirm_total": len(confirm),
                     "cleanups": self.learning.pending_proposals()}


def telegram_card(d: dict[str, Any]) -> dict[str, Any]:
    from hestia_common.display import display, item

    rows = [item(e["text"][:300], [tr("waiting for your answer")], tone="warning") for e in d["waiting"]]
    for e in [e for e in d["entries"] if e["kind"] != "job"][:12]:     # the jobs have their own command
        at = _when(e.get("at"))
        rows.append(item(f"{at:%H:%M} {e['text'][:300]}" if at else e["text"][:300], [e.get("why") or ""]))
    return display(tr("My diary"), subtitle=d.get("me", {}).get("line", ""), items=rows,
                   lines=[tr("I can't read everything about this day right now.")] if d.get("missing")
                   else [] if rows else [tr("Nothing to tell for this day.")])


def build_router(diary: Diary) -> APIRouter:
    router = APIRouter()

    def reply(result: tuple[int, Any]) -> JSONResponse:
        return JSONResponse(status_code=result[0], content=result[1])

    @router.get("/api/athena/diary")
    def diary_day(day: str = ""):
        """One day of the assistant (default today): what waits for the owner, what she did, told, learned, noticed."""
        try:
            wanted = date.fromisoformat(day) if day else None
        except ValueError:
            return JSONResponse(status_code=422, content={"detail": "day must be YYYY-MM-DD"})
        return diary.day(wanted)

    @router.get("/api/athena/doing/now")
    def doing_now(job: str = ""):
        """What she is doing in this moment (Oracle's, from its memory); ``job`` = also its words so far."""
        return reply(_oracle(diary, "GET", "api/ui/doing/now", None, {"job": job} if job else None))

    @router.get("/api/athena/doing/{job}")
    def doing_job(job: str):
        """The conversation of one background job of the diary."""
        return reply(_oracle(diary, "GET", f"api/ui/doing/{quote(job, safe='')}", None))

    @router.post("/api/athena/diary/answer/{notice_id}")
    def diary_answer(notice_id: str, body: dict = Body(default={})):
        """The owner answers a question of the diary (``action_id`` or ``answer``): Hermes passes it to who asked."""
        return reply(diary.answer(notice_id, body or {}))

    @router.get("/api/athena/known")
    def known():
        """What the assistant knows about the owner, with where it comes from, and what waits for a yes."""
        return reply(diary.known())

    @router.post("/api/athena/known")
    def known_add(body: dict = Body(default={})):
        return reply(_oracle(diary, "POST", "api/ui/memory", {"fact": str((body or {}).get("fact") or "")}))

    @router.patch("/api/athena/known/{memory_id}")
    def known_edit(memory_id: int, body: dict = Body(default={})):
        """The owner corrects a memory; ``entry`` = the learning entry it answers to (then it counts as confirmed)."""
        out = _oracle(diary, "PATCH", f"api/ui/memory/{memory_id}", {"fact": str((body or {}).get("fact") or "")})
        if out[0] < 400 and (body or {}).get("entry"):
            diary.learning.confirm(str(body["entry"]))
        return reply(out)

    @router.delete("/api/athena/known/{memory_id}")
    def known_forget(memory_id: int):
        return reply(_oracle(diary, "DELETE", f"api/ui/memory/{memory_id}", None))

    @router.post("/api/athena/learning/{entry_id}/confirm")
    def learning_confirm(entry_id: str):
        return reply(diary.learning.confirm(entry_id))

    return router


def _oracle(diary: Diary, method: str, path: str, body: Any, query: dict | None = None) -> tuple[int, Any]:
    status, payload = diary.learning._route("oracle", method, path, body, query=query, timeout=30)
    return status or 502, payload if payload is not None else {"detail": tr("Not available") if "/doing" in path else tr("Memory not reachable")}
