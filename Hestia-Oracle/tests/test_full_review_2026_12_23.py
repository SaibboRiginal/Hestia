"""Regressions of the full review of 2026-12-23 (dossier docs/work/2026-12-23-full-review): each test is one fault."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core.agent_loop import ToolDefinition, run_agent_loop
from core.services import conversation_goal, external_agent
from core.services.context_builder import ContextBuilder
from core.services.memory_intent import same_fact
from core.services.memory_service import MemoryService

pytestmark = pytest.mark.unit


def _write_tool(name="calendar_add"):
    return ToolDefinition(name=name, description="add", parameters={"type": "object", "properties": {}},
                          handler=MagicMock(return_value=(True, {"ok": True})), writes=True)


def _loop(tool, *decisions):
    left = list(decisions)
    return run_agent_loop(user_message="add them", history_text="", preference_facts=[], tools=[tool],
                          ask_fn=lambda p: "Done.",
                          ask_tools_fn=lambda p, t: left.pop(0) if left else {"tool_call": None, "text": "Done."})


def _calls(*params):
    return {"tool_calls": [{"name": "calendar_add", "params": p} for p in params]}


def test_same_title_on_two_days_is_two_writes():
    tool = _write_tool()
    _loop(tool, _calls({"title": "Gym", "date": "2026-12-28"}, {"title": "Gym", "date": "2026-12-30"}),
          _calls({"title": "gym", "date": "2027-01-01"}))
    assert [c.kwargs["date"] for c in tool.handler.call_args_list] == ["2026-12-28", "2026-12-30", "2027-01-01"]


def test_the_very_same_write_still_runs_once():
    tool = _write_tool()
    same = {"title": "Weigh in", "date": "2026-12-28"}
    _loop(tool, _calls(same, {**same, "notes": "every week"}), _calls({"title": "weigh in"}))
    assert tool.handler.call_count == 1


# ── history compaction ───────────────────────────────────────────────────────
def _history(n, start=1):
    return [{"id": i, "role": "user" if i % 2 else "assistant", "content": f"m{i}",
             "timestamp": f"2026-03-05T10:{i % 60:02d}:00+00:00"} for i in range(start, start + n)]


def test_compaction_only_adds_a_summary_and_never_deletes():
    hub, scribe = MagicMock(), MagicMock()
    scribe.ask.return_value = "- he likes trains"
    assert ContextBuilder().run_background_compaction("s", _history(25), scribe, hub) is True
    hub.delete.assert_not_called()
    path, body = hub.post.call_args[0]
    assert path == "/chat/history/s/compact" and body["ids"] == list(range(1, 20))
    assert body["texts"] == ["[COMPACTED_MEMORY]\n- he likes trains"]


@pytest.mark.parametrize("answer", [RuntimeError("offline"), "", None])
def test_no_summary_no_change(answer):
    hub, scribe = MagicMock(), MagicMock()
    scribe.ask.side_effect = [answer]
    assert ContextBuilder().run_background_compaction("s", _history(25), scribe, hub) is False
    hub.post.assert_not_called()


def test_summary_stays_in_the_context_whatever_the_window():
    b = ContextBuilder(max_history_messages=4, max_history_chars=50)
    summary = {"id": 99, "role": "system", "content": "[COMPACTED_MEMORY]\n" + "x" * 200}
    text = b.compact_history([summary, *_history(12)], "s")
    assert "x" * 200 in text and "m12" in text and "m1\n" not in text


def test_march_is_march(monkeypatch):
    assert " Mar " in ContextBuilder.message_stamp("2026-03-05T10:00:00+00:00")


def test_manual_compaction_uses_the_same_path():
    from core.oracle_engine import OracleEngine
    eng = OracleEngine.__new__(OracleEngine)
    eng._context_builder, eng._hub, eng._agents = ContextBuilder(), MagicMock(), MagicMock()
    eng._policy_timeout = lambda *_: 5
    eng._agents.generic.ask.return_value = "- short"
    after = [{"id": 50, "role": "system", "content": "[COMPACTED_MEMORY]\n- short"}, *_history(6, 5)]
    eng._hub.get_history.side_effect = [_history(10), after]
    out = eng.compact_context("s")
    assert out["messages_before"] == 10 and out["messages_after"] == 7 and "error" not in out
    # the next step of the same turn: only the summary and the recent messages are left, no second LLM call
    eng._hub.get_history.side_effect = [after]
    assert "note" in eng.compact_context("s") and eng._agents.generic.ask.call_count == 1


# ── external brain ───────────────────────────────────────────────────────────
def test_external_brain_reads_the_notes_of_this_message(monkeypatch):
    runs = []

    class Fake:
        DEFAULT_MODEL = "m"

        @classmethod
        def available(cls):
            return True, "ok"

        @classmethod
        def run(cls, **kw):
            runs.append(kw)
            return {"text": "ok", "session_id": "ext-1", "usage": {}}
    monkeypatch.setitem(external_agent._ADAPTERS, "fake", Fake)
    monkeypatch.setattr(external_agent, "brain", lambda *_a: {"agent": "fake", "model": "m", "fallback": "internal"})
    external_agent._sessions.clear()
    external_agent._internal_at.clear()
    for text, notes in (("ciao", "NOW: 10:00"), ("e poi?", "NOW: 10:05")):
        external_agent.run_turn(session_id="rv", user_message=text, system_prompt="SYS", primer="H", tools=[],
                                turn_notes=notes)
    assert runs[0]["prompt"] == "H\n\nNOW: 10:00\n\nUSER: ciao"
    assert runs[1]["resume"] == "ext-1" and runs[1]["prompt"] == "NOW: 10:05\n\nUSER: e poi?"
    external_agent._sessions.clear()


def test_goal_is_read_again_after_a_failure():
    conversation_goal._cache.pop("gx", None)
    hub = MagicMock()
    row = {"data": {"id": "g1", "session_id": "gx", "text": "plan", "state": "active"}}
    hub.route_to_service.side_effect = [(False, "down"), (True, {"rows": [row]})]
    assert conversation_goal.active(hub, "gx") is None
    assert conversation_goal.active(hub, "gx")["text"] == "plan"
    conversation_goal._cache.pop("gx", None)


# ── memory ───────────────────────────────────────────────────────────────────
def test_changed_number_or_negation_is_a_new_fact():
    assert not same_fact("Va in palestra 4 volte a settimana la mattina", "Va in palestra 3 volte a settimana la mattina")
    assert not same_fact("L'utente non mangia carne rossa", "L'utente mangia carne rossa")
    assert same_fact("Va in palestra 3 volte a settimana", "Va in palestra 3 volte a settimana la mattina")


def test_the_memory_being_replaced_is_not_already_known():
    svc = MemoryService.__new__(MemoryService)
    svc._get_active_memory = MagicMock(return_value=[{"id": 8, "fact": "Lavora a Udine come sviluppatore software"}])
    svc._save_memory_fact = MagicMock(return_value=True)
    svc._route_archive = MagicMock(return_value={})
    out = svc._save_preferences([{"action": "ADD", "fact": "Lavora come sviluppatore software a Udine"},
                                 {"action": "DEPRECATE", "id": 8}], {8: {"fact": "x"}})
    assert [s["event"] for s in out] == ["memory.preference.added", "memory.preference.removed"]


def test_the_extractor_reads_the_conversation_in_order():
    svc = MemoryService.__new__(MemoryService)
    svc.context_builder = ContextBuilder()
    svc._get_active_memory = MagicMock(return_value=[])
    svc._api_get = MagicMock(side_effect=lambda ep, default=None: _history(3) if "history" in ep else ["general"])
    text = svc._build_conversation_context("s")[2]
    assert text.index("m1") < text.index("m2") < text.index("m3")


def test_mood_capture_hears_that_the_model_is_offline():
    svc = MemoryService.__new__(MemoryService)
    svc.scribe = MagicMock()
    svc.scribe.ask.side_effect = RuntimeError("offline")
    assert svc._ask("x") == "NONE"
    with pytest.raises(RuntimeError):
        svc.ask_scribe("x")


# ── engine helpers ───────────────────────────────────────────────────────────
def test_logs_query_returns_the_buffer_newest_first():
    from core.oracle_engine import OracleEngine
    rows = [{"level": "ERROR", "formatted": "one"}, {"level": "ERROR", "formatted": "two"}]
    buffer = MagicMock()
    buffer.query.return_value = rows
    with patch.dict("sys.modules", {"main": SimpleNamespace(log_buffer=buffer)}):
        out = OracleEngine.query_logs(MagicMock(), level="ERROR", contains="o", limit=5)
    assert out == ["two", "one"]
    assert buffer.query.call_args.kwargs["level"] == "ERROR"


@pytest.mark.parametrize("text,value", [("250.000 €", 250000), ("1.200,50", 1200.5), ("1,250.50", 1250.5),
                                        ("150k", 150000), ("80,5", 80.5), ("trattabile", None)])
def test_prices_are_read_as_written(text, value):
    from core.oracle_engine import _parse_numeric_like
    assert _parse_numeric_like(text) == value


def test_the_chosen_brain_writes_the_answer():
    from core.oracle_engine import OracleEngine
    eng = OracleEngine.__new__(OracleEngine)
    eng._agents, chosen = MagicMock(), MagicMock()
    chosen.ask.return_value = "from the chosen one"
    assert eng._ask_analyst("p", agent=chosen) == "from the chosen one"
    eng._agents.generic.ask.assert_not_called()


# ── gateway of the modules and providers ─────────────────────────────────────
def test_pictures_reach_a_local_model_through_the_gateway():
    from core.services.llm_gateway import _ollama_messages
    rows = _ollama_messages([{"role": "user", "content": [
        {"type": "text", "text": "what is it"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}]}])
    assert rows == [{"role": "user", "content": "what is it", "images": ["QUJD"]}]


def test_gateway_calls_wait_in_line_and_stop_when_the_caller_gave_up():
    from core.services import llm_bus, llm_gateway
    with patch.object(llm_gateway.llm_chains, "_in_line", side_effect=llm_bus.Expired("late")) as line, \
            patch.object(llm_gateway.llm_chains, "usecase_config", return_value={"chain": "local", "mode": "follow"}), \
            patch.object(llm_gateway, "_chat_steps", return_value=[(0, {"provider": "ollama", "model": "m"})]), \
            pytest.raises(llm_gateway.LLMGatewayError) as err:
        llm_gateway.chat({"messages": [{"role": "user", "content": "hi"}]})
    assert line.called and err.value.status_code == 504


def test_llama_server_has_an_openai_address():
    from core.services import llm_gateway
    with patch.object(llm_gateway.llm_providers, "type_of", return_value="llamacpp"), \
            patch.object(llm_gateway.llm_providers, "url", return_value="http://pc:8080/v1/"):
        assert llm_gateway._openai_base("pc") == "http://pc:8080/v1"


def test_cloud_services_never_get_the_local_only_fields():
    from agents.providers.openai_compat import OpenAICompatProvider
    from core.services import llm_providers
    prov = OpenAICompatProvider({"name": "groq", "base_url": "https://api.groq.com/openai/v1", "cache_prompt": True})
    with patch.object(llm_providers, "get", return_value={"type": "openai"}), \
            patch.object(llm_providers, "is_local", return_value=False):
        assert set(prov._body("m", [], False)) == {"model", "messages"}
    with patch.object(llm_providers, "get", return_value={"type": "openai"}), \
            patch.object(llm_providers, "is_local", return_value=True):
        assert prov._body("m", [], False)["cache_prompt"] is True


@pytest.mark.unit
def test_the_title_of_a_notice_is_in_the_owners_language(monkeypatch):
    import json as _json

    from core.services import stream_emitter
    monkeypatch.setattr(stream_emitter, "tr", lambda text, *a: f"it:{text}")
    packet = _json.loads(stream_emitter.emit_notice("memory.saved", detail="x"))
    assert packet["title"] == "it:Remembered"
    assert _json.loads(stream_emitter.emit_notice("info", title="Già pronto"))["title"] == "Già pronto"


@pytest.mark.unit
def test_every_notice_title_has_its_translation():
    import json as _json
    from pathlib import Path

    from core.services.stream_emitter import NOTICE_KINDS
    import hestia_common
    messages = _json.loads((Path(hestia_common.__file__).parent / "locales/it/messages.json").read_text(encoding="utf-8"))
    assert [t for *_, t in NOTICE_KINDS.values() if t not in messages] == []
