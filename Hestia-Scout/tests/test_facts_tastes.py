"""One set of facts for every site, what the text says with its words, the owner's tastes (dossier 2026-12-31 §9). Invented data."""
from __future__ import annotations

import json

import pytest

from core import scout_settings
from domain import opinion as opinions
from domain.house_facts import complete
from domain.listing_key import listing_key
from test_pins_roads import URL, _said, world  # noqa: F401 - the fixture
from worker import text_facts

pytestmark = pytest.mark.unit
TEXT = ("Luminoso trilocale al secondo piano senza ascensore, libero al rogito. Il terrazzo di 20 mq guarda a sud. "
        "La cucina è separata. Box doppio di 1.030 mq nel cortile.")


def _answer(monkeypatch, answer):
    monkeypatch.setattr(text_facts.TextReader, "evaluate", lambda self, text: answer)


def test_a_value_without_its_words_in_the_text_is_thrown_away():
    out = text_facts.checked({"facts": {
        "occupancy": {"value": "libero al rogito", "quote": "Libero al rogito"}, "lift": {"value": "no", "quote": "senza ascensore"},
        "cellar": {"value": "cantina", "quote": "con ampia cantina"}, "heating": {"value": "autonomo"}, "price": {"value": "1", "quote": "Luminoso"},
        "year_built": {"value": "nuovo", "quote": "Luminoso"}},
        "surfaces": [{"name": "terrazzo", "m2": 20, "quote": "terrazzo di 20 mq"}, {"name": "box", "m2": 1030, "quote": "Box doppio di 1.030 mq"},
                     {"name": "cucina", "m2": 15, "quote": "La cucina è separata"}]}, TEXT)
    assert {k: v["value"] for k, v in out["facts"].items()} == {"occupancy": "libero al rogito", "lift": False}
    assert [(s["name"], s["surface_m2"]) for s in out["surfaces"]] == [("terrazzo", 20), ("box", 1030)]


def test_a_text_is_read_once_and_stays_planned_when_the_model_is_away(monkeypatch):
    payload = {"url": URL, "summary": TEXT}
    _answer(monkeypatch, {"raw_response": "", "error": "busy"})
    assert text_facts.text_to_read(payload) and text_facts.read_text(payload) is None
    _answer(monkeypatch, {"raw_response": '{"facts": {}, "surfaces": []}', "error": None})
    done = text_facts.read_text(payload)
    assert not text_facts.text_to_read(done) and text_facts.text_to_read({**done, "summary": TEXT + " Nuovo prezzo."})
    assert not text_facts.text_to_read({"summary": "Bella casa."})


def test_two_unanswered_texts_end_the_round(monkeypatch):
    from worker import runner
    asked, one = [], object.__new__(runner.ScoutWorker)
    monkeypatch.setattr(runner, "read_text", lambda p: asked.append(p["url"]))
    one._read_texts([{"entity_id": str(n), "payload": {"url": str(n), "summary": TEXT}} for n in range(5)])
    assert len(asked) == 2


def test_both_sites_give_the_same_fields_and_the_data_win_over_the_text():
    lines = ["Balcone", "Box doppio compreso nel prezzo", "Posto auto", "Aria condizionata", "Camino"]
    payload = {"extras": {"contract": "Vendita | Nuda proprietà | Libero", "kitchen": "abitabile"}, "text_facts": {"facts": {
        "kitchen": {"value": "separata", "quote": "La cucina è separata"}, "terrace": {"value": "20 mq", "quote": "terrazzo di 20 mq"}}, "surfaces": []}}
    out = complete({"kind": "flat", "features": lines, "lift": None, "read": {}}, payload)
    assert (out["contract"], out["ownership"], out["occupancy"], out["kitchen"]) == ("Vendita", "Nuda proprietà", "Libero", "abitabile")
    assert (out["balconies"], out["garage"], out["features"]) == (True, "Box doppio compreso nel prezzo, Posto auto", ["Camino"])
    assert out["terrace"] == "20 mq" and out["read"] == {"terrace": "terrazzo di 20 mq"}
    assert "lift" in out["missing"] and "kitchen" not in out["missing"]
    assert "lift" not in complete({"kind": "house", "features": [], "lift": None}, {})["missing"]


SAID = {"for": [{"text": "Sun until evening", "about": "afternoon sun"}, "Near work"], "against": [{"text": "Old boiler", "about": "old boiler"}], "opinion": "Go."}


def test_a_taste_moves_a_reason_and_taking_it_back_brings_it_back():
    texts = lambda out: ([r["text"] for r in out["for"]], [r["text"] for r in out["against"]])  # noqa: E731
    assert texts(opinions.settled(SAID, {"minus": ["Afternoon Sun"]})) == (["Near work"], ["Sun until evening", "Old boiler"])
    assert texts(opinions.settled(SAID, {"neutral": ["old boiler"]})) == (["Sun until evening", "Near work"], [])
    assert texts(opinions.settled(SAID, {})) == (["Sun until evening", "Near work"], ["Old boiler"])


def test_a_taste_said_on_the_page_counts_now_and_for_the_next_opinion(world, monkeypatch):  # noqa: F811
    import ui_api
    c, settings, _, said = world
    monkeypatch.setattr(ui_api.OpinionWriter, "evaluate", lambda self, text: said.append(json.loads(text)) or {"raw_response": json.dumps(SAID), "error": None})
    path = f"/api/ui/listings/{listing_key(URL)}/opinion"
    assert len(_said(c, path)["for"]) == 2
    assert c.put("/api/ui/tastes", json={"about": "afternoon sun", "side": "minus"}).json()["minus"] == ["afternoon sun"]
    now = c.get(path).json()                       # the old one, already settled, while the new one is written
    assert now["state"] == "thinking" and now["against"][0]["text"] == "Sun until evening"
    _said(c, path)
    assert said[-1]["their_tastes"] == {"a_minus": ["afternoon sun"]}
    assert c.put("/api/ui/tastes", json={"about": "Afternoon sun", "side": "plus"}).json() == {"plus": ["Afternoon sun"], "minus": [], "neutral": []}
    assert c.put("/api/ui/tastes", json={"about": "afternoon sun"}).json() == {"plus": [], "minus": [], "neutral": []}
    settings.ok = False
    assert c.put("/api/ui/tastes", json={"about": "x", "side": "plus"}).status_code == 502
    assert c.put("/api/ui/tastes", json={"about": "x", "side": "best"}).status_code == 422
    assert scout_settings.tastes()["plus"] == []


def test_the_assistant_can_do_the_same(world):  # noqa: F811
    import main
    tool = next(t for t in main.mcp_tools if t.name == "scout_taste")
    assert tool.handler(about="afternoon sun", side="minus")["tastes"]["minus"] == ["afternoon sun"]
    assert tool.handler()["tastes"]["minus"] == ["afternoon sun"] and tool.handler(side="plus")["status"] == "error"
    assert tool.handler(about="afternoon sun", side="forget")["tastes"]["minus"] == []


def test_what_comes_from_the_text_is_not_told_to_the_opinion_as_data():
    said = opinions.facts({"cellar": "in the box", "kitchen": "open", "lift": False, "read": {"cellar": "box as cellar"}, "summary": TEXT}, {}, None)
    assert "cellar" not in said and said["kitchen"] == "open" and said["lift"] is False and said["text_of_the_listing"] == TEXT


# ── the listings the owner opens ─────────────────────────────────────────────
IMM = "https://www.immobiliare.it/annunci/5"        # external-name: the site's own address
PAGE = ('<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"detailData": {"realEstate": {"id": 5, "title": "Flat, Example street",'
        '"price": {"value": 150000}, "properties": [{"surface": "80 m²", "rooms": "3", "bathrooms": "2", "location": {"city": "Town"}}]}}}}}</script>')


def _reader(houses):
    from worker import runner
    w, sent = runner.ScoutWorker.__new__(runner.ScoutWorker), []

    class Vault:
        def get_entity_map(self, domain, status="active", **_kw):
            return houses if status == "active" else {}

        def upsert_entity(self, body):
            sent.append(body)
            return True
    w.target_domain, w.vault, w.geocoder = "d", Vault(), None
    w._read_texts = lambda _records: None
    w._publish_entity_event = lambda **_kw: (_ for _ in ()).throw(AssertionError("no notice: the owner is looking at it"))
    return w, sent


def _page(html):
    from core.atlas_client import FetchResult
    return FetchResult(html=html, url=IMM, final_url=IMM, fetch_method="opened_by_owner")


def test_a_listing_the_owner_opens_is_read_without_opening_anything(monkeypatch):
    from worker import extractor, runner
    monkeypatch.setattr(extractor, "_get_atlas", lambda: (_ for _ in ()).throw(AssertionError("nothing is opened")))
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda p, _g: p)
    w, sent = _reader({})
    assert w.read_opened(IMM, _page(PAGE)) == "read"
    assert sent[0]["entity_id"] == IMM and sent[0]["payload"]["price"] == 150000 and sent[0]["payload"]["specs"]["bathrooms"] == 2
    # A house that came from an email: completed, the owner's mark is not written over.
    w, sent = _reader({IMM: {"entity_id": IMM, "status": "active", "payload": {"url": IMM, "user_flag": "favorite", "pending_steps": {"listing_content_enrichment": True}}}})
    assert w.read_opened(IMM, _page(PAGE)) == "read"
    assert sent[0]["payload"]["pending_steps"] == {"listing_content_enrichment": False} and "user_flag" not in sent[0]["payload"]
    w, sent = _reader({})
    assert w.read_opened(IMM, _page("<html><body>nothing here</body></html>")) == "nothing" and not sent


def test_a_site_that_refuses_is_left_alone_for_hours(monkeypatch):
    from core.atlas_client import FetchResult
    from worker import extractor
    asked = []

    class Atlas:
        def fetch_html(self, url, timeout_seconds):
            asked.append(url)
            return FetchResult(html="check", url=url, final_url=url, fetch_method="x", blocked=True, http_status=403)
    monkeypatch.setattr(extractor, "_refused", {})
    monkeypatch.setattr(extractor, "_get_atlas", Atlas)
    for _ in range(3):
        assert extractor.enrich_payload_from_listing({"url": IMM})["pending_steps"]["listing_content_enrichment"] is True
    assert len(asked) == 1


def test_only_listings_are_taken_and_the_ones_to_complete_have_their_list(monkeypatch):
    import main
    import ui_api
    from fastapi.testclient import TestClient
    taken = []
    monkeypatch.setattr(main.worker, "left_out", lambda _url, _page: "")
    monkeypatch.setattr(main.worker, "read_opened", lambda url, _page: taken.append(url))
    monkeypatch.setattr(main.ui_store, "records", lambda fresh=False: [])
    client = TestClient(main.api_app)
    assert client.post("/api/scout/opened-page", json={"url": IMM + "/?x=1", "html": "x" * 200}).json()["status"] == "started"
    for wrong in ("https://www.immobiliare.it/vendita-case/", "https://example.test/annunci/5", "https://immobiliare.it.example.test/annunci/5"):
        assert client.post("/api/scout/opened-page", json={"url": wrong, "html": "x" * 200}).status_code == 422
    assert taken in ([], [IMM])                          # read beside the answer
    views = [ui_api.to_view({"entity_id": str(i), "payload": p}) for i, p in enumerate([
        {"pending_steps": {"listing_content_enrichment": True}}, {"pending_steps": {"listing_content_enrichment": False}},
        {"pending_steps": {"listing_content_enrichment": True}, "user_flag": "discarded"}])]
    assert [v["id"] for v in ui_api.filter_views(views, flag="to_complete")] == [views[0]["id"]]


def test_there_is_one_and_nothing_else_is_not_shown_as_an_english_yes():
    said = text_facts.checked({"facts": {"climatization": {"value": "yes", "quote": "box doppio"}, "garden": {"value": "no", "quote": "box doppio"}}}, "Con box doppio.")
    assert said["facts"] == {"climatization": {"value": True, "quote": "box doppio"}}


def test_a_rental_the_owner_opens_does_not_join_the_houses_to_buy(monkeypatch):
    from domain.kinds import for_rent
    from worker import runner
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda p, _g: p)
    w, sent = _reader({})
    assert w.read_opened(IMM, _page(PAGE.replace("150000", "800"))) == "rental" and not sent
    assert for_rent({"title": "Bilocale in affitto, Via Uno"}) and for_rent({"characteristics": {"Contratto": "Affitto"}})
    assert not for_rent({"title": "Bilocale in vendita, oggi in affitto", "price": 90000}) and not for_rent({"title": "Casa", "price": 90000})
    # With a tenant inside it is still for sale; the contract, wherever the site's page put it, counts more than the rest.
    assert not for_rent({"title": "Bilocale attualmente in affitto", "price": 90000})
    assert not for_rent({"title": "Bilocale attualmente in affitto", "extras": {"contract": "Vendita"}})
    assert not for_rent({"title": "Casa", "price": 3000, "characteristics": {"Contratto": "Vendita"}})
    assert for_rent({"title": "Villa", "price": 6000, "extras": {"contract": "Affitto"}}) and for_rent({"title": "Villa in affitto", "price": 6000})


def test_the_owner_is_told_what_was_left_out_and_why(monkeypatch):
    import main
    from fastapi.testclient import TestClient
    w, sent = _reader({})
    monkeypatch.setattr(main, "worker", w)
    client = TestClient(main.api_app)

    def opened(html):
        return client.post("/api/scout/opened-page", json={"url": IMM, "html": html})
    rental = opened(PAGE.replace("150000", "800")).json()
    assert (rental["status"], rental["why"]) == ("left_out", "rental") and rental["message"]
    assert opened("<html><body>" + "nothing here " * 20 + "</body></html>").json()["why"] == "nothing" and not sent
    monkeypatch.setattr(w, "left_out", lambda *_a: (_ for _ in ()).throw(RuntimeError("down")))
    assert opened(PAGE).status_code == 503


def test_a_site_that_refuses_starts_no_round(monkeypatch):
    import main
    from worker import extractor
    monkeypatch.setattr(main.ui_store, "records", lambda fresh=False: [{"payload": {"url": IMM, "pending_steps": {"listing_content_enrichment": True}}}])
    monkeypatch.setattr(extractor, "_refused", {"immobiliare": extractor.time.monotonic() + 60})
    monkeypatch.setattr(main, "_atlas_answers", lambda: (_ for _ in ()).throw(AssertionError("nothing to ask")))
    assert main.scout_unread_pages() == {"status": "nothing", "waiting": 0}


# ── what the owner says of one house ─────────────────────────────────────────
def test_what_the_owner_says_of_a_house_is_kept_and_reaches_the_opinion(monkeypatch):
    import main
    import ui_api
    from fastapi.testclient import TestClient
    record = {"entity_id": IMM, "payload": {"url": IMM, "title": "Flat", "price": 150000, "opinion": {"of": "x", "for": [{"text": "Two baths", "about": "baths"}]}}}

    class Archive:
        def get_entity_records(self, **_kw):
            return [record]

        def upsert_entity(self, body):
            record["payload"].update(body["payload"])
            return True
    store = ui_api.ListingStore(Archive(), "d")
    monkeypatch.setattr(main, "ui_store", store)
    monkeypatch.setattr(ui_api.places_client, "places", lambda: [])
    tool = {t.name: t.handler for t in main.mcp_tools}
    said = tool["scout_mark"](house=IMM, note="  Too dark, but I like the kitchen ")
    assert said["status"] == "ok" and said["note"] == "Too dark, but I like the kitchen"
    all_of_it = tool["scout_house"](house=IMM)
    assert all_of_it["facts"]["they_said_of_this_house"] == said["note"] and all_of_it["what_you_think"]["for"][0]["text"] == "Two baths"
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(ui_api.build_router(store, lambda: {}, lambda: {}))
    client, key = TestClient(app), store.views()[0]["id"]
    assert client.get(f"/api/ui/listings/{key}").json()["note_mine"] == said["note"]
    assert client.patch(f"/api/ui/listings/{key}", json={"note": ""}).json()["note_mine"] == ""
    assert client.get(f"/api/ui/listings/{key}").json()["note_mine"] == "" and "they_said_of_this_house" not in tool["scout_house"](house=IMM)["facts"]
    assert tool["scout_house"](house="nothing")["status"] == "error"


# ── a page opened by the owner, with the fields the site really has (made-up values) ─────────
def test_a_no_in_the_rows_is_an_answer_and_nothing_is_told_twice():
    from test_listing_data import _house
    from ui_api import detail_view
    from worker.sites.immobiliare import ImmobiliareSiteHandler
    data = {"props": {"pageProps": {"detailData": {"realEstate": {
        "id": 1, "title": "Trilocale via Prova, Paese", "price": {"value": 100000}, "contract": "sale",
        "advertiser": {"supervisor": {"displayName": ". ."}},
        "properties": [{"elevator": False, "rooms": "3", "floors": "2 piani", "floor": {"value": "1"}, "surface": "90 m²",
                        "typologyValue": "Trilocale | Classe immobile media", "features": ["Mansarda", "Fibra ottica"], "energy": {"heatingType": "autonomo"},
                        "primaryFeatures": [{"name": "balcone", "value": 3, "isVisible": True}]}]}}}}}
    rows = {"Ascensore": "No", "Terrazzo": "No", "Balcone": "Sì", "Piani edificio": "2", "Locali": "3", "Tipologia": "Trilocale | Classe immobile media", "Portiere": "Mezza giornata", "Riscaldamento": "Gas naturale"}
    html = (f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script><dl>'
            + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows.items()) + "</dl>")
    got = _house(ImmobiliareSiteHandler(), html, IMM).model_dump(mode="json")
    view = detail_view({"entity_id": IMM, "payload": {**got, "characteristics": rows}})
    assert view["lift"] is False and view["terrace"] is False and view["balconies"] and not {"lift", "terrace", "balconies"} & set(view["missing"])
    assert view["characteristics"] == {"Portiere": "Mezza giornata", "Riscaldamento": "Gas naturale"}       # it says more than the field
    assert view["property_type"] == "Trilocale" and view["agent"] == "" and view["features"] == ["Mansarda", "Fibra ottica", "Classe immobile media"]


@pytest.mark.parametrize("rows, balcony, parking, without", [
    ({"Box, posti auto": "No", "Terrazzo": "No", "Balcone": "No"}, False, False, ["balcony", "parking"]),
    ({"Box, posti auto": "1 in garage", "Terrazzo": "Sì"}, True, True, []),
    ({"Terrazzo": "No"}, False, False, []),                                  # nothing on the balcony or the garage: to be asked
])
def test_garage_and_terrace_told_only_in_the_rows(rows, balcony, parking, without):
    from domain.house_facts import specs_of
    from domain.wish import Wish, facts_of, has_all, judge
    from ui_api import detail_view
    payload = {"url": IMM, "title": "Trilocale", "characteristics": rows}
    view = detail_view({"entity_id": IMM, "payload": payload})
    assert (view["balcony"], view["parking"], view["without"]) == (balcony, parking, without)
    assert view["garage"] == (False if without else rows.get("Box, posti auto"))
    states = ["yes" if there else "no" if name in without else "ask" for name, there in (("balcony", balcony), ("parking", parking))]
    wish = Wish(must=["balcony", "parking"])
    assert [c["state"] for c in judge(view, payload, wish)["checks"]] == [c["state"] for c in judge(facts_of(payload), payload, wish)["checks"]] == states
    assert has_all(specs_of(payload), ["balcony", "parking"]) is (balcony and parking)
