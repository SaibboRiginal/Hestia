"""Psyche — how the owner feels over time («Mood», dossier docs/work/2026-10-30-mood-diary).

A check-in is one row ``mood``: mood 1–5 (required), energy and stress 1–5 (optional), labels and causes from a
closed vocabulary, a note, and — when it came from chat — the owner's own words (``quote``). Rows come from a tap
(Home, page, Telegram, the evening check-in), from a tool, or from Oracle's quiet capture (``capture``: a chat
capture within ``psyche.capture.merge_minutes`` of the previous one of the same day updates it instead of adding).
Everything derived (day summary, trend, insights, signals, recap) is computed here, deterministically; no model.
"""
from __future__ import annotations

import logging
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common import occurred
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, parse_dt
from hestia_common import i18n
from hestia_common.display import number
from hestia_common.i18n import t as tr, word_set  # fixed texts in the owner's language

logger = logging.getLogger("hestia_psyche.service")

KIND = "mood"
REFUSED = "refused"                                       # what the owner said is not so: a pattern not to show again
# Stored values (English); people read them through tr (catalog «mood::…» / «cause::…»).
LABELS = ("tired", "charged", "calm", "happy", "motivated", "bored", "nervous", "anxious", "sad", "down",
          "angry", "sick")
CAUSES = ("work", "sleep", "people", "health", "sport", "money", "home", "free_time", "weather")
SOURCES = ("chat", "tap", "webui", "telegram", "external", "checkin")
MOOD_WORDS = {1: "mood::very low", 2: "mood::low", 3: "mood::so-so", 4: "mood::good", 5: "mood::great"}   # shown through tr
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
QUOTE_MAX = 200


def label_text(label: str) -> str:
    """A stored mood label (``tired``) in the owner's language."""
    return tr(f"mood::{label}")


def cause_text(cause: str) -> str:
    """A stored cause (``free_time``) in the owner's language."""
    return tr(f"cause::{cause}")
NOTE_MAX = 1000


def _level(value: Any, field: str, required: bool = False) -> int | None:
    if value in (None, ""):
        if required:
            raise Invalid(tr("{0}: a number from 1 to 5 is needed", field))
        return None
    try:
        n = int(round(float(str(value).replace(",", "."))))
    except (ValueError, OverflowError) as exc:
        raise Invalid(tr("{0}: a number from 1 to 5 is needed", field)) from exc
    if not 1 <= n <= 5:
        raise Invalid(tr("{0}: a number from 1 to 5 is needed", field))
    return n


def _fold(text: Any) -> str:
    """Lower case without accents: «Café», «cafe» and «CAFÉ» are the same word."""
    t = unicodedata.normalize("NFD", str(text or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("_", " ")


def _vocab(values: Any, allowed: tuple[str, ...], prefix: str = "") -> list[str]:
    """Keep only words of the vocabulary, in order, no duplicates. The owner may write the stored value (``tired``)
    or its word in any language of the catalog (``mood::tired`` → its translation), case and accent tolerant."""
    if isinstance(values, str):
        values = [v for v in values.replace(";", ",").split(",")]
    norm = {_fold(a): a for a in allowed}
    if prefix:
        for code in i18n.languages():
            texts = i18n.catalog("messages", code)
            for a in allowed:
                said = texts.get(f"{prefix}::{a}")
                if isinstance(said, str) and said:
                    norm.setdefault(_fold(said), a)
    out: list[str] = []
    for v in values or []:
        key = _fold(v)
        if key in norm and norm[key] not in out:
            out.append(norm[key])
    return out


def mood_word(level: int | float | None) -> str:
    return tr(MOOD_WORDS.get(int(round(level)), "")) if level else ""


class Psyche:
    def __init__(self, store, get: Callable[..., Any], *, tz_name: str = "Europe/Rome"):
        self.store = store
        self.get = get
        self.tz = ZoneInfo(tz_name)

    def now(self) -> datetime:
        return occurred.now(self.tz)

    def today(self) -> date:
        return self.now().date()

    # ── writing ─────────────────────────────────────────────────────────────
    def _clean(self, body: dict, old: dict | None = None) -> dict:
        old = old or {}
        d = dict(old)
        if "mood" in body or not old:
            d["mood"] = _level(body.get("mood"), "mood", required=True)
        for f in ("energy", "stress"):
            if f in body:
                d[f] = _level(body.get(f), f)
            else:
                d.setdefault(f, None)
        if "labels" in body or not old:
            d["labels"] = _vocab(body.get("labels"), LABELS, "mood")
        if "causes" in body or not old:
            d["causes"] = _vocab(body.get("causes"), CAUSES, "cause")
        if "note" in body or not old:
            d["note"] = str(body.get("note") or "").strip()[:NOTE_MAX]
        if "quote" in body or not old:
            d["quote"] = str(body.get("quote") or "").strip()[:QUOTE_MAX]
        if "date" in body and body.get("date") or not old:
            d["date"] = self._day(body.get("date")).isoformat()
            if old and d["date"] != old.get("date"):
                d["at"] = self._at(d["date"])
        if "seen" in body:                                       # the owner read what was written for them
            d["seen"] = bool(body.get("seen"))
        if not old:
            source = str(body.get("source") or "webui").strip().lower()
            d["source"] = source if source in SOURCES else "webui"
            d["at"] = self._at(d["date"], str(body.get("at") or ""))
            d["created_at"] = now_iso()
        return d

    def _day(self, value: Any) -> date:
        if not value:
            return self.today()
        text = str(value).strip().lower()
        if text in word_set("date.today"):
            return self.today()
        if text in word_set("date.yesterday"):
            return self.today() - timedelta(days=1)
        try:
            d = date.fromisoformat(text[:10])
        except ValueError as exc:
            raise Invalid(tr("date: use YYYY-MM-DD, «today» or «yesterday»")) from exc
        if d > self.today():
            raise Invalid(tr("date: it can't be in the future"))
        return d

    def _at(self, day: str, said: str = "") -> str:
        """The hour of an entry: now, 21:00 for a day of the past, or the one it had (an entry put back after «Undo»)."""
        now, had = self.now(), parse_dt(said) if said else None
        if had and had <= now and had.astimezone(self.tz).date().isoformat() == day:
            return had.astimezone(self.tz).isoformat()
        if day == now.date().isoformat():
            return now.isoformat()
        return datetime.combine(date.fromisoformat(day), datetime.min.time().replace(hour=21), self.tz).isoformat()

    def _write(self, mid: str, d: dict) -> dict:
        self.store.upsert(KIND, mid, {k: v for k, v in d.items() if k != "id"}, ref_id=d["date"], at=d["at"])
        return self.view({**d, "id": mid})

    def log(self, body: dict) -> dict:
        d = self._clean(body)
        return self._write(new_id("m-"), d)

    def update(self, mid: str, body: dict) -> dict:
        old = self.find(mid)
        return self._write(old["id"], self._clean(body, old))

    def delete(self, mid: str) -> dict:
        row = self.find(mid)
        self.store.delete(KIND, row["id"])
        return {"deleted": True, "id": row["id"]}

    def capture(self, body: dict) -> dict:
        """Oracle's quiet capture from chat: merge into today's last chat capture when it is recent enough."""
        body = {**body, "source": "chat"}
        merge = int(self.get("psyche.capture.merge_minutes", 120) or 0)
        last = self._last_chat_capture()
        if last and merge > 0:
            age = self.now() - (parse_dt(last.get("updated_at") or last.get("at")) or self.now())
            if age <= timedelta(minutes=merge):
                quote = " · ".join(q for q in (last.get("quote"), str(body.get("quote") or "").strip()) if q)
                merged = {**body, "seen": False, "labels": list(dict.fromkeys((last.get("labels") or [])
                                                               + _vocab(body.get("labels"), LABELS, "mood"))),
                          "causes": list(dict.fromkeys((last.get("causes") or [])
                                                       + _vocab(body.get("causes"), CAUSES, "cause"))),
                          "quote": quote[-QUOTE_MAX:]}
                if not str(body.get("note") or "").strip():
                    merged.pop("note", None)                     # nothing new to say: what was noted before stays
                for f in ("energy", "stress"):
                    if merged.get(f) in (None, ""):
                        merged[f] = last.get(f)
                d = self._clean(merged, last)
                d["updated_at"] = now_iso()
                out = self._write(last["id"], d)
                logger.info("event=psyche_capture_merged id=%s mood=%s", last["id"], d["mood"])
                return {**out, "merged": True}
        d = self._clean(body)
        d["updated_at"] = now_iso()
        out = self._write(new_id("m-"), d)
        logger.info("event=psyche_capture_saved id=%s mood=%s labels=%s", out["id"], d["mood"], d["labels"])
        return {**out, "merged": False}

    def undo_capture(self) -> dict:
        last = self._last_chat_capture()
        if not last:
            return {"deleted": False}
        self.store.delete(KIND, last["id"])
        logger.info("event=psyche_capture_undone id=%s", last["id"])
        return {"deleted": True, "id": last["id"], "item": self.view(last)}

    def _last_chat_capture(self) -> dict | None:
        today = self.today().isoformat()
        rows = [r for r in self.entries() if r["date"] == today and r.get("source") == "chat"]
        return rows[-1] if rows else None

    # ── reading ─────────────────────────────────────────────────────────────
    def view(self, d: dict) -> dict:
        return {**d, "mood_word": mood_word(d.get("mood"))}

    def entries(self, start: date | None = None, end: date | None = None) -> list[dict]:
        """Check-ins oldest first (by day, then time)."""
        self.store.refresh()
        rows = [self.view(r) for r in self.store.items(KIND)]
        if start:
            rows = [r for r in rows if r.get("date", "") >= start.isoformat()]
        if end:
            rows = [r for r in rows if r.get("date", "") <= end.isoformat()]
        return sorted(rows, key=lambda r: (r.get("date", ""), str(r.get("at") or "")))

    def find(self, mid: str) -> dict:
        self.store.refresh()
        row = self.store.data(KIND, str(mid or "").strip())
        if not row:
            raise NotFound(tr("Mood entry not found."))
        return row

    @staticmethod
    def summary(rows: list[dict]) -> dict | None:
        """One day: the last check-in wins (it is how the day ended), plus min/max and every label."""
        if not rows:
            return None
        last = rows[-1]
        energies = [r["energy"] for r in rows if r.get("energy")]
        stresses = [r["stress"] for r in rows if r.get("stress")]
        return {"date": last["date"], "mood": last["mood"], "mood_word": mood_word(last["mood"]),
                "min": min(r["mood"] for r in rows), "max": max(r["mood"] for r in rows),
                "energy": energies[-1] if energies else None, "stress": stresses[-1] if stresses else None,
                "labels": list(dict.fromkeys(l for r in rows for l in r.get("labels") or [])),
                "causes": list(dict.fromkeys(c for r in rows for c in r.get("causes") or [])),
                "said": next((str(r.get(k)) for r in reversed(rows) for k in ("note", "quote") if r.get(k)), ""), "count": len(rows)}

    def days(self, n: int = 30, end: date | None = None) -> list[dict]:
        """Per-day summaries of the last ``n`` days (only days with check-ins), oldest first."""
        end = end or self.today()
        start = end - timedelta(days=max(1, int(n)) - 1)
        by_day: dict[str, list[dict]] = {}
        for r in self.entries(start, end):
            by_day.setdefault(r["date"], []).append(r)
        return [self.summary(v) for _, v in sorted(by_day.items())]

    def today_view(self, day: str = "") -> dict:
        """One day (today, or one of the past), the days before it, and what was written from chat and not yet read by the owner."""
        d = self._day(day)
        rows, every = self.entries(d, d), self.entries()
        since = (self.today() - timedelta(days=3)).isoformat()
        wrote = [r for r in every if r.get("source") == "chat" and not r.get("seen") and r["date"] >= since]
        return {"date": d.isoformat(), "items": list(reversed(rows)), "summary": self.summary(rows),
                "recent": list(reversed(self.days(14, d - timedelta(days=1))))[:5], "captured": wrote[-1] if wrote else None, "entries": len(every)}

    # ── how it goes ─────────────────────────────────────────────────────────
    def trend(self) -> dict:
        """«How I'm doing»: five weeks from a Monday, the days of the week, the one thing worth saying."""
        today = self.today()
        first = today - timedelta(days=today.weekday() + 28)
        days = {d["date"]: d for d in self.days((today - first).days + 1)}
        weekdays, patterns, found = self.weekdays(), self.patterns(), self.insights()
        return {"from": first.isoformat(), "to": today.isoformat(), "days": days, "weekdays": weekdays, "pattern": patterns[0] if patterns else None,
                "stats": found["stats"], "previous": found["previous"], "enough": found["enough"], "missing": max(0, found["min_days"] - found["stats"]["days"]),
                "sentences": [t for t in found["sentences"] if t not in found["apart"]], "best": tr(found["best"]) if found.get("best") else None, "worst": tr(found["worst"]) if found.get("worst") else None,
                "entries": len(self.entries())}

    def weekdays(self) -> list[dict]:
        """Average of each day of the week over 90 days; a day with fewer than two notes says nothing."""
        by: dict[int, list[int]] = {}
        for d in self.days(90):
            by.setdefault(date.fromisoformat(d["date"]).weekday(), []).append(d["mood"])
        return [{"day": WEEKDAYS[k], "name": tr(WEEKDAYS[k]), "mood": round(mean(by[k]), 2) if len(by.get(k, [])) >= 2 else None, "notes": len(by.get(k, []))}
                for k in range(7)]

    def patterns(self) -> list[dict]:
        """What goes together with the days, from the causes the owner marked in 60 days: at least three times, and clearly more often than
        on the other days. It says what comes together, never what causes what. Refused ones are not shown again."""
        self.store.refresh()
        days, out = self.days(60), []
        refused = self.refused()
        for c in CAUSES:
            with_it, without = [d for d in days if c in d["causes"]], [d for d in days if c not in d["causes"]]
            if len(with_it) < 3 or len(without) < 3:
                continue
            for kind, test in (("bad", lambda d: d["mood"] <= 2), ("good", lambda d: d["mood"] >= 4)):
                n, usual = sum(map(test, with_it)), sum(map(test, without)) / len(without)
                share = n / len(with_it)
                if n >= 3 and share >= .6 and share - usual >= .25 and f"{c}.{kind}" not in refused:
                    text = tr("When you name «{0}», the day is almost always a heavy one.", cause_text(c)) if kind == "bad" else tr("When you name «{0}», the day is almost always a good one.", cause_text(c))
                    out.append({"key": f"{c}.{kind}", "cause": c, "kind": kind, "times": n, "of": len(with_it), "text": text, "gap": round(share - usual, 2)})
        return sorted(out, key=lambda p: -p["gap"])

    def refused(self) -> set[str]:
        return {r["id"] for r in self.store.items(REFUSED)}

    def refuse(self, key: str, back: bool = False) -> dict:
        """«It is not so»: that pattern is not shown again (``back`` = undo)."""
        cause, _, kind = str(key or "").partition(".")
        if cause not in CAUSES or kind not in ("bad", "good"):
            raise Invalid(tr("invalid state"))
        if back:
            self.store.delete(REFUSED, key)
        else:
            self.store.upsert(REFUSED, key, {"at": now_iso()})
        return {"key": key, "refused": not back}

    def history(self, days: int = 30) -> dict:
        days = max(1, min(int(days or 30), 366))
        summaries = self.days(days)
        start = self.today() - timedelta(days=days - 1)
        return {"days": summaries, "items": list(reversed(self.entries(start))), "stats": self._stats(summaries),
                "from": start.isoformat(), "to": self.today().isoformat()}

    @staticmethod
    def _stats(summaries: list[dict]) -> dict:
        moods = [d["mood"] for d in summaries]
        energies = [d["energy"] for d in summaries if d.get("energy")]
        return {"days": len(summaries), "mood_avg": round(mean(moods), 2) if moods else None,
                "energy_avg": round(mean(energies), 2) if energies else None,
                "good_days": sum(m >= 4 for m in moods), "bad_days": sum(m <= 2 for m in moods)}

    # ── coaching (deterministic) ────────────────────────────────────────────
    def insights(self) -> dict:
        """Plain sentences about the last 30 days vs the 30 before; never causes, only what goes together."""
        min_days = int(self.get("psyche.insights.min_days", 7) or 7)
        today = self.today()
        recent = self.days(30)
        before = self.days(30, today - timedelta(days=30))
        stats, prev = self._stats(recent), self._stats(before)
        out: dict[str, Any] = {"stats": stats, "previous": prev, "sentences": [], "enough": len(recent) >= min_days,
                               "min_days": min_days, "apart": []}
        if len(recent) < min_days:
            missing = min_days - len(recent)
            out["sentences"].append((tr("1 more day with the mood noted is needed to see a trend.") if missing == 1 else tr("{0} more days with the mood noted are needed to see a trend.", missing)))
            return out
        s = out["sentences"]
        s.append(tr("Last 30 days: average mood {0} out of 5 ({1}), {2} good days and {3} bad days.", number(stats['mood_avg']), mood_word(stats['mood_avg']), stats['good_days'], stats['bad_days']))
        if prev["mood_avg"] is not None and prev["days"] >= min_days:
            delta = stats["mood_avg"] - prev["mood_avg"]
            if abs(delta) >= 0.3:
                s.append((tr("Compared with the month before it goes better ({0} → {1}).", number(prev['mood_avg']), number(stats['mood_avg'])) if delta > 0 else tr("Compared with the month before it goes worse ({0} → {1}).", number(prev['mood_avg']), number(stats['mood_avg']))))
            else:
                s.append(tr("Compared with the month before it is stable."))
        if stats["energy_avg"] is not None:
            s.append(tr("Average energy {0} out of 5.", number(stats['energy_avg'])))
        wd = {w["day"]: w["mood"] for w in self.weekdays() if w["mood"] is not None}
        if len(wd) >= 3:
            best, worst = max(wd, key=wd.get), min(wd, key=wd.get)
            if wd[best] - wd[worst] >= 0.8:
                s.append(tr("The day that usually goes best is {0}, the heaviest {1}.", tr(best), tr(worst)))
                out["apart"].append(s[-1])
                out["weekdays"] = wd
                out["best"], out["worst"] = best, worst
        found = self.patterns()[:1]
        s += [p["text"] for p in found]
        out["apart"] += [p["text"] for p in found]
        said = self.refused() | {p["key"] for p in found}
        labels = Counter(l for d in recent for l in d["labels"])
        if labels:
            top = [f"{label_text(l)} ({n})" for l, n in labels.most_common(3)]
            s.append(tr("The most frequent words: ") + ", ".join(top) + ".")
        bad_causes = Counter(c for d in recent if d["mood"] <= 2 for c in d["causes"])
        if bad_causes:
            c, n = bad_causes.most_common(1)[0]
            if n >= 2 and f"{c}.bad" not in said:
                s.append(tr("On bad days «{0}» comes up often ({1} times).", cause_text(c), n))
        good_causes = Counter(c for d in recent if d["mood"] >= 4 for c in d["causes"])
        if good_causes:
            c, n = good_causes.most_common(1)[0]
            if n >= 2 and f"{c}.good" not in said:
                s.append(tr("On good days there is often «{0}» ({1} times).", cause_text(c), n))
        out["labels"] = dict(labels.most_common(8))
        return out

    def streak(self, test: Callable[[dict], bool], field_days: list[dict]) -> int:
        """Consecutive days ending today or yesterday whose summary passes ``test``."""
        by_date = {d["date"]: d for d in field_days}
        day = self.today()
        if day.isoformat() not in by_date:
            day -= timedelta(days=1)
        n = 0
        while day.isoformat() in by_date and test(by_date[day.isoformat()]):
            n += 1
            day -= timedelta(days=1)
        return n

    def signals(self) -> tuple[list[dict], list[dict]]:
        from hestia_common.signals_client import iso_week, last_weeks, metric, signal
        recent = self.days(28)
        sigs: list[dict] = []
        last7 = [d["mood"] for d in recent if d["date"] > (self.today() - timedelta(days=7)).isoformat()]
        prev21 = [d["mood"] for d in recent if d["date"] <= (self.today() - timedelta(days=7)).isoformat()]
        if len(last7) >= 3 and len(prev21) >= 5 and mean(prev21) - mean(last7) >= 1:
            sigs.append(signal("mood_drop", tr("Mood going down: average {0} in the last 7 days against {1} before.", number(mean(last7)), number(mean(prev21))), kind="trend", severity="warning",
                               metrics={"last7": round(mean(last7), 2), "before": round(mean(prev21), 2)},
                               page="mood"))
        low = self.streak(lambda d: d["mood"] <= 2, recent)
        if low >= 3:
            sigs.append(signal("low_streak", tr("{0} days in a row with low mood.", low), kind="streak",
                               severity="warning", metrics={"days": low}, page="mood", ttl_days=2))
        tired = self.streak(lambda d: bool(d.get("energy")) and d["energy"] <= 2, recent)
        if tired >= 3:
            sigs.append(signal("energy_low", tr("{0} days in a row with little energy: a lighter week might help.", tired), kind="streak", severity="warning",
                               metrics={"days": tired}, page="mood", ttl_days=2))
        good = self.streak(lambda d: d["mood"] >= 4, recent)
        if good >= 5:
            sigs.append(signal("good_streak", tr("{0} days in a row in a good mood.", good), kind="milestone",
                               severity="info", metrics={"days": good}, page="mood", ttl_days=2))
        mets: list[dict] = []
        by_week: dict[str, list[dict]] = {}
        for d in self.days(12 * 7):
            by_week.setdefault(iso_week(date.fromisoformat(d["date"])), []).append(d)
        for week in last_weeks(12, self.today()):
            rows = by_week.get(week) or []
            if not rows:
                continue
            mets.append(metric("mood.avg", week, mean(r["mood"] for r in rows), tr("Average mood")))
            energies = [r["energy"] for r in rows if r.get("energy")]
            if energies:
                mets.append(metric("mood.energy", week, mean(energies), tr("Average energy")))
        return sigs, mets

    def recap(self, day: date, nxt: date) -> dict:
        rows = self.entries(day, day)
        s = self.summary(rows)
        done = []
        if s:
            extra = ", ".join(label_text(l) for l in s["labels"][:3])
            done.append({"text": tr("Mood {0}/5 · {1}", s['mood'], s['mood_word']) + (f" · {extra}" if extra else ""),
                         "tone": "success" if s["mood"] >= 4 else "warning" if s["mood"] <= 2 else ""})
        recent = self.days(14, day)
        nxt_lines = []
        if self.streak(lambda d: bool(d.get("energy")) and d["energy"] <= 2, recent) >= 3:
            nxt_lines.append({"text": tr("For a few days you've had little energy: go easy tomorrow.") if nxt > self.today()
                              else tr("For a few days you've had little energy: go easy today."), "tone": "info"})
        elif self.streak(lambda d: d["mood"] <= 2, recent) >= 3:
            nxt_lines.append({"text": tr("A few heavy days in a row: tomorrow treat yourself to something nice.") if nxt > self.today()
                              else tr("A few heavy days in a row: today treat yourself to something nice."),
                              "tone": "info"})
        actions = [] if s else [{"label": tr("How are you?"), "command": "mood_log"}]
        return {"done": done, "next": nxt_lines, "actions": actions}

    def context_text(self, budget: int = 400) -> str:
        days = self.days(7)
        if not days:
            return "Mood: no data in the last 7 days."  # hidden text for the model: English
        parts = [f"{d['date'][8:10]}/{d['date'][5:7]} {d['mood']}/5" + (f" ({', '.join(d['labels'][:2])})"
                                                                       if d["labels"] else "") for d in days]
        return ("Mood of the last 7 days: " + "; ".join(parts))[:max(80, int(budget))]

    def checkin(self) -> dict | None:
        """Agenda job: the evening question, only when today has no check-in (the module decides, Hermes sends)."""
        if self.entries(self.today(), self.today()):
            return None
        base = "/api/mood"
        actions = [{"id": f"m{n}", "label": label, "text": label, "service": "psyche", "method": "POST",
                    "path": base, "body": {"mood": n, "source": "checkin"}, "resolves": True,
                    **({"style": "primary"} if n == 4 else {})}
                   for n, label in ((2, tr("Down")), (3, tr("So-so")), (4, tr("Good")))]
        return {"key": "psyche.checkin", "text": tr("How did today go?"), "actions": actions}
