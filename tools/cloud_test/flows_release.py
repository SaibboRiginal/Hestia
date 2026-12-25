"""What a new version must show to the person who installs it, looked at in the browser (area `release` of flows.py).

- the two characters of the site: every ready one has its picture, and the chosen ones are really drawn on the page;
- every page opens, on the computer and on the phone, without an error and without scrolling sideways;
- the characters do not stand on «Send» of the writing boxes;
- the models step of the guided setup is the page Models: every job has its row and «Next» goes on when somebody answers;
- an external AI asks for access: the consent page opens, «Allow» sends the person back to the AI and its token works.
"""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from flows import SHOTS, WEBUI, _errors_on, api, browser, http, need, step, ui
from flows_buttons import pages

BACK = "http://127.0.0.1:47811/callback"      # nobody listens there: the answer is read from the browser's request
INK = """() => [...document.querySelectorAll('hx-characters canvas')].map(c => {
  const d = c.width && c.height ? c.getContext('2d').getImageData(0, 0, c.width, c.height).data : [];
  let ink = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) ink++;
  return ink; })"""


def flow_release(_ctx: dict) -> None:
    A = "What a new version must show"
    SHOTS.mkdir(parents=True, exist_ok=True)

    def pictures():
        items = [c for c in api("aphrodite", "GET", "api/appearance/characters")["items"] if c.get("builtin")]
        need({c["role"] for c in items} == {"assistant", "pet"}, f"a role has no ready character: {[c['id'] for c in items]}")
        for c in items:
            path = f"/api/appearance/image/{urllib.parse.quote(c['sheet'], safe='')}"
            url = f"{WEBUI}/api/webui/plugins/aphrodite/image?{urllib.parse.urlencode({'path': path})}"
            with urllib.request.urlopen(url, timeout=30) as r:
                need(r.headers.get_content_type().startswith("image/") and len(r.read()) > 1000, f"{c['id']}: no picture")
        return f"{len(items)} ready characters with their picture: " + ", ".join(c["id"] for c in items)
    step(A, "Every ready character has its picture")(pictures)

    def drawn():
        now = api("aphrodite", "GET", "api/appearance/now", query={"client": "webui"})
        pw, br = browser()
        try:
            pg = br.new_page(viewport={"width": 1366, "height": 860})
            pg.goto(f"{WEBUI}/today", wait_until="networkidle", timeout=60000)
            pg.wait_for_function(f"() => {{ const n = ({INK})(); return n.length === 2 && n.every(x => x > 200); }}", timeout=20000)
            ink = pg.evaluate(INK)
            pg.screenshot(path=str(SHOTS / "release_characters.png"))
        finally:
            br.close()
            pw.stop()
        return f"assistant and pet drawn on the page ({ink} points): " + ", ".join(
            str((now.get(r) or {}).get("id")) for r in ("assistant", "pet"))
    step(A, "The two characters are drawn on the page")(drawn)

    def look(job: tuple[str, dict, list[str]]) -> list[str]:
        """The pages of one browser: what is wrong on each."""
        label, viewport, paths = job
        bad: list[str] = []
        js: list[str] = []
        pw, br = browser()
        try:
            pg = br.new_page(viewport=viewport)
            pg.on("pageerror", lambda e: js.append(str(e)[:160]))
            for path in paths:
                js.clear()
                pg.goto(WEBUI + path, wait_until="networkidle", timeout=60000)
                pg.wait_for_timeout(700)
                wide = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                wrong = _errors_on(pg) + js + ([f"scrolls sideways by {wide}px"] if wide > 4 else [])
                if pg.locator("hx-empty").filter(has_text=ui("Page not found")).count():
                    wrong.append("page not found")
                pg.screenshot(path=str(SHOTS / f"release_{label}_{re.sub(r'[^a-z0-9-]+', '_', path.strip('/'))}.png"))
                bad += [f"{label} {path}: {w}" for w in wrong[:2]]
        finally:
            br.close()
            pw.stop()
        return bad

    def tour():
        paths, half = pages(http, WEBUI), 2
        ui("Page not found")                       # the texts are read once, before the browsers start
        jobs = [(label, {"width": w, "height": h}, paths[i::half]) for i in range(half)
                for label, w, h in (("desk", 1366, 860), ("phone", 390, 844))]
        with ThreadPoolExecutor(len(jobs)) as pool:
            bad = [b for found in pool.map(look, jobs) for b in found]
        need(not bad, f"{len(bad)} problems: {bad[:12]}")
        return f"{len(paths)} pages opened on computer and phone"
    step(A, "Every page opens on computer and phone")(tour)

    def send(job: tuple[str, dict]) -> tuple[int, list[str]]:
        label, viewport = job
        seen, bad = 0, []
        pw, br = browser()
        try:
            pg = br.new_page(viewport=viewport)
            for path in [p for p in pages(http, WEBUI) if p == "/today" or p.startswith("/p/")]:
                pg.goto(WEBUI + path, wait_until="networkidle", timeout=60000)
                form = pg.locator("form").filter(has=pg.get_by_role("button", name=ui("Send"), exact=True)).last
                if not form.count():
                    continue
                form.locator("input, textarea").first.fill("prova")
                pg.wait_for_timeout(3000)                      # time to step aside
                seen += 1
                try:
                    form.get_by_role("button", name=ui("Send"), exact=True).click(trial=True, timeout=2500)
                except Exception as exc:  # noqa: BLE001
                    over = re.search(r"(<[^>]+>)[^\n]*intercepts pointer events", str(exc))
                    bad.append(f"{label} {path}: {over[1][:120] if over else str(exc).splitlines()[0][:120]}")
                    pg.screenshot(path=str(SHOTS / f"release_send_{label}_{re.sub(r'[^a-z0-9-]+', '_', path.strip('/'))}.png"))
        finally:
            br.close()
            pw.stop()
        return seen, bad

    def sending():
        ui("Send")
        with ThreadPoolExecutor(2) as pool:
            out = list(pool.map(send, [("desk", {"width": 1366, "height": 860}), ("phone", {"width": 390, "height": 844})]))
        seen, bad = sum(n for n, _ in out), [b for _, some in out for b in some]
        need(seen and not bad, f"{len(bad)} of {seen} boxes: {bad[:8]}")
        return f"{seen} writing boxes: nobody stands on «Send»"
    step(A, "The characters leave «Send» free")(sending)

    def models():
        pw, br = browser()
        try:
            pg = br.new_page(viewport={"width": 390, "height": 844})
            pg.goto(f"{WEBUI}/setup?step=models", wait_until="networkidle", timeout=60000)
            pg.locator(".job").nth(5).wait_for(timeout=30000)
            jobs, empty = pg.locator(".job .who").all_inner_texts(), ui("No model")
            need(empty not in [j.strip() for j in jobs], f"a job without a model: {jobs}")
            wide = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            need(wide <= 4, f"scrolls sideways by {wide}px")
            mine = pg.get_by_role("button", name=ui("Configure"))          # a connected service, when there is one
            if mine.count():
                mine.first.click()
                pg.get_by_role("button", name=ui("Remove this service")).click()
                pg.locator("hx-dialog-host").get_by_role("button", name=ui("Cancel"), exact=True).click(timeout=10000)
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(500)
            pg.get_by_role("button", name=ui("alt::Next"), exact=True).click()
            # a home just installed has nothing connected: there it says what is missing instead of going on
            done = pg.get_by_role("heading", name=ui("The models are ready"))
            missing = pg.get_by_text(ui("Connect at least one service, or a program on your computer: without a model I can't answer you."))
            done.or_(missing).first.wait_for(timeout=60000)
            went = done.count() > 0
            pg.screenshot(path=str(SHOTS / "release_setup_models.png"))
        finally:
            br.close()
            pw.stop()
        return f"{len(jobs)} jobs with their models, then " + ("the first message" if went else "«connect one»: nothing is connected here")
    step(A, "The guided setup chooses the models on the same page")(models)

    def consent():
        code, reg = http("POST", f"{WEBUI}/oauth/register", {"client_name": "Banco AI", "redirect_uris": [BACK],
                                                            "token_endpoint_auth_method": "none"})
        need(code in (200, 201), f"client registration → {code} {str(reg)[:200]}")
        verifier = secrets.token_urlsafe(48)
        ask = {"response_type": "code", "client_id": reg["client_id"], "redirect_uri": BACK, "state": "banco", "scope": "read",
               "code_challenge_method": "S256",
               "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()}
        pw, br = browser()
        try:
            pg = br.new_page(viewport={"width": 1366, "height": 860})
            pg.goto(f"{WEBUI}/oauth/authorize?{urllib.parse.urlencode(ask)}", wait_until="networkidle", timeout=60000)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(SHOTS / "release_consent.png"))
            allow = pg.get_by_role("button", name=ui("Allow"), exact=True)
            need(allow.count() == 1, f"no «Allow» on {urllib.parse.urlsplit(pg.url).path}")
            with pg.expect_request(lambda r: r.url.startswith(BACK), timeout=20000) as back:
                allow.click()
            answer = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(back.value.url).query))
        finally:
            br.close()
            pw.stop()
        need(answer.get("code") and answer.get("state") == "banco", f"back to the AI without a code: {sorted(answer)}")
        code, tok = http("POST", f"{WEBUI}/oauth/token", {"grant_type": "authorization_code", "code": answer["code"],
                         "client_id": reg["client_id"], "redirect_uri": BACK, "code_verifier": verifier})
        need(code == 200 and tok.get("access_token"), f"token → {code}")
        mine = next(a for a in api("mcp", "GET", "api/mcp/accesses")["accesses"] if a["name"] == "Banco AI" and not a.get("revoked_at"))
        api("mcp", "POST", f"api/mcp/accesses/{mine['access_id']}/revoke")
        return "page opened, «Allow» pressed, back to the AI with a working code; access revoked again"
    step(A, "An external AI asks for access: the page opens and «Allow» works")(consent)
