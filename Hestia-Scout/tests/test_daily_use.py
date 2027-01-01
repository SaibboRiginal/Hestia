"""Regression tests of the daily-use acceptance (docs/work/2026-12-22-daily-use-acceptance): from the alert email to
the house the owner reads."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

A, B, C = (f"https://www.idealista.it/immobile/{n}" for n in (1, 2, 3))


# ── one house, one identity ──────────────────────────────────────────────────
@pytest.mark.parametrize("url", ["http://idealista.it/immobile/1/", "https://www.idealista.it/en/immobile/1/?x=1#foto",
                                 "https://WWW.idealista.it/immobile/1/contact"])
def test_every_spelling_of_a_listing_link_is_the_same_house(url):
    from domain.listing_url import normalize_listing_url
    assert normalize_listing_url(url) == A


def test_unknown_sites_and_look_alikes_keep_their_address():
    from domain.listing_url import normalize_listing_url
    assert normalize_listing_url("https://agency.example/casa/7/?utm=1") == "https://agency.example/casa/7"
    assert normalize_listing_url("https://notidealista.it/immobile/1/") == "https://notidealista.it/immobile/1"


# ── the town of an address, in any order ─────────────────────────────────────
@pytest.mark.parametrize("address,town", [
    ("Via Roma 3, 20900 Monza (MB)", "Monza"), ("Via Monte Rosa, 12, Quartiere Lotto - Novara, Milano, Lombardia", "Milano"),
    ("SESTO SAN GIOVANNI", "Sesto San Giovanni"), ("Via Torino 4", "")])
def test_town_of_an_address(address, town):
    from domain.places import city_of
    assert city_of({"address": address}) == town


def test_a_street_named_like_a_town_is_not_that_town():
    from domain.places import in_place
    house = {"address": "Via Roma 3, Milano", "title": "Trilocale in Via Roma, Milano"}
    assert in_place(house, "milano") and not in_place(house, "Roma")


# ── prices ───────────────────────────────────────────────────────────────────
def test_amounts_leave_out_the_price_per_square_metre():
    from worker.extractor import amounts_in
    assert amounts_in("€ 250.000 · 2.900 €/m² · 88 m²") == [250000]


def test_a_new_price_is_taken_and_another_amount_is_not():
    from worker.extractor import pick_price
    assert pick_price([250000, 235000]) == 235000
    assert pick_price([235000], known=250000) == 235000
    assert pick_price([1200], known=250000) == 250000          # the service charges


def test_price_per_square_metre_follows_the_price():
    from worker.extractor import with_price
    out = with_price({"price": 250000, "specs": {"surface_m2": 100}, "pricing": {"price": 250000, "price_per_m2": 2500}},
                     200000, 250000)
    assert out["price"] == 200000 and out["pricing"] == {"price": 200000, "price_per_m2": 2000}


@pytest.mark.parametrize("above", [True, False])
def test_each_house_of_an_alert_takes_its_own_price(above):
    from worker.pre_parser import listing_amounts
    rows = [(A, "€ 100.000"), (B, "€ 200.000"), (C, "€ 300.000")]
    text = "".join(f"{p}\nTrilocale [PROPERTY_LINK: {u}/]\n\n" if above else f"Trilocale [PROPERTY_LINK: {u}/]\n{p}\n\n"
                   for u, p in rows)
    assert listing_amounts(text) == {A: [100000], B: [200000], C: [300000]}


def test_page_fills_what_the_model_left_empty_and_shows_the_price_drop():
    from bs4 import BeautifulSoup
    from worker.extractor import _enrich_from_page

    class Site:
        def enrich(self, _soup, payload):
            assert "rooms" not in payload["specs"] and payload["price"] is None
            return {**payload, "price": 235000, "specs": {**payload["specs"], "rooms": 3}}

    out = _enrich_from_page(Site(), BeautifulSoup("", "html.parser"),
                            {"price": 250000, "specs": {"rooms": None, "surface_m2": 80}})
    assert out["price"] == 235000 and out["specs"]["rooms"] == 3


# ── a new reading never erases what is known ─────────────────────────────────
def test_only_what_the_new_reading_says_is_written():
    from worker.runner import only_known
    assert only_known({"title": "", "listing_status": "unknown", "price": 1, "specs": {"elevator": False, "rooms": 3}}) == \
        {"price": 1, "specs": {"rooms": 3}}


class _Vault:
    def __init__(self):
        self.saved = []

    def upsert_entity(self, body):
        self.saved.append(body)
        return True


def _worker():
    from worker.runner import ScoutWorker
    w = ScoutWorker.__new__(ScoutWorker)
    w.vault, w.target_domain, w.geocoder = _Vault(), "real_estate", None
    w.told = []
    w._publish_entity_event = lambda entity_id, payload: w.told.append(entity_id) or True
    return w


def test_maintenance_writes_only_its_changes():
    """The owner marks a house while the maintenance works on the pages: the mark stays."""
    w = _worker()
    w._save({"entity_id": A, "payload": {"price": 1, "title": "x"}}, {"price": 2, "title": "x"})
    assert w.vault.saved[0]["payload"] == {"price": 2}


def test_price_drop_is_told_but_not_of_a_discarded_house():
    w = _worker()
    w._update_price(A, [235000], {"entity_id": A, "payload": {"price": 250000}})
    w._update_price(B, [235000], {"entity_id": B, "payload": {"price": 250000, "user_flag": "discarded"}})
    assert w.told == [A] and [s["payload"]["price"] for s in w.vault.saved] == [235000, 235000]


def test_a_house_the_model_forgot_is_stored_from_the_email():
    from worker.extractor import payload_from_text
    out = payload_from_text(A, f"Trilocale in Via Lecco 9, Monza [PROPERTY_LINK: {A}/]\n€ 259.000\n88 m² · 3 locali", [259000])
    assert (out["price"], out["specs"]["surface_m2"], out["specs"]["rooms"]) == (259000, 88, 3)
    assert out["address"] == "Via Lecco 9, Monza"


def test_a_house_keeps_the_first_email_it_was_seen_in(monkeypatch):
    monkeypatch.setattr("worker.runner.enrich_payload_geolocation", lambda payload, _g: payload)
    w = _worker()
    monkeypatch.setattr(type(w), "enable_listing_enrichment", False)
    w.new_houses = 0
    assert w._store_house(A, {"url": A, "price": 1}, None, tell=False, mail="m1")
    assert w._store_house(A, {"url": A, "price": 1}, {"payload": {"from_mail": "m1"}}, tell=False, mail="m2")
    assert w.vault.saved[0]["payload"]["from_mail"] == "m1" and w.vault.saved[1]["payload"].get("from_mail") != "m2"


# ── an email that arrives during a cycle is read at its end ──────────────────
def test_a_call_during_a_cycle_runs_it_again(monkeypatch):
    import main
    runs = []

    def once(trigger):
        runs.append(trigger)
        if len(runs) == 1:
            assert main.run_cycle_guarded("mail")["status"] == "busy"
        return {"status": "ok"}

    monkeypatch.setattr(main, "_run_one_cycle", once)
    assert main.run_cycle_guarded("agenda") == {"status": "ok"}
    assert len(runs) == 2


# ── sold favourites ──────────────────────────────────────────────────────────
def test_a_sold_favourite_stays_among_the_favourites_only():
    from ui_api import filter_views, to_view
    v = to_view({"entity_id": A, "created_at": "2026-12-20T10:00:00Z",
                 "payload": {"url": A, "title": "x", "listing_status": "sold", "user_flag": "favorite", "price": 1}})
    assert filter_views([v]) == [] and filter_views([v], flag="favorite") == [v]


# ── where a house is ─────────────────────────────────────────────────────────
class _Map:
    """The map knows a town called None (near Turin) and Monza."""
    def __init__(self):
        self.asked = []

    def geocode(self, query):
        self.asked.append(query)
        q = query.lower()
        return (44.93, 7.54) if "none" in q else (45.59, 9.29) if "monza" in q else None


def test_a_house_without_an_address_is_not_put_in_the_town_of_none():
    from worker.extractor import enrich_payload_geolocation
    town = _Map()
    out = enrich_payload_geolocation({"url": A, "address": None, "title": None}, town)
    assert "location" not in out and town.asked == []


def test_a_wrong_position_is_put_right_when_the_address_is_known():
    from worker.extractor import enrich_payload_geolocation, has_position
    wrong = {"lat": 44.93, "lon": 7.54, "query": "None", "source": "nominatim"}
    assert not has_position({"location": wrong}) and has_position({"location": {"lat": 1, "lon": 2}})
    out = enrich_payload_geolocation({"url": A, "address": "via Lecco 9, Monza", "location": wrong}, _Map())
    assert out["location"]["lat"] == 45.59
    assert "location" not in enrich_payload_geolocation({"url": A, "address": None, "location": wrong}, _Map())


def test_a_year_before_the_price_is_not_part_of_it():
    from worker.extractor import amounts_in
    assert amounts_in("built in 2024 350.000 €") == [350000]


def test_a_long_page_does_not_stop_the_reading():
    """GitHub notes 2026-12-23: patterns that read a long run of digits or spaces again from each of its characters."""
    import time
    from worker.extractor import amounts_in
    from worker.sites.idealista import IdealistaSiteHandler
    from worker.sites.immobiliare import ImmobiliareSiteHandler
    start = time.monotonic()
    for text in ("0" * 40000, "1.000." * 8000, " \n" * 20000, "0 " * 20000):
        amounts_in(text)
        IdealistaSiteHandler._extract_money_int(text)
        ImmobiliareSiteHandler._extract_money_int(text)
    assert time.monotonic() - start < 3
    assert IdealistaSiteHandler._extract_money_int("125.000 €") == ImmobiliareSiteHandler._extract_money_int("da 125.000 €") == 125000
