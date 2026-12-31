"""Tests — Scout real-estate retrieval (Phase 12)

Tests for Scout geocoding utilities, schemas, and health endpoint.
No real external HTTP calls.
"""
from __future__ import annotations

import math
import pytest
from unittest.mock import patch, MagicMock


# ─────────────────────────────────────────────────────────────────────────────
# haversine_km
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestHaversine:
    def test_same_point_is_zero(self):
        from tools.geocoding import haversine_km
        assert haversine_km(
            45.0, 9.0, 45.0, 9.0) == pytest.approx(0.0, abs=0.01)

    def test_milan_rome_approx_distance(self):
        from tools.geocoding import haversine_km
        # Milan (45.46, 9.19) to Rome (41.90, 12.49) ≈ 477 km
        dist = haversine_km(45.46, 9.19, 41.90, 12.49)
        assert 450 < dist < 510

    def test_symmetry(self):
        from tools.geocoding import haversine_km
        d1 = haversine_km(45.0, 9.0, 41.9, 12.5)
        d2 = haversine_km(41.9, 12.5, 45.0, 9.0)
        assert d1 == pytest.approx(d2, abs=0.001)


# ─────────────────────────────────────────────────────────────────────────────
# extract_city_from_text
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestExtractCityFromText:
    def test_extract_after_in(self):
        from tools.geocoding import extract_city_from_text
        result = extract_city_from_text("case in Milano")
        assert result is not None
        assert "milano" in result.lower()

    def test_extract_after_a(self):
        from tools.geocoding import extract_city_from_text
        result = extract_city_from_text("appartamenti a Roma")
        assert result is not None
        assert "roma" in result.lower()

    def test_no_keyword_returns_none(self):
        from tools.geocoding import extract_city_from_text
        result = extract_city_from_text("cercasi appartamento trilocale")
        assert result is None

    def test_empty_string_returns_none(self):
        from tools.geocoding import extract_city_from_text
        assert extract_city_from_text("") is None


# ─────────────────────────────────────────────────────────────────────────────
# GeocodingService caching
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestGeocodingService:
    def test_empty_query_returns_none(self):
        from tools.geocoding import GeocodingService
        svc = GeocodingService()
        assert svc.geocode("") is None

    def test_cache_hit_avoids_network(self, monkeypatch):
        monkeypatch.setattr("requests.get", lambda *a, **
                            kw: (_ for _ in ()).throw(AssertionError("network called")))
        from tools.geocoding import GeocodingService
        svc = GeocodingService()
        svc._cache["milano"] = (45.46, 9.19)
        result = svc.geocode("Milano")
        assert result == (45.46, 9.19)

    def test_network_error_returns_none(self, monkeypatch):
        monkeypatch.setattr("requests.get", lambda *a, **
                            kw: (_ for _ in ()).throw(ConnectionError("timeout")))
        from tools.geocoding import GeocodingService
        svc = GeocodingService()
        result = svc.geocode("NonexistentCityXYZ")
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# Scout schemas
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestScoutSchemas:
    def test_real_estate_search_request_defaults(self):
        from tools.schemas import RealEstateSearchRequest
        req = RealEstateSearchRequest()
        assert req.limit == 50      # «the list» = all of them
        assert req.nearby is False
        assert req.radius_km == 20.0

    def test_module_tool_query_request_valid(self):
        from tools.schemas import ModuleToolQueryRequest
        req = ModuleToolQueryRequest(
            domain="real_estate", query="trilocale Milano")
        assert req.domain == "real_estate"
        assert req.sort_order == "desc"


# ─────────────────────────────────────────────────────────────────────────────
# Scout health endpoint
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.api
class TestScoutHealth:
    def test_health_returns_200(self):
        with patch("requests.post"), patch("requests.get"), \
                patch("hestia_common.startup_utils.wait_for_http_ready"), \
                patch("hestia_common.startup_utils.wait_for_hub_services"), \
                patch("worker.runner.ScoutWorker.__init__", return_value=None), \
                patch("tools.geocoding.GeocodingService.__init__", return_value=None), \
                patch("tools.retrieval.ScoutRetrievalService.__init__", return_value=None):
            from fastapi.testclient import TestClient
            import main as scout_main
            client = TestClient(scout_main.api_app,
                                raise_server_exceptions=False)
            resp = client.get("/health")
        assert resp.status_code == 200

    def test_health_body_service_scout(self):
        with patch("requests.post"), patch("requests.get"), \
                patch("hestia_common.startup_utils.wait_for_http_ready"), \
                patch("hestia_common.startup_utils.wait_for_hub_services"), \
                patch("worker.runner.ScoutWorker.__init__", return_value=None), \
                patch("tools.geocoding.GeocodingService.__init__", return_value=None), \
                patch("tools.retrieval.ScoutRetrievalService.__init__", return_value=None):
            from fastapi.testclient import TestClient
            import main as scout_main
            client = TestClient(scout_main.api_app,
                                raise_server_exceptions=False)
            body = client.get("/health").json()
        assert body.get("status") == "ok"
        assert "scout" in body.get("service", "").lower()


@pytest.mark.unit
def test_oracle_evaluator_sends_use_case_not_model(monkeypatch):
    """Model choice lives in Oracle (use case scout.listings → chain): Scout sends only the use case."""
    from evaluators.oracle_evaluator import OracleEvaluator
    sent = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"status_code": 200, "payload": {"response": "{}", "model": "gemini-2.5-flash"}}

    def _post(url, json=None, timeout=None):
        sent.update(url=url, body=json["body"])
        return _Resp()

    monkeypatch.setattr("evaluators.oracle_evaluator.requests.post", _post)
    out = OracleEvaluator("SYS", hub_api_url="http://hub/api").evaluate("annuncio")
    assert sent["url"] == "http://hub/api/route/oracle/api/llm/generate"
    assert sent["body"]["use_case"] == "scout.listings"
    assert "model" not in sent["body"] and "provider" not in sent["body"]
    assert out == {"raw_response": "{}", "model_used": "gemini-2.5-flash", "error": None}


@pytest.mark.unit
class TestListingDisplay:
    """Telegram card of a search (docs/work/2026-10-23-telegram-from-scratch §6)."""

    def test_card_has_link_price_surface(self):
        with patch("tools.retrieval.ScoutRetrievalService.__init__", return_value=None):
            from tools.retrieval import ScoutRetrievalService
            svc = ScoutRetrievalService()
        d = svc.display_of([{"title": "Bilocale Navigli", "url": "https://example.org/1", "price": 250000,
                             "address": "Milano", "specs": {"surface_m2": 60, "rooms": 2}}])
        row = d["items"][0]
        assert row["title"] == "Bilocale Navigli" and row["url"] == "https://example.org/1"
        assert row["meta"][:2] == ["250.000 €", "60 m²"] and "Milano" in row["meta"]
        assert svc.display_of([])["lines"] == ["Nessuna casa trovata."]


@pytest.mark.unit
def test_the_list_says_how_many_there_are_and_what_each_has(monkeypatch):
    """«The list of all the houses» gave one: the answer must say the total, and what was asked for (a balcony)."""
    from tools.retrieval import ScoutRetrievalService
    from tools.schemas import RealEstateSearchRequest
    svc = ScoutRetrievalService("", "d", None)
    houses = [{"title": f"Casa {n}", "url": f"https://example.org/{n}", "price": 100000 + n,
               "specs": {"balcony_or_terrace": n == 1, "floor": "2"}} for n in range(60)]
    monkeypatch.setattr(svc, "_fetch_archive_entities", lambda req: houses)
    req = RealEstateSearchRequest()
    found = svc.search_all(req)
    text = svc.search_formatted(req, found[: req.limit], len(found))
    assert len(found) == 60 and "50 di 60" in text and text.count("• [") == 50
    assert text.count("Balcone o terrazzo") == 1 and "Non al piano terra" in text
    card = svc.display_of(found[: req.limit], len(found))
    assert card["subtitle"] == "60 trovate" and card["footer"] == "e altre 40"
    only = svc.search(RealEstateSearchRequest(must=["balcony"]))
    assert [h["title"] for h in only] == ["Casa 1"]
