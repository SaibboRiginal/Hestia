"""The owner's mail end to end (area ``mail`` of ``cloud_test.py flows``): an invented mailbox (``fake_gmail.py``) read by the real Hecate,
sorted and joined by Iris, written by Expenses, then the page used like the owner does on computer, tablet and phone.

Needs Hecate on the stand-in: start the stack with ``GOOGLE_API_URL=http://<docker gateway>:18082/`` in the environment. The
models are the fake one for the time of the flow (``mail_samples.brain``), then put back; ``MAIL_MODEL=real`` keeps those of the stack.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time

PORT = 18082
SCOPES = ["calendar", "gmail.readonly", "gmail.send", "gmail.modify", "drive.file"]


def _inside(container: str, code: str, **more) -> str:
    return subprocess.run(["docker", "exec", "-i", container, "python", "-c", code], capture_output=True, text=True, timeout=60, **more).stdout.strip()


IDS = "(sport|moda|care)-(order|paid|shipped|delivered)|bakery"


def _link_google(scopes: list[str]) -> None:
    """The token the Google page would leave; never on top of a real one."""
    old = _inside("hestia_hecate", "print(open('/code/data/google_token.json').read())")
    if old and json.loads(old).get("refresh_token") not in ("", "bench", None):
        raise RuntimeError("Hecate is linked to a real Google account: this flow would read it, not the invented mailbox")
    token = {"token": "bench", "refresh_token": "bench", "client_id": "bench", "client_secret": "bench", "expiry": "2099-01-01T00:00:00Z",
             "scopes": [f"https://www.googleapis.com/auth/{s}" for s in scopes]}
    _inside("hestia_hecate", f"import os;open('/code/data/google_token.json','w').write({json.dumps(json.dumps(token))});"
                             "os.path.exists('/code/data/mail_watch.json') and os.remove('/code/data/mail_watch.json')")
    subprocess.run(["docker", "restart", "hestia_hecate"], capture_output=True, timeout=90)


CHAINS = "http://localhost:19016/api/settings/key/oracle.chains"


def flow_mail(ctx: dict) -> None:
    from flows import http
    saved = http("GET", CHAINS)[1]
    chains = saved.get("value") or saved.get("default") or {}
    fake = {n: {**c, "steps": [{"provider": "ollama", "model": "nomic-embed-text" if n == "embedding" else "fake:latest"}]} for n, c in chains.items()}
    real = os.environ.get("MAIL_MODEL") == "real"
    if not real:
        http("PUT", CHAINS, {"value": fake, "actor": "cloud-test"})
    try:
        _flow(ctx)
    finally:
        if not real:
            http("PUT", CHAINS, {"value": chains, "actor": "cloud-test"})


def _flow(ctx: dict) -> None:
    import sys
    from flows import SHOTS, WEBUI, Fail, _errors_on, api, browser, http, hub, need, step
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    import fake_gmail
    A = "Email and purchases (Iris, Expenses)"
    try:
        server = fake_gmail.serve()
    except OSError:
        step(A, "invented mailbox")(lambda: need(False, f"port {PORT} is taken: stop the other fake_gmail.py"))
        return
    box = server.RequestHandlerClass.box
    threading.Thread(target=server.serve_forever, daemon=True).start()
    labels = lambda mid: box.mails[mid]["labelIds"]        # noqa: E731

    def wait(check, what: str, seconds: int = 90):
        end = time.time() + seconds
        while time.time() < end:
            try:
                got = check()
            except Exception:                              # noqa: BLE001 — a service that is starting
                got = None
            if got:
                return got
            time.sleep(1.5)
        raise Fail(f"{what}: not within {seconds} s")

    letter = lambda mid: api("iris", "GET", f"api/email/letters/{mid}")          # noqa: E731
    thing = lambda mid: api("iris", "GET", f"api/email/letters/{mid}/thing")     # noqa: E731
    spent = lambda: [t for t in api("plutus", "GET", "api/finance/transactions")["items"] if any(m["id"] in box.mails for m in t.get("mails") or [])]  # noqa: E731

    def linked():
        code, _ = http("GET", f"http://localhost:{PORT}/_test/mailbox")
        need(code == 200, "the invented mailbox does not answer")
        subprocess.run(["docker", "exec", "hestia_db", "psql", "-U", "hestia_admin", "-d", "hestia_memory", "-qc",
                        f"delete from iris_records; delete from finance_records where kind in ('tx','mail') and data::text ~ '{IDS}'; "
                        "delete from archive_records where reference_id ~ '^mail:[a-z_]+:(sport|moda|care|bakery|bill)'"], capture_output=True, timeout=30)
        subprocess.run(["docker", "restart", "hestia_iris", "hestia_plutus"], capture_output=True, timeout=120)
        _link_google(SCOPES)
        wait(lambda: hub("hecate", "POST", "api/gateway/mail/watch/run", body={})[1].get("status") == "initialized", "Hecate on the invented mailbox")
        n = wait(lambda: (d := api("iris", "GET", "api/email/box", query={"box": "all", "limit": 120}))["items"] and len(d["items"]), "the mails of the last month", 120)
        wait(lambda: not api("iris", "GET", "api/email/today")["unsorted"], "mails sorted")
        return f"{n} mails of the last month read by herself, nothing pressed"
    if step(A, "Google just linked: the last month")(linked) is None:
        server.shutdown()
        return

    def one_purchase():
        t = wait(lambda: (x := thing("sport-order")) and x["state"] == "delivered" and x, "the four mails of one purchase together")
        need([m["id"] for m in t["mails"]] == ["sport-order", "sport-paid", "sport-shipped", "sport-delivered"], f"mails joined: {[m['id'] for m in t['mails']]}")
        need([p["stage"] for p in t["path"]] == ["ordered", "paid", "shipped", "delivered"] and t["space"] == "gym", f"path {t['path']} space {t['space']}")
        m = wait(lambda: (x := thing("moda-order")) and len(x["mails"]) == 2 and x, "the parcel without a number joined to its order")
        need([x["id"] for x in m["mails"]] == ["moda-order", "moda-shipped"], f"joined by meaning: {[x['id'] for x in m['mails']]}")
        return "order, payment, shipping and delivery are one thing; a parcel without any number joined to its order by meaning"
    step(A, "Mails about the same purchase")(one_purchase)

    def one_expense():
        rows = wait(lambda: [t for t in spent() if t["merchant"] == "Sport Esempio"], "the expense")
        time.sleep(3)
        rows = [t for t in spent() if t["merchant"] == "Sport Esempio"]
        need(len(rows) == 1, f"{len(rows)} expenses for one purchase")
        t, day = rows[0], thing("sport-order")["ordered_on"]
        need(t["date"] == day and t["amount"] == -80.88, f"{t['date']} {t['amount']}, not {day} -80.88")
        t = wait(lambda: next((x for x in spent() if x["id"] == t["id"] and x["status"] == "confirmed"), None), "understood without asking", 30)
        mail = api("plutus", "GET", f"api/finance/transactions/{t['id']}/mail")
        need(mail["page"] and "80,88" in mail["page"], "the mail of the expense does not come with it")
        return f"once, on the day of the purchase, «{t['category_label']}» understood by herself, with its mail"
    step(A, "Payment and shipping notice are one expense")(one_expense)

    def marked():
        wait(lambda: "UNREAD" not in labels("sport-paid") and "UNREAD" not in labels("long"), "read mails told to Gmail")
        need("UNREAD" in labels("anna"), "a person's mail was marked read before the owner saw it")
        need(not letter("sport-paid")["unread"], "read in Gmail, still unread here")
        return "what she read is read in Gmail too; a person's mail waits for the owner"
    step(A, "Read mails are read in Gmail")(marked)

    def new_mail():
        box.broken["bakery"] = 2
        box.deliver("bakery")
        hub("hecate", "POST", "api/gateway/mail/watch/run", body={})
        need("UNREAD" in labels("bakery"), "marked read although it could not be read")
        wait(lambda: hub("hecate", "POST", "api/gateway/mail/watch/run", body={}) and [t for t in spent() if t["merchant"] == "Forno Esempio"], "the expense of the new mail", 60)
        wait(lambda: "UNREAD" not in labels("bakery"), "read after it was understood", 60)
        return "unreadable twice: it stayed unread; then read, written and marked"
    step(A, "A mail that cannot be read the first time")(new_mail)

    def by_hand():
        change = lambda what, *ids: api("iris", "POST", "api/email/letters/change", {"ids": list(ids), "what": what})      # noqa: E731
        change("read", "filler-1", "filler-2")
        need("UNREAD" not in labels("filler-1") | labels("filler-2"), "read not told")
        change("unread", "filler-1")
        need("UNREAD" in labels("filler-1"), "unread not told")
        change("archive", "filler-1", "filler-2")
        need("INBOX" not in labels("filler-1") | labels("filler-2"), "archive not told")
        change("inbox", "filler-1")
        need("INBOX" in labels("filler-1"), "back in the inbox not told")
        change("trash", "filler-2")
        need("TRASH" in labels("filler-2"), "bin not told")
        need("filler-2" in [m["id"] for m in api("iris", "GET", "api/email/box", query={"box": "trash"})["items"]], "not in the page of the bin")
        change("untrash", "filler-2")
        need("TRASH" not in labels("filler-2") and "INBOX" in labels("filler-2"), "out of the bin not told")
        need(not any("DELETE" in c for c in box.calls) and not box.sent, "something was deleted for ever or sent")
        return "read, unread, archive, inbox, bin and back, several at once; nothing deleted for ever, nothing sent"
    step(A, "Read, archive, bin from here")(by_hand)

    def pages(name: str, size: tuple[int, int], touch: bool, scale: float = 2):
        def run():
            pw, br = browser()
            SHOTS.mkdir(parents=True, exist_ok=True)
            out, js = [], []
            try:
                pg = br.new_page(viewport={"width": size[0], "height": size[1]}, has_touch=touch, is_mobile=touch, locale="it-IT", device_scale_factor=scale)
                pg.on("pageerror", lambda e: js.append(str(e)[:160]))
                pg.on("request", lambda r: out.append(r.url) if "example" in r.url and "localhost" not in r.url else None)
                shot = lambda what: pg.screenshot(path=str(SHOTS / f"mail-{name}-{what}.png"))      # noqa: E731

                def go(path: str, ready: str):
                    pg.goto(WEBUI + path, wait_until="networkidle", timeout=60000)
                    pg.locator(ready).first.wait_for(timeout=20000)
                    pg.wait_for_timeout(1500)
                    need(not _errors_on(pg), f"{path}: {_errors_on(pg)[:2]}")
                go("/p/iris/email", "iris-email .m")
                shot("today")
                go("/p/iris/all", "iris-box .m")
                shot("all")
                moved = pg.evaluate("""() => { const f = (r, s) => { for (const e of r.querySelectorAll('*')) { if (e.matches(s)) return e; const d = e.shadowRoot && f(e.shadowRoot, s); if (d) return d; } };
                  const l = f(document, 'iris-box').shadowRoot.querySelector('.scr'); l.scrollTop = 400; return [l.scrollTop, document.scrollingElement.scrollTop]; }""")
                need(moved[0] > 100 and moved[1] == 0, f"the list does not scroll on its own: {moved}")
                for mid in ("hostile", "moda-order", "photo", "long"):
                    go(f"/p/iris/all?id={mid}", "iris-mail h2")
                    shot(mid)
                need(not pg.evaluate("window.hacked || window.top.hacked") and "hacked" not in pg.title(), "a mail ran its code in the page")
                need(not out, f"a mail reached outside: {out[:3]}")
                here = pg.evaluate("""() => { const f = (r, s) => { for (const e of r.querySelectorAll('*')) { if (e.matches(s)) return e; const d = e.shadowRoot && f(e.shadowRoot, s); if (d) return d; } };
                  const l = f(document, 'iris-mail').shadowRoot.querySelector('.scr'); l.scrollTop = 300; return [l.scrollTop, l.clientHeight]; }""")
                need(here[0] > 100, f"the mail does not scroll on its own: {here}")
                go("/p/iris/email?id=anna", "iris-mail textarea")
                shot("answer")
                if size[0] > 860:
                    pg.get_by_title("beside", exact=False).or_(pg.locator("iris-mail hxk-button[icon=pushpin]")).first.click()
                    pg.wait_for_timeout(900)
                    shot("pinned")
                    pg.locator("iris-mail hxk-button[icon=pushpin]").first.click()
                pg.locator("iris-mail hxk-button[icon=x]").first.click()
                pg.wait_for_timeout(600)
                need(pg.locator("iris-mail").count() == 0, "the X does not close the mail")
                if size[0] > 860:
                    pg.locator("iris-email .m input[type=checkbox]").nth(0).click()
                    pg.locator("iris-email .m input[type=checkbox]").nth(1).click()
                    pg.wait_for_timeout(300)
                    shot("chosen")
                go("/p/iris/purchases", "iris-purchases")
                shot("purchases")
                tx = next(t for t in spent() if t["merchant"] == "Sport Esempio")
                go(f"/p/plutus/transactions/{tx['id']}", "hxk-mail")
                shot("expense")
            finally:
                br.close()
                pw.stop()
            need(not js, f"JS errors: {js[:3]}")
            return f"list and mail scroll on their own, X closes, nothing of a mail runs or reaches outside (screenshots mail-{name}-*.png)"
        return run
    step(A, "The page on a computer")(pages("desk", (1440, 900), False))
    step(A, "The page on a tablet")(pages("tablet", (820, 1180), True))
    step(A, "The page on a phone")(pages("phone", (390, 844), True))

    def not_allowed():
        _link_google([s for s in SCOPES if s != "gmail.modify"])
        wait(lambda: hub("hecate", "GET", "api/gateway/email/ids", query={"q": "in:inbox"})[0] == 200, "Hecate back")
        code, out = http("POST", f"{WEBUI}/api/webui/plugins/iris/call/api/email/letters/change", {"ids": ["filler-5"], "what": "archive"})
        need(code == 409, f"archive without the permission → {code} {str(out)[:160]}")
        need("INBOX" in labels("filler-5"), "archived without the permission")
        api("iris", "POST", "api/email/letters/change", {"ids": ["filler-5"], "what": "read"})
        _link_google(SCOPES)
        wait(lambda: hub("hecate", "POST", "api/gateway/mail/watch/run", body={})[0] == 200 and "UNREAD" not in labels("filler-5"), "the read mark told once Google was linked again", 90)
        return "it says to link Google again; what was read meanwhile is told to Gmail afterwards"
    step(A, "Google linked before this version")(not_allowed)
    server.shutdown()
