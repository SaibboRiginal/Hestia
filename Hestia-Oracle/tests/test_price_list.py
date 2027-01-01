"""«What it would have cost elsewhere»: the same tokens at the prices of the pay-per-use services (dossier 2027-01-01-models-and-voice)."""
from datetime import datetime, timedelta, timezone

import pytest

from core.services import llm_usage, oracle_settings, price_list

pytestmark = pytest.mark.unit
NOW = datetime(2027, 1, 3, 12, tzinfo=timezone.utc)


def _row(day, client, inp, cached, out, kind="subscription", cost=0.0):
    return {"day": day, "client": client, "cost_kind": kind, "input_tokens": inp, "cached_tokens": cached, "output_tokens": out, "cost_usd": cost,
            "first_at": f"{day}T12:00:00+00:00"}


def test_the_compared_models_are_all_in_the_list():
    for service, models in price_list.COMPARED.items():
        assert all(price_list.rates(service, m) for m in models)
    for _, page, models in price_list.SERVICES.values():
        assert page.startswith("https://") and all(c <= i <= o for _, _, i, c, o in models)


@pytest.mark.parametrize("model,known", [("gemini-3.8-flash-preview", True), ("models/gemini-3.8-flash", True), ("claude-haiku-4-5-20251001", True),
                                         ("gemini-3.8-flash-image", False), ("claude-sonnet-5-9", False), ("qwen3:14b", False)])
def test_a_price_is_given_only_to_the_model_it_belongs_to(model, known):
    assert (price_list.rates("x", model) is not None) is known


def test_conversations_and_background_apart_by_day_and_for_a_month():
    rows = [_row("2027-01-01", "webui", 1_000_000, 400_000, 100_000), _row("2027-01-02", None, 2_000_000, 0, 0, "api", 0.5)]
    out = price_list.elsewhere(rows, 7, NOW)
    sonnet = next(r for r in out["rows"] if r["id"] == "claude/claude-sonnet-5-6")
    assert sonnet["chat"] == pytest.approx(0.6 * 2 + 0.4 * 0.1 + 1.0) and sonnet["own"] == pytest.approx(4.0)
    assert out["span"] == 2.0 and sonnet["month"] == pytest.approx(sonnet["total"] * 15, abs=0.01)      # two days of use, not seven
    assert out["days"] == ["2027-01-01", "2027-01-02"] and sonnet["days"][1] == {"chat": 0, "own": 4.0}
    assert out["paid"] == 0.5 and [r["total"] for r in out["rows"]] == sorted(r["total"] for r in out["rows"])


def test_no_use_costs_nothing():
    out = price_list.elsewhere([], 1, NOW)
    assert out["days"] == [] and {r["total"] for r in out["rows"]} == {0}


def test_the_owner_corrects_a_price_and_a_call_without_cost_gets_one(monkeypatch):
    monkeypatch.setenv("ORACLE_KEY_GEMINI", "k")
    monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.PRICING_KEY, {})
    assert llm_usage.price("gemini", "gemini-3.8-flash", 1_000_000, 0, 0) == (1.5, "api")
    monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.PRICING_KEY, {"gemini-3.8-flash": {"in": 3, "out": 1}})
    assert llm_usage.price("gemini", "gemini-3.8-flash", 1_000_000, 0, 0) == (3.0, "api")
