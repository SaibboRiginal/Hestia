"""House hunt end to end (area ``house`` of ``cloud_test.py flows``): alert emails → houses → notification → page.

The mailbox and the portals are not reachable from a bench. The emails are put in Archive exactly as Iris stores them
and Scout is rung like Iris does; the listing pages come from a small stand-in of Atlas, registered on Hub, that serves
pages with the structure of the two portals and can change a price or remove a listing.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18099
IDEALISTA = "https://www.idealista.it/immobile/"          # external-name: the site's own address
IMMOBILIARE = "https://www.immobiliare.it/annunci/"       # external-name: the site's own address


def houses(run: str) -> dict[str, dict]:
    """Four houses; the numbers carry the run so that every run brings new ones."""
    n = int(run)
    return {
        "milano": dict(url=f"{IDEALISTA}{31000000 + n}/", title="Trilocale in Via Monte Rosa, 12", town="Milano",
                       quarter="Quartiere Lotto - Novara", price=385000, m2=92, rooms=3, lift=True),
        "sesto": dict(url=f"{IDEALISTA}{32000000 + n}/", title="Bilocale in Via Milano, 7", town="Sesto San Giovanni",
                      quarter="Distretto Rondinella", price=198000, m2=61, rooms=2, lift=False),
        "torino": dict(url=f"{IMMOBILIARE}{113000000 + n}/", title="Quadrilocale via Cibrario 44, Torino", town="Torino",
                       quarter="San Donato", price=245000, m2=118, rooms=4, lift=True),
        "monza": dict(url=f"{IMMOBILIARE}{114000000 + n}/", title="Trilocale via Lecco 9, Monza", town="Monza",
                      quarter="Centro", price=275000, m2=88, rooms=3, lift=True),
    }


def euro(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def email_idealista(items: list[dict]) -> str:
    """Photo link, then title link, then price and facts under it; tracking codes on the links."""
    cards = "".join(
        f'<tr><td><a href="{h["url"]}?xtmc=1_1&utm_source=mail"><img src="https://img.example/x.jpg"></a>'
        f'<a href="{h["url"]}?utm_campaign=alert">{h["title"]}, {h["quarter"].split(" ", 1)[1]}, {h["town"]}</a>'
        f'<p>{euro(h["price"])} €</p><p>{h["rooms"]} locali · {h["m2"]} m²</p>'
        f'<p>Luminoso appartamento con cucina abitabile, balcone e cantina, a due passi dalla metropolitana.</p></td></tr>'
        for h in items)
    return (f"<html><body><h1>Nuovi annunci per la tua ricerca</h1><p>Prezzo massimo 400.000 €</p><table>{cards}</table>"
            f'<a href="https://www.idealista.it/utente/avvisi">Gestisci gli avvisi</a></body></html>')


def email_immobiliare(items: list[dict]) -> str:
    """Price above the title; the link wrapped in the mail tracker."""
    cards = "".join(
        f'<div><strong>€ {euro(h["price"])}</strong><br>'
        f'<a href="https://clicks.example.net/ls/click?url={urllib.parse.quote(h["url"] + "?utm_medium=email", safe="")}">'
        f'{h["title"]}</a><p>{h["rooms"]} locali, {h["m2"]} m², piano 3. Appartamento ristrutturato con doppia '
        f'esposizione.</p></div>' for h in items)
    return f"<html><body><p>Ecco gli annunci di oggi</p>{cards}<p>Calcola la rata: da 600 € al mese</p></body></html>"


def page_idealista(h: dict) -> str:
    lift = "Con ascensore" if h["lift"] else "Senza ascensore"
    return f"""<html><head><title>x</title><script src="https://js.datadome.co/tags.js"></script>
<meta property="og:image" content="https://img.example/{h['m2']}.jpg"></head><body><main>
<h1><span class="main-info__title-main">{h['title']}</span></h1><span class="main-info__title-minor">{h['town']}</span>
<span class="info-data-price">{euro(h['price'])} €</span>
<div class="info-features"><span>{h['m2']} m²</span><span>{h['rooms']} locali</span><span>Piano 3 con ascensore</span></div>
<section id="details"><div class="details-property_features"><ul><li>{h['m2']} m² commerciali</li><li>{h['rooms']} locali</li>
<li>2 bagni</li><li>Balcone</li><li>{lift}</li><li>Riscaldamento centralizzato</li></ul></div></section>
<div id="mapWrapper"><ul><li class="header-map-list">{h['title'].split(' in ')[1]}</li>
<li class="header-map-list">{h['quarter']}</li><li class="header-map-list">{h['town']}</li>
<li class="header-map-list">Area Milano, Milano</li></ul></div>
<div class="price-feature"><p class="flex-feature"><span class="flex-feature-details">Prezzo dell'immobile:</span>
<strong class="flex-feature-details">{euro(h['price'])} €</strong></p></div>
<div class="adCommentsLanguage">{'Appartamento molto luminoso con ampio soggiorno, cucina abitabile, due camere e cantina. ' * 12}</div>
</main></body></html>"""


def page_immobiliare(h: dict) -> str:
    return f"""<html><head><meta property="og:title" content="{h['title']}">
<meta property="og:image" content="https://img.example/{h['m2']}.jpg"></head><body><main>
<h1 class="Title_title__a">{h['title']}</h1><div class="Price_price__b"><span>€ {euro(h['price'])}</span></div>
<button class="BlockTitle_link__c"><span class="LocationInfo_location__d">{h['town']}</span>
<span class="LocationInfo_location__d">{h['title'].split(',')[0].split(' ', 1)[1]}</span>
<span class="LocationInfo_location__d">{h['quarter']}</span></button>
<div class="MainFeatures_item__e"><span class="MainFeatures_text__f">{h['rooms']} locali</span></div>
<div class="MainFeatures_item__e"><span class="MainFeatures_text__f">{h['m2']} m²</span></div>
<dl class="FeaturesGrid_list__g"><div class="Item_item__h"><dt>Bagni</dt><dd>2</dd></div>
<div class="Item_item__h"><dt>Ascensore</dt><dd>Sì</dd></div><div class="Item_item__h"><dt>Piano</dt><dd>3</dd></div></dl>
<div class="ReadAll_readAll__i"><div>{'Proponiamo in vendita appartamento ristrutturato con doppia esposizione e balcone. ' * 12}</div></div>
</main></body></html>"""


class Portal:
    """Atlas stand-in: ``POST /api/fetch/html`` over the pages above; ``gone`` listings answer 404."""

    def __init__(self, items: dict[str, dict]):
        self.items, self.gone, self.fetched = items, set(), []
        portal = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _send(self, status: int, body: dict):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._send(200, {"status": "ok"})

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                self._send(200, portal.page(str(req.get("url") or "")))

        self.server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def page(self, url: str) -> dict:
        self.fetched.append(url)
        for h in self.items.values():
            if h["url"].rstrip("/") == url.rstrip("/"):
                gone = h["url"] in self.gone
                html = "<html><body>404</body></html>" if gone else (
                    page_idealista(h) if "idealista" in url else page_immobiliare(h))
                return {"status": "ok", "html": html, "url": url, "final_url": url, "fetch_method": "bench",
                        "http_status": 404 if gone else 200, "blocked": False, "content_length": len(html)}
        return {"status": "error", "url": url, "error": "not on the bench"}

    def close(self):
        self.server.shutdown()


def flow_house(ctx: dict) -> None:
    from flows import HUB, RUN, Fail, api, chat, http, hub, inbox, need, step
    A = "House hunting (Scout)"
    H = houses(RUN)
    portal = Portal(H)
    code, out = http("POST", f"{HUB}/api/registry/register", {
        "name": "atlas", "base_url": f"http://172.18.0.1:{PORT}", "health_endpoint": "/health", "service_type": "integration",
        "service_version": "1.0.0", "tags": ["integration"], "topology_tags": [], "capabilities": {}})
    need(code == 200, f"stand-in not registered: {code} {str(out)[:300]}")
    settings = {"scout.batch.debounce": 1, "scout.batch.cooldown": 0, "hermes.batch.window": 5}
    themis = "http://localhost:19016/api/settings/key"
    for key, value in settings.items():
        http("PUT", f"{themis}/{key}", {"value": value, "actor": "bench"})

    # At night or in «Do not disturb» the new houses wait for the morning summary: the bench is awake.
    hub("chronos", "POST", "api/presence/manual", {"state": "awake", "minutes": 60})

    def mail(tag: str, title: str, body: str, sender: str, ring: bool = True):
        ref = f"mail:real_estate:bench-{RUN}-{tag}"
        code, out = hub("archive", "POST", "api/archive", {
            "reference_id": ref, "domain": "real_estate", "source": "email",
            "payload": {"reference_id": ref, "source": "email", "title": title, "sender": sender, "body": body}})
        need(code in (200, 201), f"mail not stored: {code} {out}")
        if ring:
            code, out = hub("scout", "POST", "api/scout/mail", {"count": 1, "reference_ids": [ref]})
            need(code == 200, f"ring → {code} {out}")

    def listing(name: str, **query) -> dict | None:
        q = {"flag": "all", "limit": 200, **query}
        rows = api("scout", "GET", "api/ui/listings", query=q)["items"]
        return next((r for r in rows if r["url"].rstrip("/") == H[name]["url"].rstrip("/")), None)

    def wait(check, what: str, seconds: int = 240):
        end = time.time() + seconds
        while time.time() < end:
            got = check()
            if got:
                return got
            time.sleep(3)
        raise Fail(f"{what}: not within {seconds} s")

    def idle():
        return not hub("scout", "GET", "api/scout/cycle")[1].get("running")

    def subscribe():
        code, out = hub("archive", "POST", "api/subscriptions", {
            "subscription_id": "bench-houses", "owner": "owner", "domain": "real_estate",
            "event_type": "entity.upserted", "is_active": True, "filters": {"max_price": 400000}, "channels": [{"type": "all"}]})
        need(code in (200, 201), f"subscription → {code} {str(out)[:300]}")
        return "every house up to € 400.000"
    step(A, "Alert «tell me about the houses up to 400.000»")(subscribe)

    def first():
        mail("a", "Nuovi annunci a Milano", email_idealista([H["milano"], H["sesto"]]), "idealista <nonrispondere@idealista.it>")
        time.sleep(2.5)     # while the first is being read: it used to stay unread until the next alert
        mail("b", "Nuovi annunci", email_immobiliare([H["torino"], H["monza"]]), "Immobiliare.it <noreply@notifiche.immobiliare.it>")
        wait(lambda: all(listing(n) for n in H) and idle(), "four houses")
        return "2 emails (the second while the first was being read) → 4 houses"
    step(A, "Two alerts, one during the other")(first)

    def right():
        wrong = []
        for name, h in H.items():
            v = listing(name) or {}
            for field, want in (("price", h["price"]), ("surface_m2", h["m2"]), ("rooms", h["rooms"]), ("city", h["town"]),
                                ("elevator", h["lift"]), ("bathrooms", 2)):
                if v.get(field) != want:
                    wrong.append(f"{name}.{field}={v.get(field)!r} not {want!r}")
            if not v.get("image"):
                wrong.append(f"{name}: no photo")
        need(not wrong, "; ".join(wrong))
        return "price, m², rooms, town, lift, bathrooms and photo right on all four"
    step(A, "Data of each house")(right)

    def about(name: str, also: str = "") -> list[str]:
        """Texts of the notifications of this run that link the house (the inbox keeps the ones of older runs)."""
        code = H[name]["url"].rstrip("/").split("/")[-1]
        return [t for n in inbox(limit=100) if code in (t := str(n.get("message"))) and also in t]

    def told():
        for name in H:
            wait(lambda: about(name), f"notification of {name}", 90)
        return about("milano")[0][:200]
    step(A, "Notification of the new houses")(told)

    def search():
        def urls(**body):
            code, out = hub("scout", "POST", "api/tools/real_estate/search", {"limit": 50, **body})
            need(code == 200, f"search → {code} {str(out)[:200]}")
            links = [i["url"] for i in out["display"]["blocks"][0]["items"]] if "blocks" in out["display"] else []
            text = out["text"]
            return {n for n, h in H.items() if h["url"].rstrip("/") in text or h["url"].rstrip("/") in links}
        cases = [(dict(city="Milano"), {"milano"}), (dict(city="milano", price_max=200000), set()),
                 (dict(city="Sesto San Giovanni"), {"sesto"}), (dict(price_max=245000), {"sesto", "torino"}),
                 (dict(rooms_min=3, price_max=300000), {"torino", "monza"}), (dict(surface_min=92), {"milano", "torino"}),
                 (dict(city="Milano", nearby=True, radius_km=25), {"milano", "sesto", "monza"}),
                 (dict(filters={"city": "Torino"}, filters_gt={"rooms": 4}), {"torino"})]
        wrong = [f"{b} → {sorted(got)} not {sorted(want)}" for b, want in cases if (got := urls(**b)) != want]
        need(not wrong, "; ".join(wrong))
        return f"{len(cases)} searches right (a «Via Milano» in another town is not in Milano)"
    step(A, "Search: town, price, rooms, surface, nearby")(search)

    def marks():
        key = listing("milano")["id"]
        api("scout", "POST", f"api/ui/listings/{key}/favorite")
        need(listing("milano", flag="favorite"), "not among the favourites")
        other = listing("sesto")["id"]
        api("scout", "PATCH", f"api/ui/listings/{other}", {"flag": "discarded"})
        need(not listing("sesto", flag=""), "a discarded house is still to evaluate")
        need(listing("sesto", flag="discarded"), "not among the discarded")
        api("scout", "PATCH", f"api/ui/listings/{listing('monza')['id']}", {"status": "in_negotiation"})
        need(listing("monza", status="in_negotiation"), "corrected state not found by the filter")
        for bad in ({"flag": "x"}, {"status": "x"}, {}):
            api("scout", "PATCH", f"api/ui/listings/{key}", bad, ok=(422,))
        api("scout", "GET", "api/ui/listings/000000000000", ok=(404,))
        return "favourite, discarded, corrected state; wrong values refused"
    step(A, "Favourite, discard, correct the state")(marks)

    def drop():
        H["milano"]["price"] = 359000
        H["sesto"]["price"] = 180000
        mail("c", "Prezzo ribassato", email_idealista([H["milano"], H["sesto"]]).replace(
            "<p>359.000 €</p>", "<p><s>385.000 €</s> 359.000 €</p>"), "idealista <nonrispondere@idealista.it>")
        wait(lambda: listing("milano")["price"] == 359000 and idle(), "new price", 120)
        v = listing("milano")
        need(v["flag"] == "favorite", "the favourite mark was lost")
        need(v["price_per_m2"] == round(359000 / 92), f"€/m² still {v['price_per_m2']}")
        need(listing("sesto")["price"] == 180000, "price of the other house not updated")
        text = wait(lambda: about("milano", "359"), "price drop notification", 90)[0]
        need(not about("sesto", "180"), "a discarded house was notified")
        return text[:200]
    step(A, "Price drop: stored, told, not for the discarded one")(drop)

    def gone():
        portal.gone.add(H["milano"]["url"])
        portal.gone.add(H["torino"]["url"])
        for name in ("milano", "torino", "monza"):       # as if the last page check was yesterday
            hub("archive", "POST", "api/entities", {"entity_id": H[name]["url"].rstrip("/"), "domain": "real_estate",
                                                    "status": "active", "payload": {"_last_url_check_ts": 1}})
        H["monza"]["price"] = 259000
        code, out = hub("scout", "POST", "api/module/maintenance/reconcile", {"dry_run": False})
        need(code == 200, f"maintenance → {code} {str(out)[:200]}")
        time.sleep(31)                                   # the page keeps its list for 30 s
        need(not listing("torino"), "a listing that is gone is still followed")
        need((listing("milano") or {}).get("status") == "sold", "the favourite that is gone must stay, as sold")
        v = listing("monza")
        need(v["price"] == 259000 and v["status"] == "in_negotiation", f"monza: {v['price']} {v['status']}")
        return "removed listing leaves the list, a favourite stays as sold, new price read from the page"
    step(A, "Page check: gone, sold favourite, price from the page")(gone)

    def tools():
        s = api("scout", "GET", "api/ui/stats")
        need(s["total"] >= 2 and s["price_by_city"], f"stats: {str(s)[:200]}")
        code, out = hub("scout", "GET", "api/scout/stats")
        need(code == 200 and out["total_entities"] == s["total"], f"tool says {out.get('total_entities')}, page {s['total']}")
        for path in ("api/ui/quick/new", "api/ui/cycle", "api/module-tools/domains", "api/tools", "api/ui/manifest"):
            code, out = hub("scout", "GET", path)
            need(code == 200, f"{path} → {code} {str(out)[:200]}")
        code, out = hub("scout", "GET", "api/module/recap", query={"day": time.strftime("%Y-%m-%d")})
        need(code == 200, f"recap → {code} {str(out)[:200]}")
        code, out = hub("scout", "POST", "api/module-tools/query", {"domain": "real_estate", "query": "casa a Monza"})
        need(code == 200 and out["items"], f"module query empty: {code} {str(out)[:200]}")
        code, out = hub("scout", "POST", "api/scout/check")
        need(code == 200, f"check → {code}")
        return f"{s['total']} houses, {len(s['price_by_city'])} towns; recap, module query and check answer"
    step(A, "Statistics, recap, every other door")(tools)

    def by_hand():
        """The page as the owner uses it: filters, star, discard, house page, state, question, on the desk and on the phone."""
        from flows import SHOTS, WEBUI, browser
        pw, br = browser()
        errors: list[str] = []
        try:
            for name, size, phone in (("desk", (1440, 900), False), ("phone", (390, 844), True)):
                ctx_ = br.new_context(viewport={"width": size[0], "height": size[1]}, locale="it-IT", has_touch=phone, is_mobile=phone)
                pg = ctx_.new_page()
                pg.on("pageerror", lambda e: errors.append(f"{name}: {e}"))
                pg.on("response", lambda r: errors.append(f"{name}: {r.status} {r.url}") if r.status >= 400 and WEBUI in r.url else None)
                pg.goto(f"{WEBUI}/p/scout/houses", wait_until="load")
                cards = pg.locator("article.lc")
                cards.first.wait_for(timeout=20000)
                total = cards.count()
                filters = pg.locator("hxk-button.ftoggle")
                if filters.is_visible():
                    filters.click()
                pg.get_by_placeholder("Cerca per via").fill("zzzz")
                pg.get_by_text("Nessuna casa con questi filtri").wait_for(timeout=8000)
                pg.get_by_text("Togli i filtri").click()
                cards.first.wait_for(timeout=8000)
                need(cards.count() == total, f"{name}: {cards.count()} of {total} after the filters are gone")
                pg.get_by_role("tab", name="Tutte").click()
                pg.wait_for_timeout(800)
                first = cards.first
                star = first.locator("button.fav")
                was = star.get_attribute("aria-pressed")
                star.click()
                pg.wait_for_timeout(900)
                need(first.locator("button.fav").get_attribute("aria-pressed") != was, f"{name}: the star does not answer")
                first.locator("button.fav").click()
                pg.wait_for_timeout(900)
                pg.screenshot(path=str(SHOTS / f"house-list-{name}.png"))
                title = first.locator(".tt").inner_text()
                first.locator(".tt").click()
                pg.get_by_role("heading", name=title).first.wait_for(timeout=10000)
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(SHOTS / f"house-page-{name}.png"), full_page=True)
                pick = pg.locator("select").last
                before = pick.input_value()
                pick.select_option("in_negotiation" if before != "in_negotiation" else "available")
                pg.get_by_text("Stato aggiornato").wait_for(timeout=8000)
                pick.select_option(before)
                pg.wait_for_timeout(800)
                need(pick.input_value() == before, f"{name}: the state did not come back")
                pg.get_by_text("Chiedi a").first.click()
                pg.get_by_text("Scrivi un messaggio all'agenzia").first.wait_for(timeout=8000)
                pg.screenshot(path=str(SHOTS / f"house-ask-{name}.png"))
                pg.goto(f"{WEBUI}/p/scout/stats", wait_until="load")
                pg.locator("tr.click").first.click()
                cards.first.wait_for(timeout=10000)
                need("/houses" in pg.url, f"{name}: the town opens {pg.url}")
                pg.goto(f"{WEBUI}/p/scout/houses/none-like-this", wait_until="load")
                pg.get_by_text("Annuncio non trovato").wait_for(timeout=8000)
                ctx_.close()
        finally:
            br.close()
            pw.stop()
        errors_ = [e for e in errors if "none-like-this" not in e]
        need(not errors_, f"page errors: {errors_[:5]}")
        return "filters, star, house page, state, question, towns: desk and phone"
    step(A, "The page by hand")(by_hand)

    def talk():
        r = chat("Che case hai trovato a Monza sotto i 300 mila euro?", session=f"bench-house-{RUN}")
        need(any(t["tool"] == "scout_search" for t in r["tools"]), f"no search: {[t['tool'] for t in r['tools']]} {r['reply'][:200]}")
        need("259" in r["reply"], f"answer without the house: {r['reply'][:300]}")
        return r["reply"][:250]
    if ctx.get("real_model"):
        step(A, "Asked in chat, in plain words")(talk)
    hub("chronos", "DELETE", "api/presence/manual")
    portal.close()
