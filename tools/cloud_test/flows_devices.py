"""Who enters the site, tried on a running WebUI with nothing recognised yet (it closes the house: never on real data).

    python tools/cloud_test/flows_devices.py http://localhost:19015

Dossier docs/work/2026-12-24-app-on-phone-and-tablet §3.4. A device from outside is imitated with a tunnel header.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import sys
import time
import urllib.error
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:19015").rstrip("/")
API = "/api/webui/devices"
OUTSIDE = {"Cf-Connecting-Ip": "203.0.113.9"}
failed = 0
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def http(method, path, body=None, headers=None, raw=None):
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with _open(req, timeout=20) as r:
            text = r.read().decode()
            return r.status, json.loads(text) if text[:1] in ("{", "[") else text, dict(r.headers)
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        return e.code, json.loads(text) if text[:1] == "{" else text, dict(e.headers)


def check(name, ok, got=""):
    global failed
    failed += not ok
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  → {got}"))


class App:
    """The phone app: a key of its own, every request signed."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        self.id = ""

    def head(self, method, path, body=b"", shift=0):
        ms, once = str(int(time.time() * 1000) + shift), secrets.token_hex(16)
        text = "\n".join(["hestia-1", self.id, method, path, hashlib.sha256(body).hexdigest(), ms, once])
        r, s = decode_dss_signature(self.key.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
        sign = base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()
        return {"X-Device": self.id, "X-Device-Time": ms, "X-Device-Once": once, "X-Device-Sign": sign}

    def call(self, method, path, body=None, extra=None):
        raw = json.dumps(body).encode() if body is not None else b""
        return http(method, path, raw=raw or None, headers={**self.head(method, path, raw), **(extra or {})})


def totp(secret, shift=0):
    h = hmac.new(base64.b32decode(secret), struct.pack(">Q", int(time.time()) // 30 + shift), "sha1").digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def main():
    check("at home everybody enters before the first device", http("GET", API)[0] == 200)
    check("from outside nobody", http("GET", API, headers=OUTSIDE)[0] == 401)

    code, first, _ = http("POST", API + "/first", {"name": "PC", "kind": "computer"})
    pc = {"X-Access-Token": first["token"]}
    check("the first device is recognised", code == 200 and http("GET", API, headers=pc)[1]["me"] == first["device_id"], first)
    check("now being at home is not enough", http("GET", API)[0] == 401)
    check("and the browser is told so", http("GET", "/api/webui/auth/access")[1]["deviceNeeded"] is True)
    check("no second «first»", http("POST", API + "/first", {"name": "x"}, pc)[0] == 409)
    check("a wrong secret stays out", http("GET", API, headers={"X-Access-Token": first["token"][:-1] + ("0" if first["token"][-1] != "0" else "1")})[0] == 401)

    app = App()
    code, asked, _ = http("POST", API + "/ask", {"name": "Phone", "kind": "phone", "client": "app", "key": app.public})
    waiting = http("GET", API, headers=pc)[1]["waiting"]
    check("the phone waits, same number on both", len(waiting) == 1 and waiting[0]["number"] == asked["number"] and not waiting[0]["needs_code"], waiting)
    rid, claim = asked["request_id"], {"claim": asked["claim"]}
    check("nobody else reads its answer", http("POST", f"{API}/ask/{rid}", {"claim": "x"})[0] == 404)
    check("nobody unknown approves it", http("POST", f"{API}/waiting/{rid}/approve", {})[0] == 401)
    check("approved from the PC", http("POST", f"{API}/waiting/{rid}/approve", {}, pc)[0] == 200)
    app.id = http("POST", f"{API}/ask/{rid}", claim)[1]["device_id"]
    check("the phone enters, signed", app.call("GET", API + "?a=%C3%A8%20b")[0] == 200)
    check("with a body too", app.call("PUT", f"{API}/{app.id}", {"name": "Téléphone"})[0] == 200)
    check("from outside too", app.call("GET", API, extra=OUTSIDE)[0] == 200)

    head = app.head("GET", API)
    check("a copied request works once", [http("GET", API, headers=head)[0], http("GET", API, headers=head)[0]] == [200, 401])
    check("not for another address", http("GET", API + "?x=1", headers=app.head("GET", API))[0] == 401)
    check("not with another body", http("PUT", f"{API}/{app.id}", {"name": "z"}, app.head("PUT", f"{API}/{app.id}", b"{}"))[0] == 401)
    check("not an old one", http("GET", API, headers=app.head("GET", API, shift=-600_000))[0] == 401)
    ticket = app.call("POST", API + "/ticket")[1]["ticket"]
    check("a ticket opens once", [http("GET", API, headers={"X-Access-Token": ticket})[0] for _ in range(2)] == [200, 401])

    page = {"Origin": "https://saibboriginal.github.io"}
    _, _, h = http("OPTIONS", API, headers={**page, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-device"})
    check("the app's page may call", h.get("Access-Control-Allow-Origin") == page["Origin"], h)
    _, _, h = http("OPTIONS", API, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    check("other pages may not", "Access-Control-Allow-Origin" not in h, h)

    _, asked, _ = http("POST", API + "/ask", {"name": "Laptop", "client": "site"}, OUTSIDE)
    away = f"{API}/waiting/{asked['request_id']}/approve"
    check("away it is not said whether an authenticator is linked", asked["codes"] is True)
    row = http("GET", API, headers=pc)[1]["waiting"][0]
    check("no code asked when no authenticator is linked", row["needs_code"] is False, row)
    check("the new device cannot approve itself", http("POST", away, {}, OUTSIDE)[0] == 401)
    _, other, _ = http("POST", API + "/ask", {"name": "Tablet", "kind": "tablet", "client": "site"}, OUTSIDE)
    check("a recognised device approves it alone, by the number", http("POST", f"{API}/waiting/{other['request_id']}/approve", {}, pc)[0] == 200)
    check("not in the list until it takes its secret", len(http("GET", API, headers=pc)[1]["devices"]) == 2)
    code, tablet, _ = http("POST", f"{API}/ask/{other['request_id']}", {"claim": other["claim"]}, OUTSIDE)
    check("the tablet enters", http("GET", API, headers={"X-Access-Token": tablet["token"]})[0] == 200, tablet)
    http("POST", f"{API}/{tablet['device_id']}/block", {}, pc)
    check("blocked", http("GET", API, headers={"X-Access-Token": tablet["token"]})[0] == 401)
    check("let in again without a code: none is linked", http("POST", f"{API}/{tablet['device_id']}/unblock", {}, pc)[0] == 200
          and http("GET", API, headers={"X-Access-Token": tablet["token"]})[0] == 200)
    secret = http("POST", API + "/authenticator", {}, pc)[1]["secret"]
    check("a wrong code does not link it", http("POST", API + "/authenticator/confirm", {"code": "000000"}, pc)[0] == 403)
    codes = http("POST", API + "/authenticator/confirm", {"code": totp(secret, -1)}, pc)[1].get("recovery", [])
    check("linked, with the recovery codes", len(codes) == 8, codes)
    mine = f"{API}/ask/{asked['request_id']}"
    check("not approved, the six digits alone do not let in from outside", http("POST", mine, {"claim": asked["claim"], "code": totp(secret)}, OUTSIDE)[0] == 403)
    check("said yes", http("POST", away, {}, pc)[0] == 200)
    out = http("POST", mine, {"claim": asked["claim"]}, OUTSIDE)[1]
    check("then the new device is asked for the code", out["status"] == "code" and not out["token"], out)
    check("the same code never twice", http("POST", mine, {"claim": asked["claim"], "code": totp(secret, -1)}, OUTSIDE)[0] == 403)
    token = http("POST", mine, {"claim": asked["claim"], "code": totp(secret)}, OUTSIDE)[1]["token"]
    check("the laptop enters from outside", http("GET", API, headers={**OUTSIDE, "X-Access-Token": token})[0] == 200)
    check("its secret is handed over once", http("POST", f"{API}/ask/{asked['request_id']}", {"claim": asked["claim"]}, OUTSIDE)[0] == 404)

    # The same device stays the same one
    here = {"Origin": BASE}
    code, _, h = http("GET", API, headers={"X-Access-Token": tablet["token"]})
    cookie = {"Cookie": h.get("Set-Cookie", "").split(";")[0]}
    check("the browser keeps it in a cookie no page can read", "httponly" in h.get("Set-Cookie", "").lower() and "samesite=strict" in h.get("Set-Cookie", "").lower(), h)
    check("a cookie alone opens nothing", http("GET", API, headers=cookie)[0] == 401)
    check("the page that lost the secret takes it back", http("POST", API + "/back", {}, {**cookie, **here})[1].get("token") == tablet["token"])
    check("only a page of this site", http("POST", API + "/back", {}, {**cookie, "Origin": "http://hestia.local:8123"})[0] == 403 and http("POST", API + "/back", {}, cookie)[0] == 403)
    check("without the cookie nothing comes back", http("POST", API + "/back", {}, here)[1]["token"] == "")
    said = http("GET", API)
    check("the site's own refusal is marked", said[0] == 401 and said[1].get("access") == "refused", said)

    before = len(http("GET", API, headers=pc)[1]["devices"])
    _, asked, _ = http("POST", API + "/ask", {"name": "Another name", "kind": "tablet", "client": "site", "was": tablet["device_id"]})
    row = http("GET", API, headers=pc)[1]["waiting"][0]
    check("asking again it is recognised as the one it was", row["was"] == tablet["device_id"] and row["can_be"][0]["id"] == tablet["device_id"], row)
    http("POST", f"{API}/waiting/{asked['request_id']}/approve", {"same": tablet["device_id"]}, pc)
    code, again, _ = http("POST", f"{API}/ask/{asked['request_id']}", {"claim": asked["claim"]})
    check("and stays one line, both ways in open", again["device_id"] == tablet["device_id"] and len(http("GET", API, headers=pc)[1]["devices"]) == before
          and all(http("GET", API, headers={"X-Access-Token": t["token"]})[0] == 200 for t in (tablet, again)), again)

    _, asked, _ = http("POST", API + "/ask", {"name": "Second tablet", "kind": "tablet", "client": "site"})
    http("POST", f"{API}/waiting/{asked['request_id']}/approve", {}, pc)
    second = http("POST", f"{API}/ask/{asked['request_id']}", {"claim": asked["claim"]})[1]
    check("two lines become one", http("POST", f"{API}/{second['device_id']}/join", {"with": tablet["device_id"]}, pc)[0] == 200
          and http("GET", API, headers={"X-Access-Token": second["token"]})[1]["me"] == tablet["device_id"])
    http("POST", f"{API}/{tablet['device_id']}/block", {}, pc)
    check("blocked with all its ways in", all(http("GET", API, headers={"X-Access-Token": t["token"]})[0] == 401 for t in (tablet, again, second)))
    check("with an authenticator linked, the code is asked again", http("POST", f"{API}/{tablet['device_id']}/unblock", {}, pc)[0] == 403)

    word = secrets.token_hex(16)
    code, out, _ = http("GET", f"/api/webui/app/about?ask={word}")
    said, r = json.loads(out["signed"]), base64.b64decode(out["sign"])
    der = encode_dss_signature(int.from_bytes(r[:32], "big"), int.from_bytes(r[32:], "big"))
    serialization.load_der_public_key(base64.b64decode(out["key"])).verify(der, out["signed"].encode(), ec.ECDSA(hashes.SHA256()))
    check("Hestia proves who she is, at the address asked", code == 200 and said["ask"] == word and said["host"] == BASE.split("//")[1], said)
    check("the way from outside only for who is in", http("GET", "/api/webui/app/way")[0] == 401 and app.call("GET", "/api/webui/app/way")[0] == 200)

    code, out, _ = http("POST", f"{API}/{app.id}/block", {"telegram": True, "tunnel": False}, pc)
    check("lost phone: blocked at once", code == 200 and app.call("GET", API)[0] == 401, out)
    check("without the code it stays blocked", http("POST", f"{API}/{app.id}/unblock", {"code": "111111"}, pc)[0] == 403)
    check("a recovery code lets it in again", http("POST", f"{API}/{app.id}/unblock", {"code": codes[0]}, pc)[0] == 200 and app.call("GET", API)[0] == 200)
    check("a recovery code works once", http("POST", f"{API}/{app.id}/unblock", {"code": codes[0]}, pc)[0] == 403)

    _, asked, _ = http("POST", API + "/ask", {"name": "New PC", "client": "site"})
    code, out, _ = http("POST", f"{API}/ask/{asked['request_id']}", {"claim": asked["claim"], "code": codes[1]})
    check("no device left: in with a recovery code", code == 200 and out["token"] and http("GET", API, headers={"X-Access-Token": out["token"]})[0] == 200, out)
    http("POST", f"{API}/x/block", {"others": True}, pc)
    check("all blocked but this one", app.call("GET", API)[0] == 401 and http("GET", API, headers=pc)[0] == 200)
    _, asked, _ = http("POST", API + "/ask", {"name": "Stranger", "client": "site"}, OUTSIDE)
    check("nobody lets himself in with a code made up", http("POST", f"{API}/ask/{asked['request_id']}", {"claim": asked["claim"], "code": "123456"}, OUTSIDE)[0] == 403)
    check("the buttons of the notices only from inside", http("POST", f"/api/devices/answer/{asked['request_id']}", {"number": asked["number"]}, OUTSIDE)[0] == 403
          and http("POST", f"/api/devices/answer/{asked['request_id']}", {"number": asked["number"]}, pc)[0] == 403)
    got = [http("POST", API + "/ask", {"name": str(i), "client": "site"})[0] for i in range(6)]
    check("few may wait together", got[-1] == 429, got)
    print("\nall right" if not failed else f"\n{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
