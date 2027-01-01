"""«Today»: the day put together and one sentence about it (dossier ``docs/work/2026-12-22-today-page``).

- times: Chronos ``GET /api/agenda/day`` (the owner's calendar, his reminders, the weekly plan, special days);
- the steps of the modules (``core/path.py``): get dressed, face, training, meals, each with its call;
- the rest: the same pieces of the daily recap, asked for today only: what has no time, what is done, what the
  assistant did by itself (``handled``), the offers of the modules (``actions``);
- sentence: Oracle ``/api/llm/generate``, use case ``athena.today``, ``voice: true``. It is kept until the next thing,
  what is done or the part of the day changes; the facts never wait for it (a fixed sentence stands in).

A job prepares it every morning without a word (``athena.today.prepare``). Only «not today» of a step is kept, for that day.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any, Callable

from hestia_common import failures
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

from . import path as path_
from .recap import RecapComposer, _lines, day_label

logger = logging.getLogger("hestia_athena")

USE_CASE = "athena.today"
MAX_CHARS = 160
FACTS_SECONDS = 15        # the page asks the facts, then the sentence: the modules are read once
RETRY_SECONDS = 600       # the model did not answer: the fixed sentence stays this long before trying again
EVENING_HOUR = 17         # offers like «How are you?» belong to the evening
OWN_PLACE = ("chronos", "hermes")   # the times come from the day, the notices have their own list: not from the pieces
_NAMES = re.compile(r"[,;]")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u20E3]")


def part_of_day(hour: int) -> str:
    return "night" if hour < 5 else "morning" if hour < 13 else "afternoon" if hour < EVENING_HOUR + 1 else "evening"


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _names(text: str) -> tuple[str, list[str]]:
    """«To do: A, B» → («To do: », [A, B]); a line without a list → ("", [line])."""
    head, sep, tail = text.partition(": ")
    if not sep:
        return "", [text]
    return head + sep, [n.strip() for n in _NAMES.split(tail) if n.strip()]


def assemble(day_items: list[dict], pieces: list[dict], *, hour: int, told: set[str] = frozenset()) -> dict[str, Any]:
    """Pure: the timed day + the pieces → the lists of the page, nothing said twice. ``told`` = modules whose steps are
    already on the path: of their piece only what the assistant did, the offers and the note are left."""
    timeline = []
    closed = {(i.get("module"), i.get("title"), i.get("at")) for i in day_items if i.get("state") == "done"}
    for i in day_items:                                  # planned again after it was done: said once, as done
        if i.get("state") == "done" or (i.get("module"), i.get("title"), i.get("at")) not in closed:
            timeline.append(dict(i))
    loose: list[dict] = []
    done: list[dict] = []
    handled: list[dict] = []
    offers: list[dict] = []

    def said(module: str, name: str) -> dict | None:
        return next((i for i in timeline if i.get("module") == module and _norm(i.get("title")) == _norm(name)), None)

    for p in pieces:
        module = str(p.get("module") or "")
        base = {"module": module, "area": str(p.get("title") or ""), "icon": str(p.get("icon") or ""),
                **({"private": True} if p.get("private") else {})}
        handled += [{**base, "text": t} for t in _lines(p.get("handled"))]
        if hour >= EVENING_HOUR:
            offers += [{**base, **a} for a in p.get("actions") or [] if isinstance(a, dict) and a.get("label")]
        if module in OWN_PLACE:
            continue
        if module in told:
            if p.get("note"):
                loose.append({**base, "text": str(p["note"]), "tone": ""})
            continue
        for t in _lines(p.get("done")):
            head, names = _names(t)
            left = []
            for name in names:
                hit = said(module, name) if head else None
                if hit:
                    hit["state"] = "done"
                else:
                    left.append(name)
            if left:
                done.append({**base, "text": head + ", ".join(left) if len(left) < len(names) else t})
        for row in p.get("next") or []:
            t = str((row or {}).get("text") or "").strip()
            if not t:
                continue
            if row.get("at"):
                timeline.append({"ref": "", "at": row["at"], "end": None, "all_day": False, "title": t, "detail": "",
                                 "kind": "plan", "module": module, "page": "", "state": "later"})
                continue
            head, names = _names(t)
            left = [n for n in names if not (head and said(module, n))]
            if not left:
                continue
            text = head + ", ".join(left) if len(left) < len(names) else t
            open_items = [i for i in timeline if i.get("module") == module and i.get("state") in ("next", "later")]
            if len(open_items) == 1 and not head:
                open_items[0]["detail"] = text            # «Push A · about 40 min» says what the planned workout is
            else:
                loose.append({**base, "text": text, "tone": str(row.get("tone") or "")})
        if p.get("note") and not any(str(p["note"]).rpartition(": ")[2] in str(i.get("detail") or "")
                                     for i in timeline if i.get("module") == module):
            loose.append({**base, "text": str(p["note"]), "tone": ""})

    timeline = path_.ordered(timeline)
    found = False
    for i in timeline:                                   # one «next» only, after what the pieces changed
        if i.get("state") in ("next", "later"):
            i["state"] = "later" if found else "next"
            found = True
    return {"timeline": timeline, "loose": loose, "done": done, "handled": handled, "offers": offers[:3]}


def _hhmm(value: Any) -> str:
    return str(value or "")[11:16]


def fixed_sentence(facts: dict[str, Any]) -> str:
    """The sentence without the model: what comes next, or that nothing does."""
    if facts.get("unread"):
        return tr("I can't read the calendar right now.")
    nxt = next((i for i in facts["timeline"] if i.get("state") == "next"), None)
    if nxt:
        return tr("Next, at {0}: {1}.", _hhmm(nxt.get("at")), nxt["title"]) if nxt.get("at") else tr("Next: {0}.", nxt["title"])
    if any(not i.get("all_day") for i in facts["timeline"]):
        return tr("Nothing else planned for today.")
    return tr("A free day: nothing planned.")


def fingerprint(facts: dict[str, Any], day: date, part: str) -> str:
    """The sentence is worth writing again only when one of these changes."""
    items = [(i.get("at"), i.get("title"), i.get("state") if i.get("state") in ("done", "next") else "")
             for i in facts["timeline"]]
    key = [day.isoformat(), part, items, len(facts["done"]), *(["unread"] if facts.get("unread") else [])]
    return hashlib.sha256(json.dumps(key, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def build_prompt(facts: dict[str, Any], now: datetime, part: str) -> str:
    """Caveman prompt: facts as compact lines. Private ones (mood) stay on their line of the page: never in the title."""
    state = {"done": "done", "past": "already over", "next": "NEXT", "later": "later"}
    rows = []
    for i in facts["timeline"][:14]:
        when = "all day" if i.get("all_day") else _hhmm(i.get("at")) or str(i.get("slot") or "no time")
        tag = state.get(str(i.get("state") or ""), "today")
        rows.append(f"[{when}|{tag}] {i['title']}" + (f" ({i['detail'][:80]})" if i.get("detail") else ""))
    rows += [f"[no time] {x['area']}: {x['text'][:120]}" for x in facts["loose"] if not x.get("private")][:6]
    rows += [f"[done] {x['area']}: {x['text'][:120]}" for x in facts["done"] if not x.get("private")][:6]
    return (
        f"Opening sentence of the owner's day page. now={day_label(now.date(), 'en')} {now:%H:%M}, {part}.\n"
        f"One or two short sentences, max {MAX_CHARS} characters in all: how the day is going, then what comes "
        "next, named with its time (just say it, never «the most important thing is»). Plain everyday words, no figures of speech. Plain text, no greeting, no question, no list, no emoji, no quotes. "
        "Only the facts below, nothing invented, no advice. Never name programs or modules.\n"
        "FACTS:\n" + ("\n".join(rows) or "nothing planned, nothing recorded"))


def clean_sentence(text: Any) -> str:
    """Model output → plain text within the limit, cut at a sentence; '' when it is not usable."""
    text = _EMOJI.sub("", re.sub(r"<[^>]+>|[*_`#]", "", str(text or "")))
    text = re.sub(r"\s+", " ", text).strip().strip("\"«»“”").strip()
    if len(text) <= MAX_CHARS + 40:
        return text
    cut = max(text.rfind(c, 0, MAX_CHARS + 40) for c in ".!?")
    return text[: cut + 1] if cut > 20 else ""


class TodayView:
    """The facts of today and the sentence about them."""

    def __init__(self, recap: RecapComposer, *, now: Callable[[], datetime] | None = None):
        self.recap = recap
        self._now = now or datetime.now
        self._facts_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._facts: tuple[float, dict[str, Any]] | None = None
        self._sentence: tuple[str, str] = ("", "")       # (fingerprint, text)
        self._failed: tuple[str, float] = ("", 0.0)      # (fingerprint, when)
        self.steps = path_.Steps(recap)
        self._not_today: tuple[str, set[str]] = ("", set())      # (day, steps he does not want today)
        self._skipped: dict[str, tuple[str, dict]] = {}          # step → (module, call that brings it back), until the restart
        self.on_change: Callable[[], Any] = lambda: None

    def _day_items(self, day: date) -> list[dict] | None:
        """The timed things of the day; None = the calendar did not answer (never «nothing planned»)."""
        try:
            status, payload = self.recap._route("chronos", "GET", "api/agenda/day", query={"date": day.isoformat()})
            if status < 400 and isinstance(payload, dict):
                return [i for i in payload.get("items") or [] if isinstance(i, dict) and i.get("title")]
            logger.warning("[🔄] event=today_agenda_failed status=%s fallback=without_times", status)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=today_agenda_failed error=%s fallback=without_times", exc)
        return None

    def facts(self, *, fresh: bool = False) -> dict[str, Any]:
        with self._facts_lock:
            if not fresh and self._facts and time.monotonic() - self._facts[0] < FACTS_SECONDS:
                return self._facts[1]
            now = self._now()
            day = now.date()
            with ThreadPoolExecutor(max_workers=3) as pool:
                items, pieces, steps = (pool.submit(self._day_items, day), pool.submit(self.recap.collect, day, day),
                                        pool.submit(self.steps.collect, day))
                timed, answers = items.result(), steps.result()
                laid = path_.lay(timed or [], answers, now=now if now.tzinfo else now.astimezone(), skipped=self.not_today(day))
                out = assemble(laid, pieces.result(), hour=now.hour, told={a["module"] for a in answers})
            out.update(unread=timed is None, date=day.isoformat(), part=part_of_day(now.hour))
            out["key"] = fingerprint(out, day, out["part"])
            self._facts = (time.monotonic(), out)
            return out

    # ── what he does with a step ────────────────────────────────────────────
    def not_today(self, day: date) -> set[str]:
        return set(self._not_today[1]) if self._not_today[0] == day.isoformat() else set()

    def kept(self) -> dict[str, Any]:
        return {"day": self._not_today[0], "steps": sorted(self._not_today[1])}

    def take_kept(self, kept: dict[str, Any]) -> None:
        day, steps = str(kept.get("day") or ""), set(kept.get("steps") or [])
        self._not_today = (day, steps | self._not_today[1]) if day == self._not_today[0] or not self._not_today[0] else self._not_today

    def act(self, what: str, ref: str, tapped: str = "") -> dict[str, Any]:
        """``do`` · ``undo`` · ``skip`` a step (its id or his words). The module does it; «not today» of a step without its own
        call is kept here until midnight. Answers the day as it is afterwards."""
        day = self._now().date()
        if tapped and tapped != day.isoformat():         # tapped without network on a day that is over: nothing is left to do
            return {"done": True, "what": what, "id": ref, "title": "", "day": self.view()}
        if what == "undo" and ref in self.not_today(day):
            self._not_today[1].discard(ref)
            self.on_change()
            return {"done": True, "what": what, "id": ref, "title": "", "day": self.view()}
        if what == "undo" and ref in self._skipped:
            module, back = self._skipped.pop(ref)
            return self._call({"module": module, "ref": ref, "title": ""}, back, what)
        step = path_.find(self.facts()["timeline"], ref)
        if not step and tapped and what == "skip":       # its hour went by meanwhile: it is not on the path any more
            return {"done": True, "what": what, "id": ref, "title": "", "day": self.view()}
        if not step:
            return {"done": False, "error": tr("I don't find this in your day.")}
        call = step.get("own_skip" if what == "skip" else what)
        if call:
            out = self._call(step, call, what)
            if what == "skip" and out["done"] and call.get("back"):
                self._skipped[step["ref"]] = (step["module"], call["back"])
            return {**out, "can_undo": bool(call.get("back"))} if what == "skip" else out
        elif what == "skip" and step.get("kind") == "step":
            self._not_today = (day.isoformat(), self.not_today(day) | {step["ref"]})
            self.on_change()
        else:
            return {"done": False, "open": {"module": step["module"], "page": step["page"]}, "title": step["title"], "label": step.get("label") or ""}
        logger.info("event=day_step what=%s step=%s", what, step["ref"])
        return {"done": True, "what": what, "id": step["ref"], "title": step["title"], "can_undo": True, "day": self.view()}

    def _call(self, step: dict, call: dict, what: str) -> dict[str, Any]:
        """The module does it; the answer is the day as it is afterwards."""
        try:
            status, got = self.recap._route(step["module"], call["method"], call["path"], body=call.get("body"), timeout=15)
        except Exception as exc:  # noqa: BLE001
            logger.warning("event=day_step_failed what=%s step=%s error=%s", what, step["ref"], exc)
            status, got = 503, failures.why(exc).body()
        if status >= 400:
            said = (got or {}).get("detail") if isinstance(got, dict) else ""
            return {"done": False, "error": str(said or failures.of_answer(status, got).text)}
        self._facts = None
        logger.info("event=day_step what=%s step=%s", what, step["ref"])
        return {"done": True, "what": what, "id": step["ref"], "title": step["title"], "day": self.view()}

    def prepare(self) -> dict[str, Any]:
        """The morning job: the day is read and its sentence written before he opens it. Nobody is told."""
        facts = self.view()
        return {"items": len(facts["timeline"]), "written": self.write()["written"]}

    def view(self) -> dict[str, Any]:
        """The page: facts now; ``headline.written`` false = ask :meth:`write` for the assistant's own sentence."""
        facts = self.facts(fresh=True)
        key, text = self._sentence
        written = bool(text) and key == facts["key"]
        return {**facts, "headline": {"text": text if written else fixed_sentence(facts), "written": written}}

    def write(self) -> dict[str, Any]:
        """The sentence, written by the model when the day changed since the last one."""
        with self._write_lock:                            # two clients at once = one call to the model
            facts = self.facts()
            key = facts["key"]
            if self._sentence[0] == key:
                return {"text": self._sentence[1], "written": True}
            fallback = {"text": fixed_sentence(facts), "written": False}
            if facts.get("unread"):
                return fallback
            if self._failed[0] == key and time.monotonic() - self._failed[1] < RETRY_SECONDS:
                return fallback
            try:
                status, payload = self.recap._route(
                    "oracle", "POST", "api/llm/generate", timeout=60,
                    body={"prompt": build_prompt(facts, self._now(), facts["part"]), "use_case": USE_CASE, "voice": True})
                text = clean_sentence((payload or {}).get("response") or (payload or {}).get("text")
                                      if isinstance(payload, dict) else payload) if status < 400 else ""
                if text:
                    self._sentence = (key, text)
                    logger.info("event=today_sentence_written chars=%d part=%s", len(text), facts["part"])
                    return {"text": text, "written": True}
                logger.warning("[🔄] event=today_sentence_fallback reason=oracle_status_%s", status)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[🔄] event=today_sentence_fallback reason=oracle_error error=%s", exc)
            self._failed = (key, time.monotonic())
            return fallback


def telegram_card(view: dict[str, Any], waiting: int = 0) -> dict[str, Any]:
    """The same day as one card (``hestia_common.display``)."""
    from hestia_common.display import action, display, item

    rows = []
    for i in view["timeline"]:
        when = path_.when(i)
        mark = tr("alt3::done") if i.get("state") == "done" else ""
        rows.append(item(f"{when} {i['title']}", [mark or i.get("detail")],
                         tone="success" if i.get("state") == "done" else "info" if i.get("state") == "next" else ""))
    rows += [item(x["text"], tone=x["tone"] if x.get("tone") in ("warning", "danger") else "") for x in view["loose"]]
    lines = [view["headline"]["text"]]
    if waiting:
        lines.append(tr("One thing waits for your answer.") if waiting == 1
                     else tr("{0} things wait for your answer.", waiting))
    if view["handled"]:
        lines.append(tr("I took care of it: ") + "; ".join(x["text"] for x in view["handled"][:4]))
    offers = [action(o["label"], o["command"]) for o in view["offers"] if o.get("command")]
    todo = [i for i in view["timeline"] if i.get("kind") == "step" and i.get("state") in ("next", "later") and i.get("do")]
    offers = [*(action(tr("Done: {0}", i["title"]), "day_step", {"step": i["ref"], "what": "do"}) for i in todo[:4]), *offers]
    return display(tr("Your day"), lines=lines, items=rows[:14],
                   footer=tr("and {0} more", len(rows) - 14) if len(rows) > 14 else "",
                   actions=[*offers, action(tr("New event"), "create_event")])
