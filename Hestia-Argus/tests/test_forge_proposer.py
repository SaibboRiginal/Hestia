"""Recurring errors and recurring fallbacks become fix proposals with a title the owner can read
(dossier docs/work/2026-11-18-real-test-problems F)."""
from __future__ import annotations

import time

import pytest

from core import argus_settings as cfg
from core import forge_proposer as fp

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _settings(monkeypatch, request):
    values = {cfg.FORGE_ENABLED: True, cfg.FORGE_THRESHOLD: 2, cfg.FORGE_WINDOW: 3600, cfg.FORGE_COOLDOWN: 0}
    monkeypatch.setattr(cfg, "get_bool", lambda key: bool(values[key]))
    monkeypatch.setattr(cfg, "get_int", lambda key, default=0: int(values[key]))
    monkeypatch.setattr(fp, "_started_at", 0.0)
    if "cooldown" in request.node.name or "one_proposal" in request.node.name:
        monkeypatch.setattr(fp, "FALLBACK_SPAN", 0.0)        # these look at the pauses only
    monkeypatch.setattr(fp, "_pause_writer", None)
    for store in (fp._hits, fp._proposed_at, fp._samples, fp._first_seen, fp._kinds):
        store.clear()


def test_a_fallback_line_is_watched_a_plain_warning_is_not():
    assert fp.kind_of("ERROR", "boom") == "error"
    assert fp.kind_of("WARNING", "[🔄] event=llm_list_models_failed provider=gemini fallback=curated") == "fallback"
    assert fp.kind_of("WARNING", "event=slow_answer ms=9000") == ""


def test_recurring_fallback_is_proposed_with_origin(monkeypatch):
    line = "[🔄] event=llm_list_models_failed provider=gemini error='timeout 8s' fallback=curated"
    assert fp.observe("oracle", "WARNING", line) is None
    sig = fp.observe("oracle", "WARNING", line.replace("8s", "9s"), at=time.time() + fp.FALLBACK_SPAN)
    assert sig
    sent: dict = {}

    class _Resp:
        ok = True

        def json(self):
            return {"status_code": 200}

    def post(url, json, timeout):
        sent.update(json["body"])
        return _Resp()
    monkeypatch.setattr(fp.requests, "post", post)
    from core import oracle_client
    monkeypatch.setattr(oracle_client, "analyze", lambda prompt, voice=False: "Google models list keeps timing out")
    assert fp.propose("http://hub/api", "oracle", sig)
    assert sent["title"] == "Google models list keeps timing out"
    assert "fallback path" in sent["request"]
    assert sent["origin"]["kind"] == "recurring_fallback" and sent["origin"]["count"] == 2
    assert sent["origin"]["first_seen"] and sent["origin"]["line"].startswith("[🔄]")


def test_title_falls_back_to_a_plain_sentence(monkeypatch):
    from core import oracle_client
    monkeypatch.setattr(oracle_client, "analyze", lambda prompt, voice=False: "")
    text = fp.title_for("oracle", "error", "Traceback ...\nKeyError: 'x'")
    assert "«" in text and "oracle" not in text.lower()


def test_one_proposal_per_service_and_kind_per_cooldown(monkeypatch):
    """2026-11-28 real test: three different backup-path lines of the assistant became three tasks at the same minute.
    Within the cooldown a service gets one proposal per kind; another kind or another service still gets its own."""
    monkeypatch.setattr(cfg, "get_int", lambda key, default=0: {cfg.FORGE_THRESHOLD: 1, cfg.FORGE_WINDOW: 3600,
                                                                cfg.FORGE_COOLDOWN: 3600}[key])
    assert fp.observe("oracle", "WARNING", "[🔄] event=chain_step_failed step=cloud")
    assert fp.observe("oracle", "WARNING", "[🔄] event=embedding_fallback provider=local") is None
    assert fp.observe("oracle", "ERROR", "KeyError: x")
    assert fp.observe("iris", "WARNING", "[🔄] event=gmail_fallback")


def test_the_same_event_in_many_services_is_one_proposal(monkeypatch):
    """2026-12-22: the settings service was late at a start and 17 services wrote the same line: 17 tasks for one cause."""
    monkeypatch.setattr(cfg, "get_int", lambda key, default=0: {cfg.FORGE_THRESHOLD: 1, cfg.FORGE_WINDOW: 3600,
                                                                cfg.FORGE_COOLDOWN: 3600}[key])
    line = "[🔄] event=settings_register_failed owner={} error=503 fallback=defaults"
    assert fp.observe("scout", "WARNING", line.format("scout"))
    assert fp.observe("hera", "WARNING", line.format("hera")) is None
    assert fp.observe("kairos", "WARNING", "[🔄] event=another_thing")


def test_the_title_is_not_written_as_the_assistant(monkeypatch):
    """«What's your name again?» came out as a task title: the persona does not write them."""
    from core import oracle_client
    asked = {}
    monkeypatch.setattr(oracle_client, "analyze", lambda prompt, context="", voice=False: asked.update(voice=voice, prompt=prompt) or "")
    fp.title_for("oracle", "error", "KeyError: 'x'")
    assert asked["voice"] is False and "Write in" in asked["prompt"]


def test_a_start_is_not_a_fault():
    """2026-12-23: at every start of Docker the modules wrote their backup path because the others were not ready, and
    each start became new development tasks (24 on the owner's computer, each one a paid model run)."""
    boot = time.time()
    line = "[🔄] event=settings_register_failed owner=scout error=503 fallback=defaults"
    fp.mark_started(boot)
    for second in (5, 20, 60, 120, 299):
        assert fp.observe("scout", "WARNING", line, at=boot + second) is None
        assert fp.observe("scout", "ERROR", "ConnectionError: hub", at=boot + second) is None
    assert not fp._hits
    # after the start: a hiccup of a minute is not «recurring», the same line for ten minutes is
    assert [fp.observe("scout", "WARNING", line, at=boot + 1000 + s) for s in (0, 20, 40)] == [None] * 3
    assert fp.observe("scout", "WARNING", line, at=boot + 1000 + fp.FALLBACK_SPAN)


def test_the_pause_survives_a_restart(monkeypatch):
    monkeypatch.setattr(cfg, "get_int", lambda key, default=0: {cfg.FORGE_THRESHOLD: 1, cfg.FORGE_WINDOW: 3600,
                                                                cfg.FORGE_COOLDOWN: 3600}[key])
    rows: dict = {}

    def route(service, path, method="GET", body=None, query=None, **kw):
        if method == "PUT":
            rows.update({r["id"]: r for r in body["rows"]})
            return True, {}
        assert query["kind"] == "forge_pause"
        return True, {"rows": list(rows.values())}

    class _Resp:
        ok = True

        def json(self):
            return {"status_code": 200}
    monkeypatch.setattr(fp.requests, "post", lambda *a, **k: _Resp())
    monkeypatch.setattr(fp, "title_for", lambda *a: "Something keeps going wrong")
    assert fp.load_pauses(route)
    sig = fp.observe("oracle", "ERROR", "KeyError: x")
    assert sig and fp.propose("http://hub/api", "oracle", sig) and len(rows) == 2
    fp._proposed_at.clear()
    assert fp.load_pauses(route)                 # restarted
    assert fp.observe("oracle", "ERROR", "KeyError: x") is None
    assert not fp.load_pauses(lambda *a, **k: (False, "not ready"))
