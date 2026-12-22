"""What a new version must show to the person who installs it, looked at in the browser (area `release` of flows.py).

- the two characters of the site: every ready one has its picture, and the chosen ones are really drawn on the page;
- an external AI asks for access: the consent page opens, «Allow» sends the person back to the AI and its token works.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import urllib.parse
import urllib.request

from flows import SHOTS, WEBUI, api, browser, http, need, step, ui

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
