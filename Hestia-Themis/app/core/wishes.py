"""«Ask for it in words» (docs/work/2026-12-22-pages-redesign §3.6): the owner writes what bothers him, the model picks the
setting and the new value, the owner sees old and new and says yes. Nothing is saved here: the yes is a normal change.

The model only chooses among what it is given; the value goes through the same validation as a hand-made change."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from hestia_common.i18n import t as tr

from .validation import SettingValueError, validate

logger = logging.getLogger("hestia_themis")

USE_CASE = "themis.wishes"
MAX_CHANGES = 3
_SKIP_TYPES = {"object"}             # providers, chains…: they have their own page

_PROMPT = """The owner writes what he wants different in his assistant. Pick the settings to change, among these only
(key | name | value now | allowed values | what it does):
{lines}
Owner: "{text}"
Reply ONLY JSON, one of:
{{"changes":[{{"key":"<key>","value":<new value>}}]}}  one change, at most {limit} when the words really ask for more
{{"agenda":true}}  it is about when (an hour, the morning, the evening, a day, the weekend) she writes, reminds or does something by herself, or
whether she tells a thing at all
{{"changes":[]}}  nothing here does what he asks
Rules: value = one of the allowed ones, or inside the limits, same type and unit as now. «less», «more», «a bit» -> a sensible step from the
value now. Never a value equal to the one now. Never invent a key."""


def _allowed(d: dict) -> str:
    options = [o.get("value") for o in d.get("options") or [] if isinstance(o, dict)]
    if options:
        return " / ".join(f"{o.get('value')} ({o.get('label')})" if str(o.get("label")) != str(o.get("value")) else str(o.get("value"))
                          for o in d["options"])[:400]
    kind = str(d.get("type") or "")
    if kind == "bool":
        return "true / false"
    limits = "..".join("" if d.get(k) is None else str(d[k]) for k in ("min", "max"))
    return " ".join(x for x in (kind, limits if limits != ".." else "", str(d.get("unit") or "")) if x)


def _line(d: dict) -> str:
    value = json.dumps(d.get("value"), ensure_ascii=False)
    return " | ".join([d["key"], str(d.get("label") or ""), value[:120], _allowed(d), re.sub(r"\s+", " ", str(d.get("help") or ""))[:140]])


def _candidates(items: list[dict], local: list[dict]) -> dict[str, dict]:
    """What the owner may ask for: every setting for people, plus the choices of the client he writes from (theme…)."""
    out = {i["key"]: i for i in items if not i.get("technical") and i.get("type") not in _SKIP_TYPES}
    for row in local[:40]:
        key, options = str(row.get("key") or ""), row.get("options")
        if key and key not in out and (row.get("type") == "bool" or isinstance(options, list)):
            out[key] = {"key": key, "label": str(row.get("label") or key)[:80], "help": str(row.get("help") or "")[:200],
                        "type": "bool" if row.get("type") == "bool" else "enum", "value": row.get("value"), "options": [o for o in options or [] if isinstance(o, dict)][:60]}
    return out


def _json(raw: str) -> dict:
    found = re.search(r"\{.*\}", raw or "", re.S)
    data = json.loads(found.group(0)) if found else None
    if not isinstance(data, dict):
        raise ValueError("no JSON object in the answer")
    return data


def understand(hub, items: list[dict], text: str, local: list[dict] | None = None) -> dict[str, Any]:
    """The owner's words → ``{"kind": "change", "changes": [{key, label, before, value}]}`` · ``{"kind": "agenda"}`` (a matter of
    the agenda: «Notices and planned things») · ``{"kind": "none"}``. Raises when the model does not answer."""
    known = _candidates(items, [r for r in local or [] if isinstance(r, dict)])
    prompt = _PROMPT.format(lines="\n".join(_line(d) for d in known.values()), text=text[:500].replace('"', "'"), limit=MAX_CHANGES)
    answer = hub.ok("oracle", "POST", "api/llm/generate", body={"prompt": prompt, "use_case": USE_CASE}, timeout=45)
    data = _json(str(answer.get("response") or answer.get("raw") or "") if isinstance(answer, dict) else str(answer))
    if data.get("agenda") is True:
        return {"kind": "agenda"}
    changes: list[dict] = []
    for c in data.get("changes") or []:
        d = known.get(str(c.get("key") or "")) if isinstance(c, dict) else None
        if not d or any(x["key"] == d["key"] for x in changes):
            continue
        try:
            value = validate(d, c.get("value"))
        except SettingValueError as exc:
            logger.info("[🔄] event=wish_value_refused key=%s error=%s", d["key"], exc)
            continue
        if value != d.get("value"):
            changes.append({"key": d["key"], "label": tr(str(d.get("label") or d["key"])), "before": d.get("value"), "value": value})
    logger.info("event=wish_understood changes=%s", ",".join(c["key"] for c in changes) or "none")
    return {"kind": "change", "changes": changes[:MAX_CHANGES]} if changes else {"kind": "none"}
