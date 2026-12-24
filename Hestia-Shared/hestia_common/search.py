"""Search providers — what a module gives to the WebUI «Search everything» box (Ctrl+K or `/`).

Dossier ``docs/work/2026-11-27-webui-rethink`` piece 3. A module declares a provider in its plugin manifest
(``plugin_client.search(...)``) and answers ``GET <api_prefix>search?q=…&limit=…`` with ``{"items": [hit…]}``.
The WebUI asks every provider in parallel with a short timeout and shows each group as it arrives: a slow or
offline module never blocks the others.

    from hestia_common import search

    @app.get("/api/ui/search")
    def ui_search(q: str = "", limit: int = 5):
        return search.results(q, people, limit=limit, title=lambda p: p["name"], more=lambda p: [p.get("notes")],
                              hint=lambda p: p.get("relation", ""), icon="user", link=lambda p: f"person/{p['id']}")

A hit is ``{title, hint, icon, link}``: ``link`` is a page of the same module («person/12», «deadlines») or
``chat:<session_id>`` for a conversation. Titles and hints are the owner's own data (not translated); fixed words in
a hint go through ``tr``. Matching ignores case and accents, and every word of the query must appear.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Iterable

MAX_LIMIT = 20

Getter = Callable[[Any], Any]


def fold(text: Any) -> str:
    """Lower case, no accents: «Café» → «cafe»."""
    s = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return "".join(c for c in s if not unicodedata.combining(c))


def words(q: str) -> list[str]:
    return [w for w in fold(q).split() if w]


def matches(q: str, *texts: Any) -> bool:
    """Every word of ``q`` appears somewhere in ``texts`` (an empty query matches nothing)."""
    ws = words(q)
    if not ws:
        return False
    hay = " ".join(fold(t) for t in _flat(texts))
    return all(w in hay for w in ws)


# ── names said in one's own words ─────────────────────────────────────────────────────────────
def tokens(text: Any) -> list[str]:
    """The words that carry meaning: no articles or prepositions (``common.glue_words``), no accents or apostrophes."""
    from hestia_common.i18n import word_set
    found = re.findall(r"\w+", fold(text))
    glue = word_set("common.glue_words")
    return [w for w in found if w not in glue] or found


def _root(word: str) -> str:
    """Singular and plural, masculine and feminine are one word here."""
    return word[:-1] if len(word) >= 4 and word[-1] in "aeious" else word


def named(ref: Any, rows: Iterable[Any], name: Getter = lambda r: r["name"]) -> list[Any]:
    """The rows whose name is what the owner (or the assistant) calls ``ref``: the best group only, so one row = found,
    more = ask which. The same name first, then a piece of it, then its words in any form or order («the car's tax» is
    «Car tax»), then a longer way of saying it («the electricity bill of the house» is «Electricity bill»)."""
    want, rows = fold(ref).strip(), list(rows)
    if not want:
        return []
    names = [(r, fold(name(r)).strip()) for r in rows]
    for test in (lambda n: n == want, lambda n: want in n):
        hits = [r for r, n in names if n and test(n)]
        if hits:
            return hits
    said = {_root(w) for w in tokens(ref)}
    if not said:                             # only signs: nobody is called «???»
        return []
    roots = [(r, {_root(w) for w in tokens(n)}) for r, n in names if n]
    hits = [r for r, ws in roots if said <= ws]
    if hits:
        return hits
    inside = [(r, len(ws)) for r, ws in roots if ws <= said]
    best = max((size for _, size in inside), default=0)
    return [r for r, size in inside if size == best]


def closest(q: Any, rows: Iterable[Any], texts: Callable[[Any], Iterable[Any]], limit: int = 10) -> list[Any]:
    """The rows that share most words with ``q``, best first; a word of the first text (the title) counts more. For a
    search written by a model, which says it its own way: one word that does not fit does not empty the answer."""
    want = {_root(w) for w in tokens(q)}
    scored = []
    for i, row in enumerate(rows):
        parts = [{_root(w) for w in tokens(t)} for t in texts(row) if t]
        score = sum(3 if parts and w in parts[0] else 1 for w in want if any(w in p for p in parts))
        if score:
            scored.append((-score, i, row))
    return [row for _, _, row in sorted(scored, key=lambda x: x[:2])[:limit]]


def rank(q: str, title: Any) -> int:
    """0 = the title starts with the query, 1 = the title has every word, 2 = only the other texts match."""
    t, f = fold(title), fold(q).strip()
    if f and t.startswith(f):
        return 0
    return 1 if all(w in t for w in words(q)) else 2


def hit(title: Any, *, hint: Any = "", icon: str = "", link: str = "") -> dict:
    return {"title": " ".join(str(title or "").split())[:120], "hint": " ".join(str(hint or "").split())[:120],
            "icon": icon, "link": link}


def results(q: str, rows: Iterable[Any], *, title: Getter, link: Getter | str, hint: Getter | str = "",
            icon: Getter | str = "", more: Getter | None = None, limit: int = 5) -> dict:
    """Filters ``rows`` by ``q`` (title + ``more`` texts), best titles first, and maps them to hits."""
    if not words(q):
        return {"items": []}
    found = []
    for i, row in enumerate(rows or []):
        name = title(row)
        extra = more(row) if more else ()
        if matches(q, name, extra):
            found.append((rank(q, name), i, row, name))
    found.sort(key=lambda x: (x[0], x[1]))
    cap = max(1, min(int(limit or 5), MAX_LIMIT))
    return {"items": [hit(name, hint=_get(hint, row), icon=_get(icon, row), link=_get(link, row))
                      for _, _, row, name in found[:cap]]}


def _get(spec: Getter | str, row: Any) -> Any:
    return spec(row) if callable(spec) else spec


def _flat(items: Iterable[Any]) -> Iterable[Any]:
    for x in items:
        if isinstance(x, (list, tuple, set)):
            yield from _flat(x)
        elif isinstance(x, dict):
            yield from _flat(x.values())
        elif x is not None:
            yield x
