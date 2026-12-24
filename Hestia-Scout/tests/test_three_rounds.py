"""Faults found by the review of 2026-12-24 (docs/work/2026-12-23-three-review-rounds)."""
from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

pytestmark = pytest.mark.unit


def test_the_surface_on_the_next_line_is_not_part_of_the_price():
    from worker.extractor import amounts_in, payload_from_text, to_price
    assert amounts_in("€ 250.000\n120 m²") == [250000]
    assert amounts_in("120\n250.000 €") == [250000]
    assert amounts_in("250 000 euro") == [250000]
    assert to_price("250.000 - 280.000 €") == 250000 and to_price("€ 250.000,00") == 250000
    assert payload_from_text("u", "Villa con parco\n1.200 m²", [])["specs"]["surface_m2"] == 1200


def test_the_answer_of_the_model_is_read_with_words_around_it():
    from worker.extractor import parse_ai_entities
    assert parse_ai_entities('Here they are:\n```json\n[{"entity_id": "a"}]\n```\nDone.') == [{"entity_id": "a"}]


def test_numbers_of_the_pages():
    from worker.sites.base import money_in, number_in
    assert number_in("85.5 m²") == 85.5 and number_in("1.200 m²") == 1200 and number_in("85,5") == 85.5
    assert money_in("1.667,50 €/m²") == 1667 and money_in("€ 250 000") == 250000 and money_in("€ 250.000 235.000") == 250000


def test_the_heating_of_the_energy_block_is_kept_and_the_stored_house_is_not_touched():
    from worker.extractor import _enrich_from_page
    from worker.sites.immobiliare import ImmobiliareSiteHandler
    page = BeautifulSoup("<ul class='Energy_wrapper'><li><p>Riscaldamento</p><span>Autonomo</span></li>"
                         "<li><p>Anno di costruzione</p><span>1970</span></li></ul>", "html.parser")
    stored = {"url": "https://www.immobiliare.it/annunci/1", "price": 200000, "specs": {"rooms": 3}, "energy": {"climatization": "x"}}
    found = _enrich_from_page(ImmobiliareSiteHandler(), page, stored)
    assert found["specs"]["heating"] == "Autonomo" and found["energy"]["year_built"] == 1970
    assert stored["energy"] == {"climatization": "x"}, "what changed is found by comparing with the stored house"


def test_house_numbers_written_as_text():
    from domain.house_entity import HouseEntity
    p = HouseEntity.from_extracted(entity_id="https://x.it/1", domain="d", payload={
        "price": float("nan"), "specs": {"surface_m2": "82,5 m²"}, "location": {"lat": "45.464", "lon": "9.19"}}).payload
    assert p.price is None and p.specs.surface_m2 == 82.5 and p.location.lat == 45.464


def test_a_typed_price_is_not_read_as_two_hundred_euro():
    from tools.schemas import RealEstateSearchRequest
    assert RealEstateSearchRequest(price_max="200.000", rooms_min="").price_max == 200000


def _worker(vault, answer):
    from worker import runner
    w = runner.ScoutWorker.__new__(runner.ScoutWorker)
    w.target_domain, w._cycle_counter, w._llm_failures, w.vault = "real_estate", 0, {}, vault

    class Brain:
        def evaluate(self, _text):
            return {"raw_response": answer, "model_used": "m"}
    w.brain, w.geocoder, w.status_updater = Brain(), None, None
    return w


class _Vault:
    def __init__(self, known=None, stores=True):
        self.known, self.stores, self.done = known, stores, {}

    def get_unevaluated(self, domain):
        return [] if self.done else [{"id": 1, "payload": {"title": "", "body":
                '<a href="https://www.idealista.it/immobile/7/">Casa bella con giardino e box</a> 200.000 euro'}}]

    def get_entity_map(self, domain, **_kw):
        from core.archive_client import ArchiveDown
        if self.known is None:
            raise ArchiveDown("x")
        return self.known

    def save_evaluation(self, record_id, evaluation):
        self.done[record_id] = evaluation
        return True

    def upsert_entity(self, _body):
        return self.stores


@pytest.fixture
def quiet(monkeypatch):
    from worker import runner
    monkeypatch.setattr(runner.scout_settings, "get_int", lambda key, floor=None: 5 if key == runner.scout_settings.BATCH_MAX_SIZE else 0)
    monkeypatch.setattr(runner.ScoutWorker, "enable_listing_enrichment", property(lambda self: False))
    monkeypatch.setattr(runner, "enrich_payload_geolocation", lambda payload, _geo: payload)
    monkeypatch.setattr(runner.ScoutWorker, "_publish_entity_event", lambda self, entity_id, payload: True)


def test_emails_wait_when_the_known_houses_cannot_be_read(quiet):
    vault = _Vault(known=None)
    assert _worker(vault, "[]").run_cycle() == 1 and not vault.done


def test_emails_wait_when_the_house_was_not_stored(quiet):
    vault = _Vault(known={}, stores=False)
    assert _worker(vault, "[]").run_cycle() == 1 and not vault.done


def test_an_email_never_readable_is_left_after_three_tries(quiet):
    vault = _Vault(known={})
    w = _worker(vault, "no json here")
    assert [w.run_cycle() for _ in range(3)] == [1, 1, 0]
    assert vault.done


def test_the_state_of_a_house_is_changed_alone():
    from worker.status_updater import StatusUpdater
    sent = []

    class Vault:
        def upsert_entity(self, body):
            sent.append(body)
            return True
    updater = StatusUpdater(Vault(), "d")
    assert updater.check_and_update("e", "Immobile venduto", {"payload": {"listing_status": "available", "user_flag": "favorite"}})
    assert sent[0]["payload"] == {"listing_status": "sold"}


def test_no_answer_from_the_archive_is_not_no_house(monkeypatch):
    import tools.retrieval as r
    from core.archive_client import ArchiveClient, ArchiveDown

    class Down:
        status_code = 503
    monkeypatch.setattr(r.requests, "post", lambda *a, **k: Down())
    service = r.ScoutRetrievalService("", "d", None, hub_api_url="http://hub")
    with pytest.raises(ArchiveDown):
        service.search(r.RealEstateSearchRequest())
    with pytest.raises(ArchiveDown):
        ArchiveClient("", "http://hub").get_entity_records("d", strict=True)
