"""By hand on Windows: does Edge come in front of the owner's work? (not a pytest file; needs the module's ``.venv``)

    .venv/Scripts/python tests/edge_window_check.py [now] [minimise] [created]

Looks 50 times a second at the Edge windows that were not there before, and says for how long one was open on the screen
(not minimised) and for how long it had the keyboard. The owner's own Edge windows are left out.
"""
import asyncio
import ctypes
import os
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright  # noqa: E402
from app.fetcher import _WINDOW, _edge_bin  # noqa: E402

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
        self.before, self.on_screen, self.keyboard, self.seen, self.done = set(edge_windows()), 0.0, 0.0, set(), False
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
            mine = {h: small for h, small in edge_windows().items() if h not in self.before}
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


async def minimise(page) -> None:
    cdp = await page.context.new_cdp_session(page)
    window = await cdp.send("Browser.getWindowForTarget")
    await cdp.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": "minimized"}})


async def read(pages) -> list:
    async def one(page, url):
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        return len(await page.evaluate("document.body.innerText"))
    return await asyncio.gather(*(one(page, url) for page, url in zip(pages, PAGES)))


async def now(p, folder):
    """What the module did on 2026-12-24."""
    context = await p.chromium.launch_persistent_context(folder, executable_path=_edge_bin(), headless=False, args=_WINDOW)
    pages = [await context.new_page() for _ in PAGES]
    words = await read(pages)
    await context.close()
    return words


async def minimised(p, folder):
    """Same profile, window sent to the taskbar as soon as it exists; the first page is used, not replaced."""
    context = await p.chromium.launch_persistent_context(folder, executable_path=_edge_bin(), headless=False, args=_WINDOW)
    await minimise(context.pages[0])
    pages = [context.pages[0]] + [await context.new_page() for _ in PAGES[1:]]
    words = await read(pages)
    await context.close()
    return words


async def created(p, _folder):
    """No window at launch; each one is born minimised."""
    browser = await p.chromium.launch(executable_path=_edge_bin(), headless=False, args=["--no-first-run"])
    context = await browser.new_context()
    cdp = await browser.new_browser_cdp_session()
    owner = (await cdp.send("Target.getBrowserContexts"))["browserContextIds"][-1]
    pages = []
    for _ in PAGES:
        async with context.expect_page() as coming:
            await cdp.send("Target.createTarget", {"url": "about:blank", "browserContextId": owner, "newWindow": not pages,
                                                   "background": True, "windowState": "minimized"})
        pages.append(await coming.value)
    words = await read(pages)
    await browser.close()
    return words


async def main(names) -> None:
    ways = {"now": now, "minimise": minimised, "created": created}
    for name in names or list(ways):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, Watch() as watch:
            try:
                async with async_playwright() as p:
                    result = f"characters={await ways[name](p, folder)}"
            except Exception as error:  # noqa: BLE001 — one way that fails does not stop the others
                result = f"FAILED {type(error).__name__}: {str(error)[:300]}"
        print(f"{name}: on_screen={watch.on_screen:.2f}s keyboard={watch.keyboard:.2f}s windows={len(watch.seen)} "
              f"{' '.join(watch.moments)} {result}", flush=True)
        await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
