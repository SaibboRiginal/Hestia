"""Everything a listing says reaches the owner (docs/work/2026-12-31-all-listing-data): the two sites' pages, the photo
and the real link of the alert emails, the discarded houses that leave. All values are made up."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

pytestmark = pytest.mark.unit

IDE, IMM = "https://www.idealista.it/immobile/7", "https://www.immobiliare.it/annunci/9"


def _house(site, html, url, known=None):
    from domain.house_entity import HouseEntity
    out = site.enrich(BeautifulSoup(html, "html.parser"), {"url": url, **(known or {})})
    return HouseEntity.from_extracted(entity_id=url, domain="d", payload=out).payload


# ── Immobiliare.it: the page's own data ──────────────────────────────────────
def _pic(n):
    return {"urls": {"small": f"https://x.test/{n}/s.jpg", "large": f"https://x.test/{n}/l.jpg"}}


REAL_ESTATE = {
    "id": 9, "title": "Trilocale via Prova 1", "price": {"value": 250000, "pricePerSquareMeter": "2.500 €/m²"},
    "advertiser": {"agency": {"displayName": "Agenzia Prova", "phones": [{"value": "000"}]}, "supervisor": {"displayName": "P. Rova"}},
    "reference": {"code": "R1"},
    "properties": [{
        "surface": "100 m²", "rooms": "3", "bedRoomsNumber": "2", "bathrooms": "1", "floor": {"value": "2"}, "floors": "5",
        "elevator": True, "garage": "1 in garage", "typologyValue": "Appartamento", "kitchenStatus": "Cucina abitabile",
        "mainFeatures": [{"type": "balcony"}], "primaryFeatures": [{"name": "cantina", "isVisible": True}], "features": ["Porta blindata"],
        "energy": {"class": {"name": "C"}, "epi": "95,5 kWh/m² anno", "heatingType": "Autonomo", "airConditioning": "Autonomo"},
        "costs": {"condominiumExpenses": "€ 80/mese"}, "buildingYear": 1990, "condition": "Ottimo", "description": "Bella casa.",
        "location": {"address": "Via Prova", "streetNumber": "1", "city": "Milano", "latitude": 45.1, "longitude": 9.1},
        "multimedia": {"photos": [_pic(1), _pic(2)], "floorplans": [_pic(3)], "virtualTours": [{"url": "https://x.test/tour"}]}}]}


def _imm_page(house):
    data = {"props": {"pageProps": {"detailData": {"realEstate": house}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'


def test_immobiliare_page_data_is_read_whole():
    from worker.sites.immobiliare import ImmobiliareSiteHandler
    p = _house(ImmobiliareSiteHandler(), _imm_page(REAL_ESTATE), IMM)
    assert (p.price, p.energy.energy_class, p.energy.consumption_kwh_m2, p.energy.year_built) == (250000, "C", 95.5, 1990)
    assert (p.specs.surface_m2, p.specs.rooms, p.specs.bedrooms, p.specs.bathrooms, p.specs.total_floors) == (100, 3, 2, 1, 5)
    assert p.specs.elevator and p.specs.balcony_or_terrace and p.specs.garage_or_parking
    assert p.media.images == ["https://x.test/1/l.jpg", "https://x.test/2/l.jpg"]
    assert p.media.plans == ["https://x.test/3/l.jpg"] and p.media.videos == ["https://x.test/tour"]
    assert p.pricing.condo_fees_monthly_eur == 80 and p.contact.agency_name == "Agenzia Prova"
    assert (p.location.lat, p.location.lon) == (45.1, 9.1) and p.additional_features == ["Cantina", "Porta blindata"]


@pytest.mark.parametrize("html", ["", '<script id="__NEXT_DATA__">{"props": 1}</script>', '<script id="__NEXT_DATA__">no</script>'])
def test_immobiliare_page_without_its_data_keeps_what_was_known(html):
    from worker.sites.immobiliare import ImmobiliareSiteHandler
    assert _house(ImmobiliareSiteHandler(), html, IMM, {"price": 1000, "title": "Casa"}).price == 1000


# ── Idealista: the energy icon and the photos of the script ──────────────────
def test_idealista_gallery_has_photos_and_plans():
    from worker.sites.idealista import IdealistaSiteHandler
    html = ('<script>var c = {fullScreenGalleryPics : [{isPlan: false,imageDataService: "https://x.test/a.jpg"},'
            '{isPlan: true,imageDataService: "https://x.test/b.jpg"},{isPlan: false,imageDataService: "https://x.test/c.jpg"}]}</script>')
    p = _house(IdealistaSiteHandler(), html, IDE)
    assert p.media.images == ["https://x.test/a.jpg", "https://x.test/c.jpg"] and p.media.plans == ["https://x.test/b.jpg"]


# ── the alert emails ─────────────────────────────────────────────────────────
CLICK = "https://clicks.immobiliare.it/f/a/"
MAIL = (f'<a href="{CLICK}house"><img src="https://pwm.im-cdn.it/image/5/xxs-c.jpg"></a> Trilocale € 250.000'
        f'<a href="{CLICK}off">Disattiva</a><a href="{CLICK}logo"><img src="https://s1.immobiliare.it/logo.png"></a>')


class _Answer:
    def __init__(self, status=302, location=IMM + "/?utm=1"):
        self.status_code, self.headers = status, {"location": location}

    def close(self):
        """Nothing to close."""


def test_only_the_link_around_a_photo_is_asked(monkeypatch):
    from worker import mail_links
    asked = []
    monkeypatch.setattr(mail_links.requests, "get", lambda url, **kw: asked.append((url, kw["allow_redirects"])) or _Answer())
    html, photos = mail_links.open_links(MAIL)
    assert asked == [(CLICK + "house", False)]              # «Disattiva» would switch the alert off
    assert list(photos.values()) == ["https://pwm.im-cdn.it/image/5/xxl.jpg"] and IMM in html


def test_an_email_waits_when_the_portal_does_not_answer(monkeypatch):
    from worker import mail_links
    from worker.pre_parser import pre_parse_records
    monkeypatch.setattr(mail_links.requests, "get", lambda *_a, **_k: _Answer(503))
    out = pre_parse_records([{"id": 4, "payload": {"body": MAIL}}])
    assert out.unreadable_record_ids == {4} and not out.url_to_record_ids


def test_a_photo_of_an_idealista_email_goes_with_its_house():
    from worker.mail_links import open_links
    src = "https://img4.idealista.it/blur/x/id.pro.it.image.master/a.jpg"
    assert open_links(f'<a href="{IDE}/?x=1"><img src="{src}"></a>')[1] == {IDE: src}


# ── the discarded houses leave, and do not come back ─────────────────────────
class _Vault:
    def __init__(self):
        self.sent = []

    def upsert_entity(self, body):
        self.sent.append(body)
        return True


def _record(flag, days=None, status="active"):
    at = {} if days is None else {"flagged_at": (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()}
    return {"entity_id": f"{flag}{days}", "status": status, "payload": {"user_flag": flag, **at}}


class _Houses(_Vault):
    """Archive with its houses: a payload is merged, or takes the place of the old one (``replace``)."""
    def __init__(self, *records):
        super().__init__()
        self.rows = {r["entity_id"]: r for r in records}

    def get_entity_map(self, domain, status="active", **_kw):
        return {k: dict(r) for k, r in self.rows.items() if r["status"] == status}

    def upsert_entity(self, body):
        old = {} if body.get("replace") else self.rows.get(body["entity_id"], {}).get("payload") or {}
        self.rows[body["entity_id"]] = {**body, "payload": {**old, **body["payload"]}}
        return super().upsert_entity(body)


def _worker(*records):
    from worker import runner
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    w.target_domain, w.vault, w._alive, w.geocoder = "d", _Houses(*records), {}, None
    return w


def test_only_old_discarded_houses_are_deleted(monkeypatch):
    from worker import runner
    rows = [_record("discarded", 40), _record("discarded", 5), _record("favorite", 40), _record("discarded"), _record("discarded", 50, "inactive")]
    w = _worker(*rows)
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda *_a: 0)
    w._forget_old_discarded([r for r in rows if r["status"] == "active"])
    assert {k: r["status"] for k, r in w.vault.rows.items() if r["status"] == "forgotten"} == {}       # 0 = never
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda *_a: 30)
    w._forget_old_discarded([r for r in rows if r["status"] == "active"])
    gone = {k: r["payload"] for k, r in w.vault.rows.items() if r["status"] == "forgotten"}
    assert sorted(gone) == ["discarded40", "discarded50"] and all(set(p) == {"url", "forgotten_at"} for p in gone.values())      # nothing else is kept
    assert w.vault.rows["discardedNone"]["payload"]["flagged_at"]                          # its time starts now
    assert runner.is_hidden(w.vault.rows["discarded40"])                                  # an email does not bring it back


def test_a_house_put_back_meanwhile_is_not_deleted(monkeypatch):
    from worker import runner
    read = _record("discarded", 40)
    w = _worker({**read, "payload": {**read["payload"], "user_flag": "none"}})
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda *_a: 30)
    w._forget_old_discarded([read])
    assert w.vault.rows["discarded40"]["status"] == "active"


DAYS = 86400


def _site(monkeypatch, *answers):
    """Atlas answers these pages, one after the other: (status, html) or None."""
    from core.atlas_client import FetchResult
    from worker import extractor
    left = list(answers)

    class Atlas:
        def fetch_html(self, url, timeout_seconds=0):
            said = left.pop(0)
            return said and FetchResult(html=said[1], url=url, final_url=url, fetch_method="t", http_status=said[0])
    extractor._refused.clear()
    monkeypatch.setattr(extractor, "_get_atlas", lambda: Atlas())
    return left


HOUSE_PAGE = '<strong class="price">200.000 €</strong><div class="info-features"><span>80 m²</span><span>3 locali</span></div><div class="comment">Il box non è più disponibile</div>'
CHANGED_PAGE = '<div class="new-x">200.000 €</div><div class="new-y">Bella casa, il box non è più disponibile</div>'
GONE_PAGE = (404, "<p>x</p>")
OUT = {"url": IDE, "listing_status": "sold", "_unavailable_http_status": 404}


@pytest.mark.parametrize("before, ago, other_opens, answer, ends", [
    ({}, 2, True, GONE_PAGE, "forgotten"),
    ({"user_flag": "discarded"}, 2, True, GONE_PAGE, "forgotten"),
    ({"_unavailable_http_status": 0}, 2, True, GONE_PAGE, "inactive"),               # the first time it was only words: a day from now
    ({}, 0.5, True, GONE_PAGE, "inactive"),                                          # the second look is a day later
    ({}, 2, False, GONE_PAGE, "inactive"),                                           # the site says it of every listing
    ({"user_flag": "favorite"}, 2, True, GONE_PAGE, "inactive"),
    ({"visit_at": "2020-01-01T10:00:00+01:00"}, 2, True, GONE_PAGE, "inactive"),     # a visit already done
    ({"owner_note": {"text": "Bella", "at": "x"}}, 2, True, GONE_PAGE, "inactive"),
    ({}, 2, True, (200, "<p>Annuncio rimosso</p>"), "inactive"),                     # words never delete
    ({}, 2, True, (200, CHANGED_PAGE), "inactive"), ({}, 2, True, (200, "<p>Case in zona</p>"), "inactive"),       # no house: not back either
    ({}, 2, True, (403, "<p>x</p>"), "inactive"), ({}, 2, True, (503, "<p>x</p>"), "inactive"), ({}, 2, True, None, "inactive"),
    ({}, 2, True, (200, HOUSE_PAGE), "active"),                                      # it is there again
])
def test_a_listing_is_deleted_only_when_the_site_answers_twice_that_it_is_not_there(monkeypatch, before, ago, other_opens, answer, ends):
    import time
    from urllib.parse import urlparse
    w = _worker({"entity_id": IDE, "status": "inactive", "payload": {**OUT, "gone_at": time.time() - ago * DAYS, **before}})
    w._alive = {urlparse(IDE).netloc: time.time()} if other_opens else {}
    _site(monkeypatch, answer)
    w._forget_gone()
    assert w.vault.rows[IDE]["status"] == ends
    if ends == "active":
        assert w.vault.rows[IDE]["payload"]["listing_status"] == "unknown" and not w.vault.rows[IDE]["payload"]["gone_at"]


def test_with_the_site_closed_the_second_look_stops_after_three(monkeypatch):
    import time
    from urllib.parse import urlparse
    w = _worker(*({"entity_id": f"{IDE}{n}", "status": "inactive", "payload": {**OUT, "url": f"{IDE}{n}", "gone_at": time.time() - 2 * DAYS}} for n in range(6)))
    w._alive = {urlparse(IDE).netloc: time.time()}
    left = _site(monkeypatch, *[None] * 6)
    w._forget_gone()
    assert len(left) == 3


@pytest.mark.parametrize("status, html, blocked, out, by_http", [
    (404, "<p>x</p>", False, True, True), (410, "<p>x</p>", False, True, True), (404, "<p>x</p>", True, False, False), (403, "<p>x</p>", True, False, False),
    (500, "<p>x</p>", False, False, False), (451, "<p>Annuncio non più disponibile</p>", False, False, False),
    (200, "<p>L'annuncio che cerchi non è più disponibile</p>", False, True, False),
    (200, "<p>Il servizio non è più disponibile</p>", False, False, False),          # maintenance
    (200, HOUSE_PAGE, False, False, False), (200, CHANGED_PAGE, False, False, False),       # words of the description, also when the site changes its page
])
def test_what_counts_as_gone(status, html, blocked, out, by_http):
    from core.atlas_client import FetchResult
    from worker import extractor
    page = FetchResult(html=html, url=IDE, final_url=IDE, fetch_method="t", http_status=status, blocked=blocked)
    extractor._refused.clear()
    said = extractor.enrich_payload_from_listing({"url": IDE, "title": "Casa", "price": 200000}, page=page)
    assert (bool(said.get("gone_at")), said.get("_unavailable_http_status") in extractor.GONE_HTTP, said.get("listing_status") == "sold") == (out, by_http, out)
    assert bool(said.get("house_read_at")) is (html == HOUSE_PAGE)          # only then the site is believed to be open
    extractor._refused.clear()


def test_a_listing_the_owner_finds_gone_is_hidden_first_and_deleted_later():
    import time
    from worker import runner
    w = _worker({"entity_id": IDE, "status": "active", "payload": {"url": IDE, "title": "Casa"}},
                {"entity_id": IMM, "status": "active", "payload": {"url": IMM, "visit_at": "2099-01-01T10:00:00+01:00"}})
    assert (w.gone_opened(IDE), w.gone_opened(IDE), w.gone_opened(IMM), w.gone_opened("https://x.test/1")) == ("hidden", "hidden", "kept", "unknown")
    house, visit = w.vault.rows[IDE], w.vault.rows[IMM]
    assert (house["status"], house["payload"]["user_flag"], house["payload"]["title"]) == ("active", "discarded", "Casa") and house["payload"]["flagged_at"]
    assert (visit["status"], visit["payload"]["listing_status"], visit["payload"].get("user_flag")) == ("active", "sold", None)
    assert runner.not_gone(house["payload"])["user_flag"] == "none"         # opened again and it is there: among the others
    house["payload"]["gone_at"] = time.time() - 2 * DAYS
    assert w.gone_opened(IDE) == "deleted" and house is not w.vault.rows[IDE] and w.vault.rows[IDE]["status"] == "forgotten"


def test_a_gone_house_the_owner_puts_back_stays():
    from ui_api import ListingStore
    from worker import runner
    w = _worker({"entity_id": IDE, "status": "active", "payload": {"url": IDE, "title": "Casa"}})
    w.gone_opened(IDE)
    w.vault.get_entity_records = lambda *_a, **_k: list(w.vault.rows.values())
    store = ListingStore(w.vault, "d")
    from domain.listing_key import listing_key
    assert store.patch(listing_key(IDE), {"user_flag": "none"})["status"] == "unknown"
    back = w.vault.rows[IDE]["payload"]
    assert not runner.is_gone(back) and back["listing_status"] not in runner.GONE


def test_a_gone_house_with_a_visit_or_a_note_stays_on_the_page(monkeypatch):
    """One whole round: the site answers 404 to all of them, only the plain one leaves the page."""
    from worker import runner
    base = {"title": "Casa", "price": 1, "location": {"lat": 1.0, "lon": 1.0}, "page_reader": 99}
    mine = {"visit": {"visit_at": "2099-01-01T10:00:00+01:00"}, "note": {"owner_note": {"text": "Bella"}}, "love": {"user_flag": "favorite"},
            "hidden": {"user_flag": "discarded", "flagged_at": "2099-01-01"}, "plain": {}}
    w = _worker(*({"entity_id": f"{IDE}{k}", "domain": "d", "status": "active", "created_at": "2026-12-01", "payload": {**base, "url": f"{IDE}{k}", **v}} for k, v in mine.items()))
    w.brain = w.status_updater = None
    w.vault.get_entity_records = lambda *_a, **_k: [dict(r) for r in w.vault.rows.values()]
    w.vault.cleanup_entities = lambda *_a, **_k: {}
    monkeypatch.setattr(runner, "enrich_payload_from_listing", lambda p, **_k: {**p, "gone_at": 1, "_unavailable_http_status": 404, "listing_status": "sold"})
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda payload, _geo: payload)
    monkeypatch.setattr(runner.ScoutWorker, "enable_listing_enrichment", property(lambda self: True))
    monkeypatch.setattr(runner.ScoutWorker, "_publish_entity_event", lambda *_a, **_k: True)
    w.reconcile_entities()
    w.reconcile_entities()
    assert {k: w.vault.rows[f"{IDE}{k}"]["status"] for k in mine} == {"visit": "active", "note": "active", "love": "active", "hidden": "active", "plain": "inactive"}
    assert {r["payload"]["listing_status"] for r in w.vault.rows.values()} == {"sold"}


def test_the_kind_of_home_is_read_in_the_title_when_the_site_gives_it_only_there():
    from domain.kinds import type_in
    assert (type_in("Trilocale in vendita in Via Prova"), type_in("Villetta in vendita"), type_in("Via Prova 1")) == ("Trilocale", "Villetta", "")


def test_a_hidden_house_is_not_new_again(monkeypatch):
    from worker import runner
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    hidden = {IDE: {**_record("discarded", 40, "inactive"), "entity_id": IDE}}
    done = []

    class Vault(_Vault):
        def get_unevaluated(self, domain):
            return [] if done else [{"id": 1, "payload": {"title": "", "body": f'<a href="{IDE}/">Casa bella con giardino</a> 200.000 euro'}}]

        def get_entity_map(self, domain, status="active", **_kw):
            return hidden if status == "inactive" else {}

        def save_evaluation(self, record_id, evaluation):
            done.append(record_id)
            return True

    class Brain:
        def evaluate(self, _text):
            raise AssertionError("no reading for a house that left")
    w.target_domain, w._cycle_counter, w._llm_failures, w.vault = "d", 0, {}, Vault()
    w.brain, w.geocoder, w.status_updater = Brain(), None, None
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda key, floor=None: 5 if key == runner.scout_settings.BATCH_MAX_SIZE else 0)
    assert w.run_cycle() == 0 and done == [1] and not w.vault.sent


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_page_gets_the_energy_class_once_and_says_if_the_listing_was_read():
    import ui_api
    record = {"entity_id": IDE, "payload": {"url": IDE, "energy": {"energy_class": "C"}, "pending_steps": {"listing_content_enrichment": True},
              "characteristics": {"Classe energetica": "C (IPE non indicato)", "Cantina": "sì"},
              "media": {"images": [f"https://x.test/{i}.jpg" for i in range(30)], "plans": ["javascript:x"]}}}
    view = ui_api.detail_view(record)
    assert view["energy_class"] == "C" and view["cellar"] is True and view["characteristics"] == {}
    assert len(view["images"]) == 30 and view["plans"] == [] and view["page_read"] is False


def test_a_lift_the_listing_denies_is_a_no_and_not_a_question():
    from domain.wish import Wish, judge
    states = [judge({"floor": f}, {}, Wish(must=["lift"]))["checks"][0]["state"] for f in ("2º piano senza ascensore", "2")]
    assert states == ["no", "ask"]


def test_the_assistant_gets_every_house_and_knows_how_many_there_are(monkeypatch):
    from tools.retrieval import ScoutRetrievalService
    from tools.schemas import RealEstateSearchRequest
    rows = [{"entity_id": f"https://x.test/{i}", "title": f"Casa {i}", "energy": {"energy_class": "C"},
             "pricing": {"condo_fees_monthly_eur": 80}} for i in range(45)]
    service = ScoutRetrievalService("", "d", None)
    monkeypatch.setattr(service, "_fetch_archive_entities", lambda _req: rows)
    assert len(service.search(RealEstateSearchRequest())) == 45          # the list is all of them
    req = RealEstateSearchRequest(limit=12)
    found = service.search_all(req)
    text = service.search_formatted(req, found[: req.limit], len(found))
    assert "12 di 45" in text and text.count("classe energetica C") == 12 and "80 €" in text


def test_the_assistant_reads_back_the_favourites_and_the_visits():
    from tools.retrieval import ScoutRetrievalService
    from tools.schemas import RealEstateSearchRequest
    service = ScoutRetrievalService("", "d", None)
    rows = [service._compact_entity(e) for e in (
        {"url": "https://x.test/1", "title": "A", "user_flag": "favorite", "visit_at": "2027-01-03T18:30:00"},
        {"url": "https://x.test/2", "title": "B", "user_flag": "none", "visit_at": "none"})]
    first, second = service.search_formatted(RealEstateSearchRequest(), rows).split("\n\n")[1:]
    assert "tra le preferite" in first and "visita il 03/01 18:30" in first
    assert "preferite" not in second and "visita" not in second


# ── the emails already read are read again, once ─────────────────────────────
@pytest.mark.parametrize("fresh", [False, True])      # True: a new email about the same houses waits too
def test_an_old_email_gives_its_photo_and_new_houses_but_no_old_price_and_no_notice(monkeypatch, fresh):
    from worker import runner
    other = "https://www.idealista.it/immobile/8"
    src = "https://img4.idealista.it/blur/x/id.pro.it.image.master/{}.jpg"
    body = "".join(f'<a href="{url}/"><img src="{src.format(n)}">Casa bella con giardino</a> {price} euro<br>'
                   for url, n, price in ((IDE, 1, "300.000"), (other, 2, "150.000")))
    short = "".join(f'<a href="{url}/">Casa</a> {price} euro<br>' for url, price in ((IDE, "190.000"), (other, "150.000")))
    known = {IDE: {"entity_id": IDE, "domain": "d", "status": "active", "payload": {"url": IDE, "price": 200000}}}
    done, told = {}, []

    class Vault(_Vault):
        def get_unevaluated(self, domain):
            return [] if done else [{"id": 1, "payload": {"title": "", "body": body, "ai_evaluation": {"status": "parsed"}}}] + (
                [{"id": 2, "payload": {"title": "", "body": short}}] if fresh else [])

        def get_entity_map(self, domain, status="active", **_kw):
            return known if status == "active" else {}

        def save_evaluation(self, record_id, evaluation):
            done[record_id] = evaluation
            return True

    class Brain:
        def evaluate(self, _text):
            return {"raw_response": json.dumps([{"entity_id": u, "payload": {"url": u, "price": p}} for u, p in ((IDE, 300000), (other, 150000))]),
                    "model_used": "m"}
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    w.target_domain, w._cycle_counter, w._llm_failures, w.vault = "d", 0, {}, Vault()
    w.brain, w.geocoder, w.status_updater = Brain(), None, type("S", (), {"check_and_update": lambda *_a, **_k: False})()
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda key, floor=None: 5 if key == runner.scout_settings.BATCH_MAX_SIZE else 0)
    monkeypatch.setattr(runner.ScoutWorker, "enable_listing_enrichment", property(lambda self: False))
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda payload, _geo: payload)
    monkeypatch.setattr(runner.ScoutWorker, "_publish_entity_event", lambda self, entity_id, payload: told.append(entity_id) or True)
    assert w.run_cycle() == 0 and done[1]["reader"] == runner.MAIL_READER
    sent = {}
    for b in w.vault.sent:
        sent.setdefault(b["entity_id"], {}).update(b["payload"])
    assert sent[IDE]["image"] == src.format(1)
    assert sent[IDE].get("price") == (190000 if fresh else None)            # never the price of the old email
    assert sent[other]["price"] == 150000 and sent[other]["image"] == src.format(2)
    assert sorted(told) == ([IDE, other] if fresh else [])      # the first one costs less today, the second is new


def test_old_emails_are_reopened_once_and_again_only_after_a_failure():
    from core.archive_client import ArchiveDown
    from worker import runner
    answers = [ArchiveDown("x"), 6]

    class Vault:
        def read_again(self, _domain, reader):
            assert reader == runner.MAIL_READER
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    w.target_domain, w.vault = "d", Vault()
    for _ in range(3):
        w.reopen_old_mails()
    assert answers == []


def test_a_site_that_blocks_does_not_stop_the_other(monkeypatch):
    from worker import runner
    houses = [f"https://www.immobiliare.it/annunci/{n}" for n in range(5)] + [IDE]
    asked = []

    def page(payload, **_kw):
        asked.append(payload["url"])
        return {**payload, "pending_steps": {"listing_content_enrichment": payload["url"] != IDE}}
    rows = [{"entity_id": u, "domain": "d", "status": "active", "created_at": "2026-12-01", "payload":
             {"url": u, "title": "Casa", "price": 1, "location": {"lat": 1.0, "lon": 1.0}, "pending_steps": {"listing_content_enrichment": True}}} for u in houses]

    class Vault(_Vault):
        def get_entity_records(self, *_a, **_k):
            return rows

        def cleanup_entities(self, *_a, **_k):
            return {}

        def get_entity_map(self, *_a, **_k):
            return {}
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    w.target_domain, w.vault, w.geocoder, w._alive = "d", Vault(), None, {}
    monkeypatch.setattr(runner, "enrich_payload_from_listing", page)
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda payload, _geo: payload)
    monkeypatch.setattr(runner.ScoutWorker, "enable_listing_enrichment", property(lambda self: True))
    monkeypatch.setattr(runner.ScoutWorker, "_publish_entity_event", lambda *_a, **_k: True)
    w.reconcile_entities()
    assert len([u for u in asked if "immobiliare" in u]) == 3 and IDE in asked
