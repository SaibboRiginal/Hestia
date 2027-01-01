"""What the assistant is doing when the owner does not ask: jobs, model and words (docs/work/2027-01-01-what-i-am-doing).

An **exchange** is one question to the models along a whole list: what was asked, the models that failed before the one
that answered, its reasoning, the tools it wanted, its answer. A **job** is the exchanges of one piece of work: the same
title and conversation, each less than ``GAP_S`` after the other. Left out: the owner's own chat turns (they are in the
chat) and the vectors of the memory.

Where the calls pass they open an exchange (``begin``) and tell it what happens; the providers that receive an answer in
pieces add them (``piece``), so the page sees it being written. A finished exchange goes to Archive
(``background-store``) on one worker, and the latest ones also stay in memory: with Archive off the page still has them.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.background_jobs")

STORE = "api/background-store/calls"
GAP_S = 180
KEPT = 120                  # finished exchanges kept in memory
SHOWN = 40                  # exchanges of one job sent to the page
HEAD, TAIL = 11000, 5000    # characters kept of a long question or answer
SAID = 280
_BATCH = 50
WAITING, RUNNING = "waiting", "running"

# What Oracle does by itself, on use cases shared with the chat: id kept in Archive → (subject, what, icon).
TITLES = {"memory": ("Memory", "I keep what you told me", "bookmark"),
          "compaction": ("Chat", "I summarise a long conversation", "chat"),
          "initiative": ("Initiative", "I look at something by myself", "sparkle"),
          "routine": ("My routines", "A routine of yours", "refresh")}
_ICONS = {"athena": "brain", "oracle": "sparkle"}

_module_call: contextvars.ContextVar[str | None] = contextvars.ContextVar("background_module_call", default=None)   # what the module wrote
_about: contextvars.ContextVar[tuple[str, str] | None] = contextvars.ContextVar("background_about", default=None)
_open: contextvars.ContextVar["Exchange | None"] = contextvars.ContextVar("background_exchange", default=None)
_lock = threading.Lock()
_running: dict[str, "Exchange"] = {}
_kept: deque[dict] = deque(maxlen=KEPT)
_last: dict[tuple, list] = {}                # key of a job → [its id, exchanges running, when the last one ended]
_pending: list[dict] = []
_sending = False
_done = 0
_worker: ThreadPoolExecutor | None = None


def _clip(text: Any) -> str:
    text = str(text or "").strip()
    return text if len(text) <= HEAD + TAIL else f"{text[:HEAD]}\n[…]\n{text[-TAIL:]}"


# ── who asks ─────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def module_call(asked: str = ""):
    """A module asks through the Hub: recorded also when it does so for the owner (a button, a tool of his chat).
    *asked* = its own words, without the fixed instructions Oracle puts before them."""
    token = _module_call.set(asked)
    try:
        yield
    finally:
        _module_call.reset(token)


@contextlib.contextmanager
def about(title: str, key: str = ""):
    """Names the job of the calls made inside (``TITLES``, or ``routine:<the owner's name for it>``)."""
    token = _about.set((title, key))
    try:
        yield
    finally:
        _about.reset(token)


def bind(stream: Iterator, origin: dict | None) -> Iterator:
    """A chat turn nobody typed (a routine, her own initiative) is one job with its name; a turn of the owner is none."""
    origin = origin or {}
    if origin.get("level") == "user":
        return stream
    kind = "routine" if origin.get("level") == "routine" else "initiative"
    label = str(origin.get("label") or "") if origin.get("kind") == "routine" else ""
    return _bound(stream, f"{kind}:{label}" if label else kind, uuid.uuid4().hex)


def _bound(stream: Iterator, title: str, key: str) -> Iterator:
    while True:
        with about(title, key):      # the web server may resume the stream from another context
            try:
                item = next(stream)
            except StopIteration:
                return
        yield item


# ── one exchange ─────────────────────────────────────────────────────────────

class _Nothing:
    """A call that is not recorded: same methods, no effect."""
    def __enter__(self): return self
    def __exit__(self, *_exc): return False
    def trying(self, provider: str, model: str) -> None: ...
    def failed(self, provider: str, model: str, error: Any) -> None: ...
    def answered(self, result: Any) -> None: ...
    def piece(self, text: str = "", thought: str = "") -> None: ...
    def gave_up(self, why: str) -> None: ...


class Exchange(_Nothing):
    def __init__(self, use_case: str, asked: str, title: str, key: tuple):
        self.uid, self.use_case, self.title, self.key = uuid.uuid4().hex, use_case, title, key
        self.asked, self.at = _clip(asked), time.time()
        self.provider = self.model = self.text = self.thought = self.detail = ""
        self.steps: list[dict] = []
        self.state, self.outcome, self.ended = WAITING, "", 0.0
        self.job = ""
        self._token: contextvars.Token | None = None

    def __enter__(self) -> "Exchange":
        with _lock:
            job = _last.get(self.key)
            if not job or (not job[1] and self.at - job[2] >= GAP_S):
                for old in [k for k, v in _last.items() if not v[1] and self.at - v[2] >= GAP_S]:
                    del _last[old]
                job = _last[self.key] = [self.uid, 0, self.at]
            job[1] += 1
            self.job = job[0]
            _running[self.uid] = self
        return self

    def __exit__(self, _type, exc, _tb) -> bool:
        if not self.outcome:
            self.gave_up(_why(exc) if exc is not None else tr("It was interrupted before the answer."))
        self._close()
        return False

    def trying(self, provider: str, model: str) -> None:
        self.provider, self.model, self.text, self.thought = provider, model, "", ""

    def failed(self, provider: str, model: str, error: Any) -> None:
        self.steps.append({"kind": "failed", "provider": provider, "model": model, "text": _why(error, provider)})
        self.text = self.thought = ""

    def piece(self, text: str = "", thought: str = "") -> None:
        self.state = RUNNING
        if text and len(self.text) < HEAD + TAIL:
            self.text += text
        if thought and len(self.thought) < HEAD + TAIL:
            self.thought += thought

    def answered(self, result: Any) -> None:
        """*result*: a text, or what ``ask_with_tools`` gives (text, reasoning, the tools the model asks for)."""
        if isinstance(result, dict):
            self.thought = str(result.get("reasoning_content") or self.thought or "")
            self.text = str(result.get("text") or "")
            calls = result.get("tool_calls") or ([result["tool_call"]] if result.get("tool_call") else [])
            self.steps += [{"kind": "tool", "tool": str(c.get("name") or ""), "params": _clip(json.dumps(c.get("params") or {}, ensure_ascii=False))}
                           for c in calls if isinstance(c, dict)]
        elif result is not None:
            self.text = str(result)
        self.outcome = "ok"

    def gave_up(self, why: str) -> None:
        self.outcome, self.detail = "failed", str(why or "")[:600]

    def row(self) -> dict:
        end = self.ended or time.time()
        return {"uid": self.uid, "job": self.job, "at": datetime.fromtimestamp(self.at, timezone.utc).isoformat(),
                "duration_ms": int((end - self.at) * 1000), "module": self.use_case.split(".", 1)[0] or "oracle",
                "use_case": self.use_case, "title": self.title or None, "provider": self.provider or None,
                "model": self.model or None, "outcome": self.outcome, "detail": self.detail or None,
                "said": " ".join(self.text.split())[:SAID] or None,
                "words": {"asked": self.asked, "thought": _clip(self.thought), "steps": list(self.steps),
                          "answer": _clip(self.text)}}

    def _close(self) -> None:
        global _done
        self.ended = time.time()
        row = self.row()
        with _lock:
            _running.pop(self.uid, None)
            job = _last.get(self.key)
            if job:
                job[1], job[2] = max(0, job[1] - 1), self.ended
            _kept.append(row)
            _done += 1
        _push(row)


_NOTHING = _Nothing()


def begin(use_case: str, asked: Any, *, skip: bool = False) -> _Nothing:
    """Opens the exchange of a call, to use as a ``with``. Nothing is recorded for the owner's chat turn, for *skip*
    and for a call made inside another one (a photo described for a model that does not see)."""
    from core.services import llm_bus, llm_stats
    if skip or _open.get() is not None or (llm_bus.current() == llm_bus.CHAT and _module_call.get() is None):
        return _NOTHING
    title, key = _about.get() or ("", "")
    return Exchange(use_case, str(_module_call.get() or asked or ""), title, (title or use_case, key or llm_stats.current_session()))


@contextlib.contextmanager
def writing(x: _Nothing):
    """Inside, the pieces a provider receives go to *x*."""
    if not isinstance(x, Exchange):
        yield
        return
    token = _open.set(x)
    try:
        yield
    finally:
        _open.reset(token)


def piece(text: Any = "", thought: Any = "") -> None:
    x = _open.get()
    if x is not None and (text or thought):
        x.piece(str(text or ""), str(thought or ""))


def state(name: str) -> None:
    """In line for the model, or at work. An answer begun again starts from nothing."""
    x = _open.get()
    if x is not None:
        x.state, x.text, x.thought = name, "", ""


def claude_line(line: str) -> None:
    """A line of a Claude Code run: what it says, thinks and does (``stream-json``)."""
    x = _open.get()
    if x is None or '"assistant"' not in line[:80]:
        return
    try:
        blocks = (json.loads(line).get("message") or {}).get("content") or []
    except (ValueError, AttributeError):
        return
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use" and len(x.steps) < 200:
            x.steps.append({"kind": "tool", "tool": str(b.get("name") or ""),
                            "params": json.dumps(b.get("input") or {}, ensure_ascii=False)[:600]})
        else:
            x.piece(f"{b.get('text') or ''}\n" if b.get("text") else "", str(b.get("thinking") or ""))


def _why(error: Any, provider: str = "") -> str:
    """Why it failed, in words for people."""
    from core.services import llm_bus, llm_providers
    from hestia_common import failures
    if isinstance(error, llm_bus.Expired):
        return tr("No model was free in time, so whoever asked stopped waiting.")
    label = llm_providers.label(provider) if provider else ""
    return str(getattr(error, "said", "") or failures.why(error, label, local=llm_providers.is_local(provider)).text)[:600]


# ── to Archive ───────────────────────────────────────────────────────────────

def _push(row: dict) -> None:
    global _sending, _worker
    with _lock:
        _pending.append(row)
        del _pending[:-KEPT]
        if _sending:
            return
        _sending = True
        _worker = _worker or ThreadPoolExecutor(max_workers=1, thread_name_prefix="background-jobs")
        worker = _worker
    worker.submit(flush)


def flush() -> None:
    """Sends what is waiting. What cannot be sent now leaves with the next one."""
    global _sending
    while True:
        with _lock:
            batch = _pending[:_BATCH]
            if not batch:
                _sending = False
                return
        try:
            _send(batch)
        except Exception as exc:  # noqa: BLE001 - the page still has them in memory
            logger.warning("[🔄] event=background_jobs_push_failed rows=%d error=%s fallback=next_time", len(batch), exc)
            with _lock:
                _sending = False
            return
        sent = {r["uid"] for r in batch}
        with _lock:
            _pending[:] = [r for r in _pending if r["uid"] not in sent]


def _hub():
    from core.services.hub_client import HubClient
    return HubClient(os.getenv("HUB_API_URL", "http://hestia_hub:19001/api"))


def words_days() -> int:
    from core.services import oracle_settings
    return max(1, oracle_settings.get_int(oracle_settings.BACKGROUND_WORDS, 7))


def _send(rows: list[dict]) -> None:
    from core.services import llm_usage
    ok, payload = _hub().route_to_service("archive", STORE, "POST", timeout=10, body={
        "rows": rows, "words_days": words_days(), "retention_days": max(words_days(), llm_usage._retention())})
    if not ok:
        raise RuntimeError(str(payload)[:200])


def _stored(**query) -> list[dict] | None:
    """Rows kept in Archive; None = it does not answer."""
    try:
        ok, payload = _hub().route_to_service("archive", STORE, "GET", query=query, timeout=8)
        if ok and isinstance(payload, dict):
            return payload.get("rows") or []
        logger.warning("[🔄] event=background_jobs_read_failed error=%s fallback=memory", str(payload)[:200])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=background_jobs_read_failed error=%s fallback=memory", exc)
    return None


# ── what the pages read ──────────────────────────────────────────────────────

def _names(row: dict) -> dict:
    """Subject, name and icon of a job in the owner's language."""
    from core.services.model_names import module_name, use_label
    from hestia_common.areas import SERVICE_AREAS, area
    kind, _, own = str(row.get("title") or "").partition(":")
    if kind in TITLES:
        subject, name, icon = TITLES[kind]
        return {"subject": tr(subject), "name": own or tr(name), "icon": icon}
    module = str(row.get("module") or "").lower()
    module = "hephaestus" if module in ("forge", "code") else module
    subject, sep, name = use_label(str(row.get("use_case") or "")).partition(" · ")
    if not sep:
        subject, name = module_name(module), subject
    return {"subject": subject, "name": name[:1].upper() + name[1:],
            "icon": _ICONS.get(module) or area(SERVICE_AREAS.get(module, "other"))["icon"]}


def _model(row: dict) -> dict:
    from core.services.model_names import model_label, provider_label
    if not row.get("provider"):
        return {"model": "", "model_label": ""}
    return {"model": f"{row['provider']}/{row.get('model') or ''}",
            "model_label": model_label(row["provider"], row.get("model") or "") or provider_label(row["provider"])}


def _at(row: dict) -> float:
    return datetime.fromisoformat(str(row["at"]).replace("Z", "+00:00")).timestamp()


def _view(rows: list[dict]) -> dict:
    """One job from its exchanges, oldest first."""
    last, spans = rows[-1], []
    for r in rows:
        at = _at(r)
        spans.append([round(at, 3), round(at + (r.get("duration_ms") or 0) / 1000, 3), _model(r)["model"],
                      r["outcome"] != "failed"])
    running = [r for r in rows if not r["outcome"]]
    status = (RUNNING if any(r.get("state") == RUNNING for r in running) else WAITING) if running else \
        "failed" if last["outcome"] == "failed" else "done"
    shown = running[-1] if running else last
    return {"id": last["job"], **_names(last), **_model(shown), "status": status, "calls": len(rows),
            "at": spans[0][0], "ended_at": None if running else max(s[1] for s in spans), "spans": spans,
            "said": next((r["said"] for r in reversed(rows) if r.get("said")), "") or "",
            "detail": (last.get("detail") or "") if status == "failed" else ""}


def _live() -> tuple[list[dict], list[dict]]:
    """(running now, ended and still in memory), oldest first."""
    with _lock:
        return [{**x.row(), "state": x.state} for x in _running.values()], list(_kept)


def _jobs(rows: list[dict]) -> list[dict]:
    by_job: dict[str, list[dict]] = {}
    for r in sorted({r["uid"]: r for r in rows}.values(), key=_at):
        by_job.setdefault(r["job"], []).append(r)
    jobs = sorted((_view(group) for group in by_job.values()), key=lambda j: j["at"], reverse=True)
    good: dict[tuple, dict] = {}
    for j in jobs:                        # newest first: a good one seen before came after this one
        key = (j["subject"], j["name"])
        if j["status"] == "done":
            good[key] = j
        elif j["status"] == "failed" and key in good:
            j["again"] = {"id": good[key]["id"], "at": good[key]["at"]}
    return jobs


def now(job: str = "") -> dict[str, Any]:
    """What is running, from memory alone. ``rev`` changes when something has ended: then the day is read again."""
    live, kept = _live()
    ids = {r["job"] for r in live}
    out = {"rev": _done, "running": sorted(_jobs(live + [r for r in kept if r["job"] in ids]),
                                             key=lambda j: j["status"] != RUNNING)}      # at work first, then in line
    if job and job in ids:
        out["open"] = [_exchange(r) for r in sorted((r for r in live + kept if r["job"] == job), key=_at)][-SHOWN:]
    return out


def day(wanted: date | None = None) -> dict[str, Any]:
    """The jobs of a day, newest first."""
    today = datetime.now().astimezone().date()
    wanted = min(wanted or today, today)
    start = datetime(wanted.year, wanted.month, wanted.day).astimezone()
    after = wanted + timedelta(days=1)
    end = datetime(after.year, after.month, after.day).astimezone()
    stored = _stored(since=start.astimezone(timezone.utc).isoformat(), until=end.astimezone(timezone.utc).isoformat())
    live, kept = _live()
    mine = [r for r in kept + live if start.timestamp() <= _at(r) < end.timestamp()]
    return {"day": wanted.isoformat(), "today": wanted == today, "rev": _done, "jobs": _jobs((stored or []) + mine),
            "missing": stored is None, "words_days": words_days()}


def _exchange(r: dict) -> dict:
    from core.services.model_names import tool_label
    words = r.get("words") or {}
    steps = []
    for s in words.get("steps") or []:
        if s.get("kind") == "tool":
            steps.append({"kind": "tool", "text": tool_label(s.get("tool") or ""), "more": f"{s.get('tool') or ''} {s.get('params') or ''}".strip()})
        else:
            steps.append({"kind": "failed", "text": f"{_model(s)['model_label']}: {s.get('text') or ''}", "more": ""})
    return {"id": r["uid"], "at": _at(r), "ms": r.get("duration_ms") or 0, **_model(r),
            "status": {"ok": "done", "failed": "failed"}.get(r["outcome"], r.get("state") or RUNNING),
            "asked": words.get("asked") or "", "thought": words.get("thought") or "", "steps": steps,
            "answer": words.get("answer") or "", "detail": r.get("detail") or "", "kept": bool(words)}


def conversation(job: str) -> dict[str, Any] | None:
    """One job with its words; None when nobody knows it."""
    live, kept = _live()
    rows = {r["uid"]: r for r in [*(_stored(job=job, limit=500) or []), *(r for r in kept + live if r["job"] == job)]}
    if not rows:
        return None
    ordered = sorted(rows.values(), key=_at)
    job_view = _view(ordered)
    if job_view["status"] == "failed":
        when = datetime.fromtimestamp(job_view["at"]).astimezone().date()
        job_view = next((j for j in day(when)["jobs"] if j["id"] == job), job_view)
    return {**job_view, "exchanges": [_exchange(r) for r in ordered[-SHOWN:]], "hidden": max(0, len(ordered) - SHOWN),
            "words_days": words_days()}


# ── for the chat and Telegram ────────────────────────────────────────────────

def tool(limit: int = 8) -> dict[str, Any]:
    from hestia_common.display import display, item
    got = day()
    jobs = sorted(got["jobs"], key=lambda j: j["ended_at"] is not None)      # what is running first
    rows = []
    for j in jobs[: max(1, min(int(limit or 8), 20))]:
        when = datetime.fromtimestamp(j["at"]).strftime("%H:%M")
        words = {"waiting": tr("waiting for the model"), RUNNING: tr("running now"), "failed": j["detail"]}.get(j["status"], j["said"][:160])
        rows.append(item(f"{when} {j['name']}", [j["subject"], j["model_label"], words], tone="danger" if j["status"] == "failed" else ""))
    return {"jobs": [{k: j.get(k) for k in ("name", "subject", "status", "model_label", "said", "detail", "calls")}
                     | {"at": datetime.fromtimestamp(j["at"]).isoformat(timespec="minutes")} for j in jobs[:20]],
            "display": display(tr("What I'm doing"), items=rows, lines=[] if rows else [tr("Nothing today: I worked only when you asked.")])}


def reset() -> None:
    """Tests only."""
    global _sending, _done
    with _lock:
        _running.clear(); _kept.clear(); _last.clear(); _pending.clear()
        _sending, _done = False, 0
