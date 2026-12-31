import asyncio
import logging
import os
import re
import threading
import time
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlsplit

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


logger = logging.getLogger(__name__)

# A challenge page has almost no words to read. The portals load their anti-bot script on every page, so the marker
# alone said «blocked» for listings that were read perfectly, and their data was thrown away.
BLOCKED_MAX_WORDS = 150


def _visible_words(html: str) -> int:
    text = re.sub(r"(?is)<(script|style|noscript|head)\b.*?</\1\s*>", " ", html or "")
    return len(re.sub(r"(?s)<[^>]+>", " ", text).split())


def _is_blocked(html: str) -> bool:
    text = (html or "").lower()
    # Only treat as blocked when known challenge fingerprints are present.
    blocked_markers = [
        "captcha-delivery",
        "geo.captcha-delivery.com",
        "ddblock",
        "datadome",
        "why_captcha",
        "/captcha/",
    ]
    return any(marker in text for marker in blocked_markers) and _visible_words(html) < BLOCKED_MAX_WORDS


def _edge_bin() -> str:
    edge_bin = os.getenv("EDGE_BIN")
    if not edge_bin:
        if os.name == "nt":
            edge_bin = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
            if not os.path.exists(edge_bin):
                edge_bin = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
        else:
            edge_bin = "microsoft-edge"  # Assumes it's in PATH for linux/mac
    return edge_bin


# One browser at a time per profile: the profile folder is locked by the running one, a second launch failed. The web
# search has a profile of its own, so a question in chat never waits for a long round of house listings.
_edge_locks = {"edge_profile": threading.Lock(), "search_profile": threading.Lock()}

# Edge is the owner's real browser, not a headless one (search engines and portals answer those with nothing or with
# nonsense). Its window stays minimised in the taskbar, where they can see it, and out of the way of what they are doing.
# Edge ignores «--start-minimized»: the window is minimised as soon as it exists (measured on Windows: less than a tenth
# of a second on the screen), and any new tab would bring it back in front until the end: one tab does all the work.
_WINDOW = ["--no-first-run"]


async def _set_window(page: Any, state: str) -> None:
    try:
        cdp = await page.context.new_cdp_session(page)
        window = await cdp.send("Browser.getWindowForTarget")
        await cdp.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": state}})
        await cdp.detach()
    except Exception as exc:  # noqa: BLE001 — the page is read anyway
        logger.warning("[🔄] event=atlas_window_not_set state=%s error=%s", state, str(exc)[:200])


# A page that asks «are you a person?» is for the owner: only then the window comes forward. Nobody answers it for them.
# Once every few hours for each site: a computer nobody is sitting at must not find ten windows, and a site that keeps
# saying no is left alone (the listing stays planned and is read at a later round).
OWNER_WAIT_SECONDS = 120
ASK_AGAIN_SECONDS = 6 * 3600
_asked: dict[str, float] = {}


async def _owner_check(page: Any) -> str:
    """Show the window and wait for the owner to pass the check → the page's html once it is open, "" when not."""
    site = urlsplit(page.url).hostname or ""
    if time.monotonic() - _asked.get(site, -ASK_AGAIN_SECONDS) < ASK_AGAIN_SECONDS:
        return ""
    _asked[site] = time.monotonic()
    logger.info("event=atlas_owner_check_shown site=%s seconds=%s", site, OWNER_WAIT_SECONDS)
    await _set_window(page, "normal")
    await page.bring_to_front()
    until = time.monotonic() + OWNER_WAIT_SECONDS
    try:
        while time.monotonic() < until:
            await page.wait_for_timeout(2000)
            try:
                html = await page.content()
            except Exception:  # noqa: BLE001 — the page is changing: look again
                if page.is_closed():
                    return ""           # the owner closed it: a no
                continue
            if _visible_words(html) >= BLOCKED_MAX_WORDS:
                logger.info("event=atlas_owner_check_passed site=%s", site)
                return html
        return ""
    finally:
        if not page.is_closed():
            await _set_window(page, "minimized")


def run_in_edge(work: Callable[[Any], Awaitable[Any]], timeout_seconds: int, profile: str = "edge_profile") -> Any:
    """Open a persistent Edge profile, give ``work`` a fresh page, close everything. Shared by plain fetches,
    site recipes (``recipes.py``) and the web search (``search.py``). Returns None when Playwright is not installed."""
    if not PLAYWRIGHT_AVAILABLE:
        return None
    edge_data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", profile))
    if profile == "edge_profile":
        edge_data_dir = os.getenv("EDGE_DATA_DIR", edge_data_dir)
    if not os.path.exists(edge_data_dir):
        os.makedirs(edge_data_dir, exist_ok=True)

    async def run() -> Any:
        async with async_playwright() as p:
            # We use launch_persistent_context to run Edge with the specific user data dir
            context = await p.chromium.launch_persistent_context(
                user_data_dir=edge_data_dir,
                executable_path=_edge_bin(),
                headless=False,
                args=_WINDOW,
            )
            try:
                # The page opened on launch is the one used; others (a session Edge brought back) are closed.
                page = context.pages[0] if context.pages else await context.new_page()
                await _set_window(page, "minimized")
                for other in context.pages:
                    if other is not page:
                        await other.close()
                page.set_default_timeout(timeout_seconds * 1000)
                return await work(page)
            finally:
                try:
                    await context.close()
                except Exception:  # noqa: BLE001 — already closed: the error of the work is the one to report
                    pass

    with _edge_locks[profile]:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(run())
        finally:
            loop.close()


def fetch_via_cdp(url: str, timeout_seconds: int, wait_ms: int, endpoint_override: Optional[str] = None) -> Optional[dict]:
    async def work(page) -> dict:
        # The page counts as open when its document is there. «networkidle» never comes on portals with adverts
        # and live chats: every fetch ended in a timeout and nothing was read.
        response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_seconds * 1000)
        try:
            await page.wait_for_load_state("networkidle", timeout=min(5000, timeout_seconds * 500))
        except Exception:  # noqa: BLE001 — a page still loading adverts is fine
            pass
        if wait_ms > 0:
            await page.wait_for_timeout(wait_ms)
        html = await page.content()
        status = response.status if response else 200           # 404/410 = the listing is gone
        if _is_blocked(html):
            opened = await _owner_check(page)
            html, status = (opened, 200) if opened else (html, status)
        return {
            "fetch_method": "edge_local",
            "url": url,
            "final_url": page.url,
            "http_status": status,
            "blocked": _is_blocked(html),
            "content_length": len(html),
            "html": html,
            "cdp_endpoint": None,
        }

    return run_in_edge(work, timeout_seconds)


def fetch_html(url: str, timeout_seconds: int, wait_ms: int, strategy: str, cdp_endpoint: Optional[str]) -> dict:
    if strategy not in {"cdp", "edge_cdp"}:
        raise ValueError(
            "Unsupported strategy: Fetch service is restricted to Edge CDP only (use 'edge_cdp').")

    result = fetch_via_cdp(
        url, timeout_seconds, wait_ms, endpoint_override=cdp_endpoint)
    if not result:
        raise RuntimeError(
            "Edge did not open: Playwright or Microsoft Edge is missing on this computer.")

    # Return HTML even when blocked markers are present so callers can inspect/debug.
    # Strict failure can be re-enabled by setting FETCH_FAIL_ON_BLOCKED=true.
    fail_on_blocked = str(os.getenv("FETCH_FAIL_ON_BLOCKED", "false")).strip().lower() in {
        "1", "true", "yes", "on"}
    if result.get("blocked") and fail_on_blocked:
        raise RuntimeError(
            "Edge CDP returned a blocked/captcha page. Solve it in the attached Edge profile and retry.")

    return result
