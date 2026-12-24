"""Web search from the owner's computer: a search engine opened in their own Edge, then the first pages read there.

No account, no key and no service in the middle: the same thing the owner would do by hand (dossier
docs/work/2026-12-23-web-search-own-browser). Each engine is a site recipe; the next one is tried when the first is
blocked, broken or answers with something that has nothing to do with the question. Never an invented or silent empty
answer: ``status`` says ``ok``, ``empty`` (the engine really found nothing) or ``unavailable`` (nobody could search).
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import logging
import re
import time
import unicodedata
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from . import recipes as site_recipes

logger = logging.getLogger("hestia_atlas.search")

ENGINES = ("duckduckgo", "bing")
PROFILE = "search_profile"
MAX_RESULTS = 8
MAX_PAGES = 5
# The assistant waits 30 s for a tool: two engines and the pages must fit in it.
_ENGINE_SECONDS = 7
_PAGE_MS = 7000
_BUDGET_SECONDS = 26
_READ_SECONDS = 21      # no page is started after this, so what was read always arrives

# The words of a page as a person reads them: its article or main part, without menus, footers and cookie banners.
READ_PAGE_JS = r"""() => {
  const pick = ['article', 'main', '[role=main]'].map(s => document.querySelector(s))
    .find(n => n && n.innerText.trim().length > 400) || document.body;
  if (!pick) return '';
  const skip = 'nav, footer, aside, header, form, script, style, noscript, dialog, [role=dialog], [aria-hidden=true],'
    + ' [id*=cookie i], [class*=cookie i], [id*=consent i], [class*=consent i]';
  const whole = pick.innerText;
  const hide = n => n.style.setProperty('display', 'none', 'important');
  pick.querySelectorAll(skip).forEach(hide);
  // A menu without a name for it: a block made almost only of links.
  pick.querySelectorAll('ul, ol, div, section').forEach(n => {
    const links = [...n.querySelectorAll('a')];
    const all = n.innerText.trim().length;
    if (links.length >= 6 && all && links.reduce((sum, a) => sum + a.innerText.trim().length, 0) / all > 0.8) hide(n);
  });
  const words = pick.innerText;
  return words.trim().length >= 200 ? words : whole;      // a page that is a list of links stays readable
}"""


def clean_text(text: Any, limit: int) -> str:
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in str(text or "").splitlines()]
    out = "\n".join(line for line in lines if line)
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + " […]"


def _belongs(host: str, site: str) -> bool:
    return host == site or host.endswith(f".{site}")


def real_url(href: str | None) -> str:
    """The address of the page itself: the engines wrap it in one of theirs. Not a public web page -> ''."""
    url = str(href or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    if _belongs(host, "duckduckgo.com") and query.get("uddg"):
        url = query["uddg"][0]
    elif _belongs(host, "bing.com") and parts.path.startswith("/ck/") and query.get("u"):
        coded = query["u"][0][2:]          # «a1» + base64 without padding
        try:
            url = base64.urlsafe_b64decode(coded + "=" * (-len(coded) % 4)).decode("utf-8")
        except ValueError:
            return ""
    if _belongs((urlsplit(url).hostname or "").lower(), "duckduckgo.com") and urlsplit(url).path == "/y.js":
        return ""       # an advert
    return url if is_public(url) else ""


def is_public(url: str) -> bool:
    """A page of the internet, never one of the owner's home network."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or "." not in host or host.endswith((".local", ".lan", ".internal", ".home")):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return True


def _words(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return {w for w in re.findall(r"\w+", plain) if len(w) >= 4 and not w.isdigit()}


def on_topic(query: str, results: list[dict]) -> bool:
    """Some engines answer a program they do not like with real-looking results about something else."""
    wanted = {w[:5] for w in _words(query)}
    if not wanted:
        return True
    found = {w[:5] for r in results for w in _words(f"{r['title']} {r.get('snippet') or ''} {r['url']}")}
    return bool(wanted & found)


def tidy(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for row in rows:
        url = real_url(row.get("url"))
        if not url or url in seen:
            continue
        seen.add(url)
        out.append({"title": row["title"], "url": url, "snippet": row.get("snippet") or ""})
    return out[:MAX_RESULTS]


async def read_page(page: Any, url: str, limit: int, timeout_ms: int = _PAGE_MS) -> dict:
    """``{title, url, text}`` of one page, or ``{url, error}``."""
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        await page.wait_for_timeout(800)
        status = response.status if response else 200
        text = clean_text(await page.evaluate(READ_PAGE_JS), limit)
        if status >= 400 or not text:
            return {"url": url, "error": f"the page did not open (HTTP {status})" if status >= 400 else "no text"}
        return {"title": await page.title(), "url": page.url, "text": text}
    except Exception as exc:  # noqa: BLE001: one page that does not open never stops the others
        logger.info("event=web_page_unreadable url=%s error=%s", url, str(exc).splitlines()[0][:160])
        return {"url": url, "error": "the page did not open"}


async def _ask_engines(page: Any, query: str, recipes: dict[str, dict]) -> tuple[str, list[dict], bool]:
    """``(engine, results, answered)``: ``answered`` False = every engine refused."""
    answered, off_topic, refused = "", "", False
    for name in ENGINES:
        try:
            out = await asyncio.wait_for(
                site_recipes.execute(page, recipes[name], {"q": query}, _ENGINE_SECONDS * 1000), _ENGINE_SECONDS)
        except asyncio.TimeoutError:
            out = {"status": "broken", "step": "all", "error": "too slow"}
        if out["status"] != "ok":
            logger.warning("[🔄] event=web_search_engine_failed engine=%s step=%s error=%s fallback=next_engine",
                           name, out.get("step"), str(out.get("error") or "").splitlines()[:1])
            refused = True
            continue
        results = tidy(out["fields"]["results"])
        if results and not on_topic(query, results):
            logger.warning("[🔄] event=web_search_off_topic engine=%s results=%d fallback=next_engine", name, len(results))
            off_topic = off_topic or name
            continue
        if results:
            return name, results, True
        if out["fields"].get("none"):
            answered = answered or name
        else:       # a page without results that does not say so: the engine changed its page
            logger.warning("event=atlas_recipe_broken recipe=%s step=extract field=results error=no_results_read", name)
            refused = True
    if off_topic and not refused:       # they all answered and nobody has anything on it: that is «nothing found»
        answered = answered or off_topic
    return answered, [], bool(answered)


async def _search(page: Any, query: str, read: int, chars: int, recipes: dict[str, dict]) -> dict:
    started = time.monotonic()
    engine, results, answered = await _ask_engines(page, query, recipes)
    if not results:
        return {"status": "empty" if answered else "unavailable", "query": query, "results": []}
    pages: list[dict] = []
    # One after the other in the same tab: on Windows every new tab, a background one too, brings the minimised window
    # back in front of the owner until the end.
    for result in results[:read]:
        left = _READ_SECONDS - (time.monotonic() - started)
        if left < 1:
            logger.info("event=web_search_out_of_time read=%d of=%d", len(pages), read)
            break
        pages.append(await read_page(page, result["url"], chars, int(min(_PAGE_MS, left * 1000))))
    return {"status": "ok", "query": query, "engine": engine, "results": results,
            "pages": [p for p in pages if p.get("text")]}


def search(query: str, runner: Callable[..., Any], *, read: int = 3, chars: int = 2000,
           recipes: dict[str, dict] | None = None) -> dict:
    """Search ``query`` and read the first ``read`` pages (0 = only the list). ``runner`` = ``fetcher.run_in_edge``."""
    query = re.sub(r"\s+", " ", str(query or "")).strip()[:300]
    if not query:
        return {"status": "error", "query": "", "results": [], "error": "what to search for is missing"}
    recipes = site_recipes.load_all() if recipes is None else recipes
    read = max(0, min(int(read), MAX_PAGES))
    try:
        out = runner(lambda page: asyncio.wait_for(_search(page, query, read, chars, recipes), _BUDGET_SECONDS),
                     _BUDGET_SECONDS, PROFILE)
    except Exception as exc:  # noqa: BLE001: Edge missing, closed by hand, or too slow
        logger.warning("event=web_search_failed error=%s", str(exc).splitlines()[:1])
        out = None
    if out is None or out["status"] == "unavailable":
        return {"status": "unavailable", "query": query, "results": [],
                "error": "the web search does not work right now: say so, do not answer from memory as if you had searched"}
    logger.info("event=web_search_done engine=%s results=%d pages=%d", out.get("engine"), len(out["results"]),
                len(out.get("pages") or []))
    return out
