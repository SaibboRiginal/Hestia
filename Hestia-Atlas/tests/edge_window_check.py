"""By hand on Windows: does Edge come in front of the owner's work? (not a pytest file; needs the module's ``.venv``)

    .venv/Scripts/python tests/edge_window_check.py [search] [fetch] [created]

Looks 50 times a second at the windows of the Edge programs that were not running before, and says for how long one was open on the screen
(not minimised) and for how long it had the keyboard. The owner's own Edge windows are left out.
"""
import asyncio
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright  # noqa: E402
from app.fetcher import _edge_bin, fetch_html, run_in_edge  # noqa: E402
from app.search import search  # noqa: E402

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
PAGES = ["https://en.wikipedia.org/wiki/Running_shoe", "https://en.wikipedia.org/wiki/Milan", "https://example.com"]


def program(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    name, size = ctypes.create_unicode_buffer(512), wintypes.DWORD(512)
    kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return os.path.basename(name.value).lower()


def owner(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def edge_windows() -> dict:
    """Visible Edge window → is it minimised."""
    found = {}

    def look(hwnd, _):
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, kind, 64)
        if user32.IsWindowVisible(hwnd) and kind.value.startswith("Chrome_WidgetWin") and program(hwnd) == "msedge.exe":
            found[hwnd] = bool(user32.IsIconic(hwnd))
        return True

    user32.EnumWindows(CALLBACK(look), 0)
    return found


class Watch:
    def __enter__(self):
        self.before, self.on_screen, self.keyboard, self.seen, self.done = {owner(h) for h in edge_windows()}, 0.0, 0.0, set(), False
        self.start = time.perf_counter()
        self.moments = []
        self.thread = threading.Thread(target=self._run)
        self.thread.start()
        return self

    def _run(self):
        last, was = time.perf_counter(), False
        while not self.done:
            time.sleep(0.02)
            now = time.perf_counter()
            mine = {h: small for h, small in edge_windows().items() if owner(h) not in self.before}
            self.seen |= set(mine)
            is_open = any(not small for small in mine.values())
            self.on_screen += (now - last) if is_open else 0
            self.keyboard += (now - last) if user32.GetForegroundWindow() in mine else 0
            if is_open != was:
                self.moments.append(f"{'open' if is_open else 'gone'}@{now - self.start:.2f}s")
            last, was = now, is_open

    def __exit__(self, *_):
        self.done = True
        self.thread.join()


async def created(p) -> str:
    """For comparison: no window at launch, each one born minimised."""
    browser = await p.chromium.launch(executable_path=_edge_bin(), headless=False, args=["--no-first-run"])
    context = await browser.new_context()
    cdp = await browser.new_browser_cdp_session()
    owner = (await cdp.send("Target.getBrowserContexts"))["browserContextIds"][-1]
    pages = []
    for _ in PAGES:
        first = {"newWindow": True, "windowState": "minimized"} if not pages else {}
        async with context.expect_page() as coming:
            await cdp.send("Target.createTarget",
                           {"url": "about:blank", "browserContextId": owner, "background": True, **first})
        pages.append(await coming.value)
    await asyncio.gather(*(page.goto(url, wait_until="domcontentloaded") for page, url in zip(pages, PAGES)))
    await browser.close()
    return "read"


async def _created() -> str:
    async with async_playwright() as p:
        return await created(p)


def searched() -> str:
    out = search("best running shoes 2026", run_in_edge)
    return f"{out['status']} results={len(out['results'])} pages={len(out.get('pages') or [])}"


def fetched() -> str:
    return f"html={fetch_html(PAGES[0], 20, 0, 'edge_cdp', None)['content_length']}"


def main(names) -> None:
    ways = {"search": searched, "fetch": fetched, "created": lambda: asyncio.run(_created())}
    for name in names or list(ways):
        with Watch() as watch:
            try:
                result = ways[name]()
            except Exception as error:  # noqa: BLE001 — one way that fails does not stop the others
                result = f"FAILED {type(error).__name__}: {str(error)[:300]}"
            took = time.perf_counter() - watch.start
        print(f"{name}: took={took:.1f}s on_screen={watch.on_screen:.2f}s keyboard={watch.keyboard:.2f}s "
              f"windows={len(watch.seen)} {' '.join(watch.moments)} | {result}", flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main(sys.argv[1:])
