#!/usr/bin/env python3
"""The guided setup from zero, done in a browser like the owner does it: every step once, no second try.

    python tools/release/first_setup.py            all the steps on a Hestia just installed (Ollama on this machine)
    python tools/release/first_setup.py --after    after a power cut: everything is on again and nothing is lost

Used by the «raspberry» job of ``.github/workflows/installer.yml`` before every release (dossier
``docs/work/2026-12-25-from-zero-and-power-cut``). Any failed request, error text or button that stays grey stops it, with a
picture in ``.cloud-test/first-setup/``.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

WEB, HUB = "http://localhost:19015", "http://localhost:19001/api"
CHAT_MODEL = "qwen3:0.6b"                       # the smallest that answers: this checks the road, not the answer
OWNER = "Ada"
SHOTS = Path(".cloud-test/first-setup")
LANG = sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv else "en"
WORDS = {} if LANG == "en" else json.loads((Path(__file__).resolve().parents[2] / f"Hestia-Shared/hestia_common/locales/{LANG}/messages.json").read_text(encoding="utf-8"))
ASLEEP = {"hestia_telegram", "hestia_metis"}    # no bot yet; no training on an always-on home


def t(text: str) -> str:
    """The page's own words in the language of this installation."""
    return WORDS.get(text) or WORDS.get(f"alt::{text}") or text


def routed(service: str, path: str, body: dict | None = None, method: str | None = None, timeout: int = 60) -> dict:
    call = {"method": method or ("POST" if body is not None else "GET"), "headers": {}, "query": {}, "body": body or {},
            "timeout_seconds": timeout}
    req = urllib.request.Request(f"{HUB}/route/{service}/{path}", json.dumps(call).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout + 10) as resp:
        out = json.load(resp)
    assert int(out["status_code"]) < 400, f"{service}/{path}: {out}"
    return out["payload"]


def until(what: str, ready, seconds: int):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            last = ready()
            if last:
                return last
        except Exception as exc:                  # noqa: BLE001 - still starting
            last = exc
        time.sleep(3)
    raise AssertionError(f"{what}: not in {seconds} s ({last})")


class Owner:
    def __init__(self, page: Page):
        self.page, self.faults, self.step = page, [], ""
        # «Backup password» starts the data module again: what reads it in those seconds is told to wait, and does.
        page.on("response", lambda r: r.status >= 400 and (self.step, r.status) != ("Backup password", 503) and self.faults.append(f"{self.step}: {r.status} {r.url}"))
        page.on("pageerror", lambda e: self.faults.append(f"{self.step}: {e}"))

    def at(self, title: str) -> None:
        self.page.get_by_role("heading", name=t(title), exact=False).first.wait_for(timeout=100_000)
        self.step = title
        self.page.wait_for_timeout(1500)

    def go(self, seconds: int = 60) -> None:
        """The main button of the step, once it is not grey."""
        button = self.page.locator(".navrow button").last
        until(f"«{self.step}»: the button stays grey", button.is_enabled, seconds)
        self.page.screenshot(path=SHOTS / f"{len(list(SHOTS.glob('*.png'))):02d}.png")
        button.click()
        print(f"ok  {self.step}")

    def press(self, name: str) -> None:
        self.press_named(t(name))

    def open_job(self, index: int) -> None:
        """Opens or closes a job of the models."""
        self.page.locator(".job").nth(index).locator(".top button").click()
        self.page.wait_for_timeout(500)

    def only_chat_model(self, index: int) -> None:
        """This job keeps the smallest model alone: a bigger one would be downloaded for nothing."""
        job = self.page.locator(".job").nth(index)
        if job.locator(".who b").inner_text() == CHAT_MODEL and not job.get_by_text(t("then {0}").split("{0}")[0]).count():
            return
        self.open_job(index)
        if not job.locator(".step", has_text=CHAT_MODEL).count():
            job.get_by_role("button", name=t("Add {0}").replace("{0}", CHAT_MODEL), exact=True).click()
        until("the small model is in the list", job.locator(".step", has_text=CHAT_MODEL).count, 30)
        others = job.locator(".step").filter(has_not_text=CHAT_MODEL)
        while others.count():
            left = others.count()
            others.first.get_by_role("button", name=t("Remove {0}").split("{0}")[0]).click()
            until("the bigger model leaves the list", lambda: others.count() < left, 30)
        self.open_job(index)

    def press_named(self, name: str) -> None:
        self.page.get_by_role("button", name=name, exact=True).first.click()


def first(page: Page) -> None:
    me = Owner(page)
    page.goto(f"{WEB}/setup")
    me.at("Hi, I'm"); me.go()
    me.at("What's your name?"); page.locator("input.hx-input").first.fill(OWNER); me.go()

    me.at("With which models do I think?")
    page.locator(".job").first.locator(".who b").wait_for(timeout=60_000)   # the lists fill themselves from what answers
    if CHAT_MODEL not in page.locator(".job").first.inner_text():
        me.open_job(0)
        me.press("Download another model")
        page.locator("input.search").fill(CHAT_MODEL)
        row = page.locator("hxk-models .m", has=page.locator(".head", has_text="qwen3")).first
        row.wait_for(timeout=60_000)
        if row.locator(".head").get_attribute("aria-expanded") != "true":
            row.locator(".head").click()
        size = row.locator(".v", has_text="0.6b").first
        size.wait_for(timeout=60_000)
        size.get_by_role("button", name=t("Download")).click()
        until("the chat model is downloaded and chosen", lambda: page.locator(".job").first.locator(".step", has_text=CHAT_MODEL).count(), 60)
        me.open_job(0)                              # closed while it still downloads, like an owner in a hurry
        until("the chat model is on the computer", lambda: any(m["name"] == CHAT_MODEL for m in json.load(
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://localhost:11434/api/tags", timeout=5))["models"]), 600)
    for index in range(page.locator(".job").count() - 1):       # the last one is the memory: its own model
        me.only_chat_model(index)
    me.go()
    me.at("The models are ready")
    until("the first words of the assistant", lambda: page.get_by_text(t("Written with")).count(), 600)
    me.go()
    me.at("How does it listen to you?"); me.go()
    me.at("With which voice does it answer you?"); me.go()
    me.at("Telegram"); me.press("Later")
    me.at("Backup password"); page.locator("input.hx-input").first.fill("my café $phrase #1, it's long"); me.go()
    me.at("Your services"); me.go()
    me.at("Away from home"); me.press("Later")
    me.at("All set"); me.go()
    page.wait_for_url(lambda url: "/setup" not in url, timeout=30_000)
    page.wait_for_timeout(5000)
    page.screenshot(path=SHOTS / "home.png")
    assert not me.faults, "\n".join(me.faults)

    until("the listening and the voice are downloaded", lambda: not routed("echo", "api/voice/models/prefetch", {})["queued"], 600)
    spoken = routed("echo", "api/voice/speak", {"text": "Hello, I am ready.", "language": "en"}, timeout=180)
    heard = routed("echo", "api/voice/transcribe", {"audio_b64": spoken["audio_b64"], "mime_type": spoken["mime_type"], "language": "en"}, timeout=180)
    assert "ready" in heard["text"].lower(), f"it heard: {heard['text']}"
    print("ok  it speaks and hears itself:", heard["text"])
    copy = routed("archive", "api/backup/safety", {})
    print("ok  copy on this computer", copy)


def kept() -> dict:
    state = routed("hephaestus", "api/setup/state")
    return {"completed": state["completed"], "backup": state["backup"]["passphrase"], "brain": state["brain"]["done"]}


def after(page: Page) -> None:
    def down() -> list[str]:
        rows = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}} {{.Status}}"], capture_output=True, text=True, check=True)
        return [r for r in rows.stdout.splitlines() if r.startswith("hestia_") and " Up " not in r and r.split()[0] not in ASLEEP]
    until("every module is on again by itself", lambda: not down(), 300)
    until("the site answers", lambda: urllib.request.urlopen(WEB, timeout=5).status == 200, 120)
    state = until("the choices are still there", kept, 120)
    assert state["completed"] and state["backup"] and state["brain"], "a choice of the setup is gone"
    page.goto(WEB)
    page.wait_for_timeout(6000)
    assert "/setup" not in page.url, "the setup starts again"
    page.screenshot(path=SHOTS / "after.png")
    print("ok  all on again, nothing lost")


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport={"width": 1100, "height": 900}, locale="en-US").new_page()
        page.set_default_timeout(20_000)
        try:
            (after if "--after" in sys.argv else first)(page)
        except Exception as exc:                  # noqa: BLE001 - said, with a picture
            page.screenshot(path=SHOTS / "failed.png")
            print(f"FAILED {type(exc).__name__}: {exc}\n--- on the page ---\n{page.locator('body').inner_text()[:1500]}")
            return 1
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
