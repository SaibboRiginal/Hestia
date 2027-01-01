"""Routines in words (Cindy 7 + 27 + 28, dossier docs/work/2026-10-24-whole-cindy-brainstorm).

A routine is **an agenda rule with a written instruction**, not a new timer:

- by **time**: an agenda ``job`` (RRULE) whose action is ``POST chronos /api/routines/{key}/run``;
- by **event**: an agenda ``event`` (never fired by the tick) with ``params.routine.on`` = ``{"mail": {senders,
  subject_contains}}`` (Chronos subscribes to Iris, push) or ``{"signal": "<name>"}`` (a module calls
  ``POST /api/routines/signal``).

``params.routine`` = ``{instruction, says?, precheck?: {tool, args}, deliver: "hermes" | "recap", on?, template?}``. ``says`` = the same
in the assistant's words to the owner («I tell you how much you spent»), for the sentence of ``services.planned``.

Run = optional **pre-check** first (Cindy 27: a module tool, e.g. «are there new listings?»; empty answer → the run
stops, «nothing new», no model call), then the assistant runs the instruction as a turn with origin
``routine:<key>`` (it may write, never delete: ``hestia_common.origin``), then the answer is delivered through
Hermes only if there is something (the model answers ``NOTHING`` otherwise) or kept for the evening recap.
Automatic **and** manual: «Run now» = the agenda's run now. The owner's edits win and pausing is the owner's call (agenda).

A **question** of the turn (the assistant's ``ask_user``, or a module confirmation such as a setting proposal) cannot
wait for a chat: it goes out as a Hermes notification that asks (``_question``, dossier
docs/work/2026-10-30-questions-in-notifications), always, whatever ``deliver`` says. The answer comes back to
``POST /api/routines/{key}/answer``: Chronos hands it to the assistant; an ``ask_user`` answer is the next turn of the
same routine session (in the background), delivered like a run.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import requests

from core import hermes_client, life_store
from services import agenda
from hestia_common import failures
from hestia_common.display import display
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_chronos.routines")

_HUB = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
OWNER = "chronos"
PREFIX = "routine."
NOTHING = "NOTHING"
_RUN_TIMEOUT = 300
_lock = threading.Lock()
_results: list[dict] = []          # today's results kept for the recap (in memory, last 50)

# Cindy 27: gallery of ready-made routines. Fields are filled by the owner; `{name}` placeholders in the
# instruction / pre-check arguments take their values.
TEMPLATES: list[dict] = [
    {"id": "radar", "label": "News radar", "icon": "search",
     "says": "I bring you the important news about {topic}",
     "help": "Every morning the important news on a topic, with the source and why it matters to you.",
     "fields": {"topic": {"label": "alt::Topic", "required": True}},
     "recurrence": "FREQ=DAILY;BYHOUR=7;BYMINUTE=30", "deliver": "recap",
     "precheck": {"tool": "web_search", "args": {"q": "{topic} news today"}},
     "instruction": ("From the results below pick at most 5 important news items of today about «{topic}». For each: title, source (link) and one line «why it matters to you». If there is nothing new answer only NOTHING.")},
    {"id": "houses", "label": "New houses", "icon": "home",
     "says": "I tell you the best new houses {query}",
     "help": "When there are new listings, the best ones with the reason.",
     "fields": {"query": {"label": "alt2::Area", "required": False}},
     "recurrence": "FREQ=DAILY;BYHOUR=19;BYMINUTE=0", "deliver": "hermes",
     "precheck": {"tool": "scout_search", "args": {"query": "{query}", "limit": 10}},
     "instruction": "Among the listings below tell me the 3 best suited to me and why, briefly."},
    {"id": "expenses", "label": "Expenses to review", "icon": "wallet",
     "says": "I propose where to put the expenses to review",
     "help": "Every Sunday the expenses of the week to fix.",
     "fields": {}, "recurrence": "FREQ=WEEKLY;BYDAY=SU;BYHOUR=18;BYMINUTE=0", "deliver": "hermes",
     "precheck": {"tool": "finance_search", "args": {"to_review": True, "limit": 30}},
     "instruction": "These expenses need review: propose the right category for each one, in a short list."},
    {"id": "week", "label": "The coming week", "icon": "calendar",
     "says": "I tell you what is on this week and what to prepare",
     "help": "On Monday morning what you have in the week and what to prepare.",
     "fields": {}, "recurrence": "FREQ=WEEKLY;BYDAY=MO;BYHOUR=7;BYMINUTE=45", "deliver": "hermes",
     "instruction": ("Look at my commitments this week and tell me in 5 lines what is on and what I must prepare. If the week is empty answer only NOTHING.")},
    {"id": "mail", "label": "Email from a sender", "icon": "mail",
     "says": "I summarise it and tell you if there is something to do",
     "help": "When an email arrives from someone, the summary and whether you must do something.",
     "fields": {"senders": {"label": "Sender (address or domain)", "required": True}},
     "on": {"mail": {"senders": "{senders}"}}, "deliver": "hermes",
     "instruction": "Summarise in 3 lines the email just arrived and tell me whether I must do something and by when."},
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slug(text: str) -> str:
    return (re.sub(r"[\W_]+", "-", str(text or "").lower()).strip("-") or "routine")[:40]


def _fill(value: Any, values: dict) -> Any:
    if isinstance(value, str):
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), "")), value)
    if isinstance(value, dict):
        return {k: _fill(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, values) for v in value]
    return value


# ── definitions ──────────────────────────────────────────────────────────────
def routine_of(item: dict) -> dict:
    return dict((item.get("params") or {}).get("routine") or {})


def list_routines(include_cancelled: bool = False) -> list[dict]:
    out = []
    for item in agenda.list_items(owner=OWNER, include_cancelled=include_cancelled):
        if str(item.get("key") or "").startswith(PREFIX) and routine_of(item):
            r = routine_of(item)
            runs = item.get("runs") or []
            out.append({"key": item["key"], "id": item["id"], "title": item["title"], "status": item["status"],
                        "recurrence": item.get("recurrence"), "start_at": item.get("start_at"),
                        "instruction": r.get("instruction"), "precheck": r.get("precheck"),
                        "deliver": r.get("deliver") or "hermes", "on": r.get("on"), "template": r.get("template"),
                        "trigger": "event" if r.get("on") else "schedule",
                        "last_run": runs[-1] if runs else None})
    return out


def create(*, title: str, instruction: str, recurrence: str | None = None, start_at: str | None = None,
           precheck: dict | None = None, deliver: str = "hermes", on: dict | None = None,
           template: str = "", by: str = "user", says: str = "") -> dict:
    """New routine. ``recurrence`` (RRULE) = by time; ``on`` = by event (mail/signal). One of the two."""
    instruction = str(instruction or "").strip()
    if not instruction:
        raise agenda.AgendaError(tr("Tell me what the routine must do."))
    if not recurrence and not on:
        raise agenda.AgendaError("a routine needs a time (recurrence) or an event (on)")
    if deliver not in ("hermes", "recap"):
        deliver = "hermes"
    key = f"{PREFIX}{_slug(title)}-{uuid.uuid4().hex[:4]}"
    routine = {"instruction": instruction[:2000], "deliver": deliver, "template": template or None}
    if str(says or "").strip():
        routine["says"] = str(says).strip()[:200]
    if precheck and precheck.get("tool"):
        routine["precheck"] = {"tool": str(precheck["tool"]), "args": dict(precheck.get("args") or {})}
    if on:
        routine["on"] = on
    action = {"service": "chronos", "method": "POST", "path": f"/api/routines/{key}/run",
              "timeout_seconds": _RUN_TIMEOUT}
    start = start_at or _now().replace(second=0, microsecond=0).isoformat()
    item = agenda.create(title=title[:200], type_="event" if on and not recurrence else "job", owner=OWNER,
                         start_at=start, recurrence=recurrence, description=instruction[:500],
                         action=action, key=key, params={"routine": routine}, created_by=by)
    logger.info("event=routine_created key=%s trigger=%s deliver=%s by=%s", key, "event" if on else "time",
                deliver, by)
    if on and on.get("mail"):
        refresh_mail_subscriptions()
    return item


def from_template(template_id: str, values: dict | None = None, *, recurrence: str | None = None,
                  title: str = "", start_at: str | None = None, deliver: str | None = None, instruction: str = "") -> dict:
    """A ready routine with its fields filled. ``instruction``: rewritten by the owner, it wins on the ready one."""
    tpl = next((t for t in TEMPLATES if t["id"] == template_id), None)
    if not tpl:
        raise agenda.AgendaError(tr("This template is not available right now."), 404)
    values = {k: v for k, v in (values or {}).items() if k in tpl["fields"]}
    for name, spec in tpl["fields"].items():
        if spec.get("required") and not str(values.get(name) or "").strip():
            raise agenda.AgendaError(tr("«{0}» is missing.", tr(spec['label'])))
    label = tr(tpl["label"]) + (f": {next(iter(values.values()))}" if values else "")
    return create(title=title or label, instruction=instruction or _fill(tpl["instruction"], values),
                  says="" if instruction else _fill(tr(tpl["says"]), values).strip(), start_at=start_at,
                  recurrence=recurrence or tpl.get("recurrence"), precheck=_fill(tpl.get("precheck"), values),
                  deliver=deliver or tpl.get("deliver", "hermes"), on=_fill(tpl.get("on"), values), template=template_id)


# ── run ──────────────────────────────────────────────────────────────────────
def _empty(payload: Any) -> bool:
    """A pre-check answer that means «nothing new» (no model call needed)."""
    if payload in (None, "", [], {}):
        return True
    if isinstance(payload, dict):
        for key in ("count", "total_new", "new"):
            if key in payload and isinstance(payload[key], (int, float)) and not payload[key]:
                return True
        for key in ("items", "results", "rows", "listings", "events"):
            if key in payload and isinstance(payload[key], list):
                return not payload[key]
    return False


def _mcp():
    from hestia_common.mcp_client import MCPClient
    return MCPClient(_HUB, "chronos", timeout=40)


def _ask_oracle(key: str, label: str, message: str) -> dict:
    """One assistant turn with origin ``routine:<key>``; ``{reply, changes}`` from the NDJSON answer."""
    from hestia_common import origin as origin_mod
    body = {"message": message, "session_id": f"routine:{key}", "client": "routine",
            "notify_target": "owner", "client_instructions": "Working for a routine of the user: be brief."}
    resp = requests.post(f"{_HUB}/route/oracle/api/chat",
                         json={"method": "POST", "headers": origin_mod.headers("routine", key, label),
                               "query": {}, "body": body, "timeout_seconds": _RUN_TIMEOUT},
                         timeout=_RUN_TIMEOUT + 10)
    routed = resp.json() if resp.content else {}
    status = int(routed.get("status_code", resp.status_code))
    if status >= 400:
        raise RuntimeError(f"assistant {status}: {str(routed.get('payload'))[:160]}")
    payload = routed.get("payload")
    raw = payload.get("raw", "") if isinstance(payload, dict) else str(payload or "")
    reply, changes, questions, failed = "", [], [], ""
    for line in str(raw).splitlines():
        try:
            frame = json.loads(line)
        except ValueError:
            continue
        if frame.get("type") == "final":
            reply = str(frame.get("reply") or "")
        elif frame.get("type") == "changes":
            changes = frame.get("items") or []
        elif frame.get("type") == "question" and frame.get("question_id"):
            questions.append(frame)
        elif frame.get("type") == "error":     # a turn that broke halfway is a failed run, never «nothing to say»
            failed = str(frame.get("content") or "no answer")
    if failed and not reply:
        raise RuntimeError(f"assistant: {failed[:160]}")
    return {"reply": reply.strip(), "changes": changes, "questions": questions}


def _ask_owner(key: str, title: str, reply: str, question: dict) -> None:
    """A question of the routine turn → a Hermes notification that asks; the answer comes back to ``answer()``."""
    qid = str(question["question_id"])
    # ask_user frames carry no prompt (the question is the reply text); a module confirmation carries its own.
    text = str(question.get("prompt") or "").strip() or reply
    hermes_client.publish_event("assistant", "routine.question", key, {
        "_title": title, "_message": text, "_source": tr("Routine"), "_level": "info",
        "dedupe_key": f"routine:{key}:{qid}", "_link": {"module": "chronos", "page": "planned"},
        "_question": {"kind": question.get("kind") or "confirm", "options": question.get("options") or [],
                      "allow_other": bool(question.get("allow_other")), "service": OWNER, "method": "POST",
                      "path": f"/api/routines/{key}/answer", "body": {"question_id": qid}}})
    logger.info("event=routine_question_sent key=%s question_id=%s kind=%s", key, qid, question.get("kind"))


def run(key: str, *, by: str = "agenda", context: str = "") -> dict:
    """Execute one routine now. ``context`` = what triggered it (e.g. the mail that arrived)."""
    item = agenda.get(key)
    r = routine_of(item)
    if not r:
        raise agenda.AgendaError(tr("This is not a routine."), 404)
    if item["status"] == "cancelled" or (item["status"] == "paused" and by != "user"):
        logger.info("event=routine_skipped key=%s reason=%s", key, item["status"])
        return {"ok": True, "ran": False, "reason": item["status"]}
    pre_text = ""
    if r.get("precheck"):
        ok, payload = _mcp().call(r["precheck"]["tool"], r["precheck"].get("args") or {}, origin=f"routine:{key}",
                                  timeout=40)
        if not ok:
            logger.warning("[🔄] event=routine_precheck_failed key=%s tool=%s error=%s fallback=run_without",
                           key, r["precheck"]["tool"], str(payload)[:160])
        elif _empty(payload):
            logger.info("event=routine_nothing_new key=%s tool=%s", key, r["precheck"]["tool"])
            return {"ok": True, "ran": False, "reason": tr("nothing new")}
        else:
            pre_text = json.dumps(payload, ensure_ascii=False, default=str)[:6000]
    message = (f"[ROUTINE «{item['title']}»] {r['instruction']}\n"
               + (f"What started it:\n{context[:3000]}\n" if context else "")
               + (f"Check data:\n{pre_text}\n" if pre_text else "")
               + f"Answer in the language of the instruction. If there is nothing useful to say reply only {NOTHING}.")
    out = _ask_oracle(key, tr("From one of your routines"), message)
    return _deliver(key, item, r, out, by)


def _deliver(key: str, item: dict, r: dict, out: dict, by: str) -> dict:
    """The answer of a routine turn: its questions to the owner, the text to Hermes or the recap."""
    reply = out["reply"]
    asked = False
    for question in out.get("questions") or []:
        _ask_owner(key, item["title"], reply, question)
        asked = asked or str(question["question_id"]).startswith("ask_")
    if asked:   # the reply is the question itself: the routine goes on with the answer
        return {"ok": True, "ran": True, "delivered": True, "deliver": "question", "text": reply}
    if not reply or reply.strip().strip(".").upper() == NOTHING:
        logger.info("event=routine_quiet key=%s", key)
        return {"ok": True, "ran": True, "delivered": False, "reason": tr("nothing to say")}
    result = {"key": key, "title": item["title"], "text": reply, "at": _now().isoformat(),
              "changes": out["changes"]}
    deliver = r.get("deliver") or "hermes"
    if deliver != "recap" and not hermes_client.publish_event("assistant", "routine.result", key, {
            "_title": item["title"], "_message": reply, "_source": tr("Routine"), "_level": "info",
            "replaces": f"routine.{key}", "dedupe_key": f"routine:{key}:{result['at'][:16]}",
            "_link": {"module": "chronos", "page": "planned"}}):
        logger.warning("[🔄] event=routine_notice_lost key=%s fallback=recap", key)     # the work is done: not run twice
        deliver = "recap"
    if deliver == "recap":
        with _lock:
            _results.append(result)
            del _results[:-50]
        life_store.put("routine_result", f"{key}:{result['at']}", result, at=result["at"], ref_id=key)
    logger.info("event=routine_delivered key=%s deliver=%s by=%s chars=%d", key, deliver, by,
                len(reply))
    return {"ok": True, "ran": True, "delivered": True, "deliver": deliver, "text": reply}


def on_signal(name: str, data: dict | None = None) -> list[str]:
    """A module's event (``POST /api/routines/signal``): runs every routine waiting for it."""
    ran = []
    for r in list_routines():
        if (r.get("on") or {}).get("signal") == name and r["status"] == "confirmed":
            threading.Thread(target=_safe_run, args=(r["key"], f"event {name}: "
                             + json.dumps(data or {}, ensure_ascii=False, default=str)[:2000]), daemon=True).start()
            ran.append(r["key"])
    return ran


def start(key: str) -> dict:
    """«Run now» of the owner: a model may take minutes, so the answer comes as a message, whatever it is."""
    item = agenda.get(key)
    if not routine_of(item):
        raise agenda.AgendaError(tr("This is not a routine."), 404)
    threading.Thread(target=_run_for_owner, args=(key, item["title"]), daemon=True).start()
    return {"ok": True, "started": True, "key": key,
            "display": display(item["title"], lines=[tr("I'm on it: I write to you as soon as it is done.")])}


def _run_for_owner(key: str, title: str) -> None:
    try:
        out = run(key, by="user")
        if out.get("deliver") in ("hermes", "question"):
            return
        said = (tr("Done: you find it in the summary of the day.") if out.get("delivered")
                else tr("I looked: there is nothing new to tell you."))
        level = "info"
    except Exception as exc:  # noqa: BLE001 — told to the owner, who pressed the button
        logger.warning("[🔄] event=routine_run_failed key=%s by=user error=%s", key, str(exc)[:200])
        said, level = tr("I could not run it this time. {0}", failures.why(exc).text), "warning"
    _tell(key, title, said, level)


def _tell(key: str, title: str, said: str, level: str) -> None:
    """How a run ended, to the owner who is waiting for it."""
    hermes_client.publish_event("assistant", "routine.result", key, {
        "_title": title, "_message": said, "_source": tr("Routine"), "_level": level, "replaces": f"routine.{key}",
        "dedupe_key": f"routine:{key}:{_now().isoformat()[:19]}", "_link": {"module": "chronos", "page": "planned"}})


def _safe_run(key: str, context: str) -> bool:
    try:
        run(key, by="event", context=context)
        return True
    except Exception as exc:  # noqa: BLE001 — logged, the next event retries
        logger.warning("[🔄] event=routine_run_failed key=%s error=%s", key, str(exc)[:200])
        return False


# ── mail trigger (push from Iris) ────────────────────────────────────────────
MAIL_DOMAIN = "routine_mail"
MAIL_ATTEMPTS = 6


def mail_rules() -> list[dict]:
    from hestia_common.mail_client import mail_rule
    rules = []
    for r in list_routines():
        mail = (r.get("on") or {}).get("mail")
        if mail and r["status"] == "confirmed":
            rules.append(mail_rule(r["key"], r["title"], path="/api/routines/mail", domain=MAIL_DOMAIN,
                                   senders=mail.get("senders"), subject_contains=mail.get("subject_contains")))
    return rules


def refresh_mail_subscriptions() -> None:
    try:
        from hestia_common.mail_client import MailClient
        MailClient("chronos").subscribe(mail_rules())
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=routine_mail_subscribe_failed error=%s", exc)


def _again(key: str, reference_ids: list[str], attempt: int) -> None:
    """The mail of a routine that could not run comes back in half an hour, each time a bit later."""
    at = _now() + timedelta(minutes=30 * attempt)
    try:
        agenda.create(title=tr("Email of a routine, again"), type_="task", owner=OWNER, start_at=at.isoformat(), created_by=OWNER,
                      key=f"chronos.mail_again.{uuid.uuid4().hex[:8]}",
                      action={"service": "chronos", "method": "POST", "path": "/api/routines/mail", "timeout_seconds": 20,
                              "body": {"key": key, "reference_ids": reference_ids, "attempt": attempt + 1}})
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=routine_mail_retry_failed key=%s error=%s", key, exc)


def on_mail(key: str, reference_ids: list[str], attempt: int = 1) -> dict:
    """Iris rang: the mails are raw records in Archive under ``routine_mail``; the routine reads them as its
    trigger and only then they are marked evaluated. A run that fails (no model now) is tried again by the agenda."""
    from core import archive_client
    from hestia_common.mail_client import MailClient, read_result
    pending = archive_client._route_archive("GET", f"api/archive/{MAIL_DOMAIN}/unevaluated", timeout=15)
    wanted = set(reference_ids or [])
    texts, read = [], []
    for rec in pending if isinstance(pending, list) else []:
        if wanted and rec.get("reference_id") not in wanted:
            continue
        data = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
        texts.append(json.dumps({k: data.get(k) for k in ("sender", "title", "timestamp", "body")
                                 if data.get(k)}, ensure_ascii=False, default=str)[:2500])
        read.append(rec)

    def go() -> None:
        if not _safe_run(key, "\n".join(texts) or "mail arrived") and attempt < MAIL_ATTEMPTS:
            _again(key, reference_ids, attempt)
            return
        for rec in read:
            archive_client._route_archive("PATCH", f"api/archive/{rec['id']}", body={"evaluation": {"routine": key}}, timeout=8)
        MailClient("chronos").read([read_result(rec, True) for rec in read])
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True, "key": key, "mails": len(texts)}


# ── recap piece ──────────────────────────────────────────────────────────────
# Tools renamed after routines were saved with the old name (old → new): their stored pre-check follows once at boot.
RENAMED_TOOLS = {"scout.search": "scout_search"}   # 2026-11-27, Scout follows <domain>_<verb>


def rename_stored_tools() -> int:
    """Stored routines whose pre-check names a renamed tool get the new name (stored data follows the code)."""
    changed = 0
    for item in agenda.list_items(owner=OWNER, include_cancelled=True):
        r = routine_of(item)
        tool = (r.get("precheck") or {}).get("tool")
        if tool in RENAMED_TOOLS:
            r["precheck"] = {**r["precheck"], "tool": RENAMED_TOOLS[tool]}
            agenda.update(item["id"], {"params": {**(item.get("params") or {}), "routine": r}}, by=OWNER)
            changed += 1
    if changed:
        logger.info("event=routine_tools_renamed count=%d", changed)
    return changed


def load_results() -> int:
    """Reload the last day's results kept for the recap (Archive ``chronos-store``) after a restart."""
    rows = life_store.load("routine_result", at_from=(_now() - timedelta(hours=36)).isoformat())
    with _lock:
        known = {(r["key"], r["at"]) for r in _results}
        for row in rows:
            data = row.get("data") or {}
            if data.get("key") and data.get("at") and (data["key"], data["at"]) not in known:
                _results.append(data)
        _results.sort(key=lambda r: r["at"])
        del _results[:-50]
    return len(rows)


def recap_lines(day: datetime | None = None) -> list[dict]:
    """The results of a day of the owner (local day)."""
    zone = ZoneInfo(agenda._TZ_DEFAULT)
    day = (day or datetime.now(zone)).date()
    with _lock:
        return [r for r in _results if datetime.fromisoformat(r["at"]).astimezone(zone).date() == day]


def results_since(hours: float = 24) -> list[dict]:
    limit = _now() - timedelta(hours=hours)
    with _lock:
        return [r for r in _results if datetime.fromisoformat(r["at"]) >= limit]


def answer(key: str, question_id: str, answer_text: str, client: str = "") -> dict:
    """The owner answered a routine's question (Hermes ``_question`` → here). The assistant gets it: a module
    confirmation runs its action now; an ``ask_user`` answer continues the routine in the background."""
    item = agenda.get(key)
    r = routine_of(item)
    if not r:
        raise agenda.AgendaError(tr("This is not a routine."), 404)
    resp = requests.post(f"{_HUB}/route/oracle/api/chat/question-answer",
                         json={"method": "POST", "headers": {}, "query": {}, "timeout_seconds": 20,
                               "body": {"session_id": f"routine:{key}", "question_id": question_id,
                                        "answer": answer_text, "client": client or "routine"}}, timeout=25)
    routed = resp.json() if resp.content else {}
    status = int(routed.get("status_code", resp.status_code))
    payload = routed.get("payload") if isinstance(routed.get("payload"), dict) else {}
    if status == 404:
        raise agenda.AgendaError(tr("this question is no longer open"), 409)
    if status >= 400:
        raise agenda.AgendaError(f"assistant {status}", 502)
    resume = str((payload.get("resume") or {}).get("message") or "")
    if resume:
        def _go_on():
            try:
                _deliver(key, item, r, _ask_oracle(key, tr("From one of your routines"), resume), by="answer")
            except Exception as exc:
                logger.warning("[🔄] event=routine_resume_failed key=%s error=%s", key, exc)
                _tell(key, item["title"], tr("I could not run it this time. {0}", failures.why(exc).text), "warning")
        threading.Thread(target=_go_on, daemon=True, name=f"routine-answer-{key}").start()
    logger.info("event=routine_question_answered key=%s question_id=%s resumed=%s", key, question_id, bool(resume))
    action = payload.get("action") if isinstance(payload.get("action"), dict) else None
    if action and not action.get("ok"):
        raise agenda.AgendaError(tr("the action failed"), 502)
    return {"ok": True, "resumed": bool(resume), "message": tr("Got it, I'll go on") if resume else tr("Done")}
