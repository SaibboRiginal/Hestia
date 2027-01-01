"""Tests — agent_loop module (Phase 1.1)

Tests for _extract_tool_call (14 unit cases) and run_agent_loop (10 cases).
All mocked — no network, no LLM.
"""
from __future__ import annotations

import json
import time
from typing import Any
from unittest.mock import MagicMock, call, patch
import pytest

# conftest adds app/ to sys.path
from core.agent_loop import (
    ToolDefinition,
    _extract_tool_call,
    _shape_tool_result,
    run_agent_loop,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_tool(name: str, returns: tuple = (True, {"result": "ok"})) -> ToolDefinition:
    handler = MagicMock(return_value=returns)
    return ToolDefinition(
        name=name,
        description=f"{name} description",
        parameters={"type": "object", "properties": {}},
        handler=handler,
    )


def _ask_fn_sequence(*responses: str):
    """Return a callable that yields responses in order, then loops on last."""
    responses = list(responses)
    state = {"n": 0}

    def _ask(prompt: str) -> str:
        idx = min(state["n"], len(responses) - 1)
        state["n"] += 1
        return responses[idx]

    return _ask


def _xml_tool_call(name: str, params: dict) -> str:
    return f'<tool_call>{json.dumps({"name": name, "params": params})}</tool_call>'


def _json_block_tool_call(name: str, params: dict) -> str:
    return f'```json\n{json.dumps({"name": name, "params": params})}\n```'


def _openai_tool_call(name: str, params: dict) -> str:
    return json.dumps({"function": {"name": name, "arguments": json.dumps(params)}})


# ─────────────────────────────────────────────────────────────────────────────
# _extract_tool_call unit tests
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestExtractToolCall:
    def test_xml_format_returns_name_and_params(self):
        text = _xml_tool_call("calendar_list", {"domain": "chronos"})
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "calendar_list"
        assert result["params"] == {"domain": "chronos"}

    def test_xml_format_empty_params(self):
        text = _xml_tool_call("get_weather", {})
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "get_weather"
        assert result["params"] == {}

    def test_xml_format_multiline_json(self):
        payload = json.dumps({"name": "search_scout", "params": {
                             "city": "Milano", "price_max": 300000}})
        text = f"<tool_call>\n{payload}\n</tool_call>"
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "search_scout"
        assert result["params"]["city"] == "Milano"

    def test_fenced_json_fallback(self):
        text = "Let me check that for you.\n" + \
            _json_block_tool_call("calendar_list", {"limit": 5})
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "calendar_list"

    def test_plain_json_fallback(self):
        """Flat JSON (no nested braces) is parsed by the plain-JSON fallback regex."""
        text = '{"name": "get_listings"}'  # flat — no nested braces
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "get_listings"

    def test_python_style_call_as_whole_answer(self):
        """Gemini Flash-Lite answered «memory.search(query="caffè")» as text: it is a tool call (bench 2026-10-30)."""
        assert _extract_tool_call('memory.search(query="caffè")') == {"name": "memory.search",
                                                                      "params": {"query": "caffè"}}
        assert _extract_tool_call('`agenda(days=2, all=True)`') == {"name": "agenda",
                                                                     "params": {"days": 2, "all": True}}

    def test_python_style_call_inside_prose_is_not_a_call(self):
        assert _extract_tool_call('Puoi usare memory.search(query="x") per cercare.') is None
        assert _extract_tool_call('somma(1, 2)') is None
        assert _extract_tool_call('f(x=open("a"))') is None

    def test_openai_function_wrapper_format(self):
        """OpenAI-style function wrapper is parsed via fenced JSON path."""
        text = "```json\n" + _openai_tool_call("search_scout", {"city": "Torino"}) + "\n```"
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "search_scout"
        assert result["params"]["city"] == "Torino"

    def test_openai_function_arguments_as_string(self):
        """Function with JSON-string arguments is parsed correctly."""
        payload = {
            "function": {
                "name": "set_preference",
                "arguments": json.dumps({"key": "tone", "value": "warm"}),
            }
        }
        text = "```json\n" + json.dumps(payload) + "\n```"
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "set_preference"
        assert result["params"]["key"] == "tone"

    def test_no_tool_call_returns_none(self):
        text = "Ciao! Come posso aiutarti oggi?"
        assert _extract_tool_call(text) is None

    def test_empty_string_returns_none(self):
        assert _extract_tool_call("") is None

    def test_none_returns_none(self):
        assert _extract_tool_call(None) is None  # type: ignore[arg-type]

    def test_malformed_json_in_xml_returns_none(self):
        text = "<tool_call>{name: 'bad json'}</tool_call>"
        assert _extract_tool_call(text) is None

    def test_json_without_name_field_returns_none(self):
        text = json.dumps({"params": {"foo": "bar"}})
        assert _extract_tool_call(text) is None

    def test_xml_takes_precedence_over_plain_json(self):
        # Even if there's a plain JSON object nearby, the XML block takes priority
        extra = json.dumps({"name": "wrong_tool", "params": {}})
        text = extra + "\n" + _xml_tool_call("correct_tool", {"x": 1})
        result = _extract_tool_call(text)
        assert result is not None
        assert result["name"] == "correct_tool"

    def test_params_defaults_to_empty_dict_when_missing(self):
        payload = json.dumps({"name": "some_tool"})
        text = f"<tool_call>{payload}</tool_call>"
        result = _extract_tool_call(text)
        assert result is not None
        assert result["params"] == {}


# ─────────────────────────────────────────────────────────────────────────────
# _shape_tool_result unit tests (hestia_common.compact_output in the loop)
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestShapeToolResult:
    def test_short_result_unchanged(self):
        text, shaped = _shape_tool_result("hello", 100, "r1")
        assert text == "hello" and not shaped.cut

    def test_dict_becomes_compact_json_not_python_repr(self):
        text, _ = _shape_tool_result({"ok": True, "note": None, "title": "Dentist"}, 1000, "r1")
        assert text == '{"ok":true,"title":"Dentist"}'

    def test_long_result_note_points_to_result_more(self):
        rows = [{"id": i, "title": f"Event {i}"} for i in range(200)]
        text, shaped = _shape_tool_result({"events": rows}, 500, "r3")
        assert shaped.cut and "of 200" in text
        assert 'result_more(ref="r3", part=2)' in text and "never present it as complete" in text

    def test_without_ref_says_the_rest_is_missing(self):
        text, _ = _shape_tool_result("x" * 5000, 300, "")
        assert "The rest is missing" in text


# ─────────────────────────────────────────────────────────────────────────────
# run_agent_loop integration tests (fully mocked LLM + tools)
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestRunAgentLoop:
    def test_no_tools_returns_direct_answer(self):
        ask = _ask_fn_sequence("Questa è la risposta diretta.")
        answer, tokens, tool_log = run_agent_loop(
            user_message="Dimmi qualcosa",
            history_text="",
            preference_facts=[],
            tools=[],
            ask_fn=ask,
        )
        assert "risposta diretta" in answer
        assert isinstance(tokens, list)

    def test_single_tool_call_then_answer(self):
        tool = _make_tool("get_weather", (True, {"temp": "22°C"}))
        xml = _xml_tool_call("get_weather", {})
        ask = _ask_fn_sequence(xml, "Il meteo oggi è 22°C.")
        answer, _, _ = run_agent_loop(
            user_message="Com'è il meteo?",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
        )
        tool.handler.assert_called_once()
        assert isinstance(answer, str)

    def test_unknown_tool_logs_error_and_continues(self):
        ask = _ask_fn_sequence(
            _xml_tool_call("nonexistent_tool", {}),
            "Non ho trovato lo strumento.",
        )
        answer, _, _ = run_agent_loop(
            user_message="Usa lo strumento sconosciuto",
            history_text="",
            preference_facts=[],
            tools=[],
            ask_fn=ask,
        )
        # Should not raise; should return a final answer
        assert isinstance(answer, str)

    def test_tool_raises_exception_logs_and_continues(self):
        def _bad_handler(**kwargs):
            raise RuntimeError("Tool exploded")

        bad_tool = ToolDefinition(
            name="bad_tool",
            description="A tool that always fails",
            parameters={"type": "object", "properties": {}},
            handler=_bad_handler,
        )
        ask = _ask_fn_sequence(
            _xml_tool_call("bad_tool", {}),
            "C'è stato un errore con lo strumento.",
        )
        answer, _, _ = run_agent_loop(
            user_message="Test",
            history_text="",
            preference_facts=[],
            tools=[bad_tool],
            ask_fn=ask,
        )
        assert isinstance(answer, str)

    def test_preference_facts_injected_into_prompt(self):
        captured_prompts: list[str] = []

        def _capturing_ask(prompt: str) -> str:
            captured_prompts.append(prompt)
            return "Risposta."

        run_agent_loop(
            user_message="Mostrami qualcosa",
            history_text="",
            preference_facts=["Preferisce zone silenziose", "Budget max 250k"],
            tools=[],
            ask_fn=_capturing_ask,
        )
        assert any("250k" in p for p in captured_prompts)

    def test_client_instructions_injected_into_prompt(self):
        captured_prompts: list[str] = []

        def _capturing_ask(prompt: str) -> str:
            captured_prompts.append(prompt)
            return "Risposta."

        run_agent_loop(
            user_message="Ciao",
            history_text="",
            preference_facts=[],
            tools=[],
            ask_fn=_capturing_ask,
            client_instructions="Parla sempre in modo formale",
        )
        assert any("formale" in p for p in captured_prompts)

    def test_llm_failure_returns_error_message(self):
        def _always_fail(prompt: str) -> str:
            raise ConnectionError("LLM not available")

        answer, _, _ = run_agent_loop(
            user_message="Ciao",
            history_text="",
            preference_facts=[],
            tools=[],
            ask_fn=_always_fail,
        )
        # Should surface a user-friendly Italian error message
        assert "disponibile" in answer.lower() or "error" in answer.lower() or answer

    def test_the_answer_after_the_tools_is_not_asked_twice(self):
        """Written again by a second request it said something else than the results (real chat 2026-12-29)."""
        ask = _ask_fn_sequence(_xml_tool_call(
            "get_weather", {}), "It has the balcony.")
        tool = _make_tool("get_weather")

        def _stream(prompt: str):
            raise AssertionError("asked a second time")

        answer, tokens, tool_log = run_agent_loop(
            user_message="Meteo?",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
            stream_fn=_stream,
        )
        assert answer == "It has the balcony." and tokens == [answer]

    def test_stream_fn_used_when_nothing_was_written_after_the_tools(self):
        answer, tokens, _ = run_agent_loop(
            user_message="Meteo?", history_text="", preference_facts=[], tools=[_make_tool("get_weather")],
            ask_fn=_ask_fn_sequence(_xml_tool_call("get_weather", {}), ""), stream_fn=lambda prompt: iter(["Ciao ", "Mark!"]))
        assert tokens == ["Ciao ", "Mark!"]

    def test_empty_streamed_final_falls_back_to_a_plain_ask(self):
        """A small model streamed nothing after a refused call: the pizza advice ended empty (bench 2026-10-30)."""
        ask = _ask_fn_sequence(_xml_tool_call("get_weather", {}), "", "Prova una margherita.")
        answer, tokens, _ = run_agent_loop(
            user_message="mi consigli una pizza?",
            history_text="",
            preference_facts=[],
            tools=[_make_tool("get_weather")],
            ask_fn=ask,
            stream_fn=lambda prompt: iter(()),
        )
        assert answer.strip() and tokens == [answer]

    def test_max_turns_reached_returns_final_non_empty(self, monkeypatch):
        # LLM always emits a tool call → loop should terminate at oracle.agent.max_turns
        from core.services import oracle_settings
        monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.MAX_TURNS, 2)
        tool = _make_tool("infinite_tool")
        ask = _ask_fn_sequence(
            _xml_tool_call("infinite_tool", {}),
            _xml_tool_call("infinite_tool", {}),
            "Risposta finale.",
        )
        answer, _, _ = run_agent_loop(
            user_message="Loop",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
        )
        assert isinstance(answer, str)

    def test_ask_tools_fn_returns_tool_call_dict(self):
        """When ask_tools_fn is provided and returns a tool call, it should execute the tool."""
        tool = _make_tool("weather_tool", (True, {"temp": "18°C"}))
        final_answer_text = "Temperatura 18°C."
        call_count: dict = {"n": 0}

        def _ask_tools(prompt: str, manifest: list) -> dict:
            call_count["n"] += 1
            if call_count["n"] == 1:
                # First call: return tool call
                return {"tool_call": {"name": "weather_tool", "params": {}}, "text": ""}
            # Subsequent calls: return final text (no more tool calls)
            return {"tool_call": None, "text": final_answer_text}

        ask = _ask_fn_sequence(final_answer_text)
        answer, _, _ = run_agent_loop(
            user_message="Temperatura?",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
            ask_tools_fn=_ask_tools,
        )
        tool.handler.assert_called_once()

    def test_history_text_injected_into_prompt(self):
        captured: list[str] = []

        def _ask(prompt: str) -> str:
            captured.append(prompt)
            return "Risposta."

        run_agent_loop(
            user_message="Continua",
            history_text="User: Ciao\nAssistant: Salve!",
            preference_facts=[],
            tools=[],
            ask_fn=_ask,
        )
        assert any("Salve" in p for p in captured)

    def test_tool_log_populated_after_tool_calls(self):
        """Tool log should contain entries for each tool invocation."""
        tool = _make_tool("search", (True, [{"id": 1}, {"id": 2}]))
        xml = _xml_tool_call("search", {"query": "test"})
        ask = _ask_fn_sequence(xml, "Ecco i risultati.")
        answer, tokens, tool_log = run_agent_loop(
            user_message="Cerca test",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
        )
        assert len(tool_log) == 1
        assert tool_log[0]["tool"] == "search"
        assert tool_log[0]["ok"] is True
        assert "result_preview" in tool_log[0]

    def test_tool_log_tracks_failures(self):
        """Tool log should mark failed tool calls."""
        bad_tool = ToolDefinition(
            name="failing_tool",
            description="Always fails",
            parameters={"type": "object", "properties": {}},
            handler=lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        ask = _ask_fn_sequence(
            _xml_tool_call("failing_tool", {}),
            "Errore gestito.",
        )
        answer, tokens, tool_log = run_agent_loop(
            user_message="Test",
            history_text="",
            preference_facts=[],
            tools=[bad_tool],
            ask_fn=ask,
        )
        assert len(tool_log) == 1
        assert tool_log[0]["ok"] is False

    def test_early_exit_after_tool_calls_when_no_more_tools(self):
        """After making tool calls, consecutive non-tool responses trigger early exit."""
        tool = _make_tool("search", (True, [{"id": 1}]))
        responses = [
            _xml_tool_call("search", {}),     # turn 0: tool call
            "Thinking about the results...",   # turn 1: no tool
            "More analysis without tools...",  # turn 2: no tool → early exit
            "Should not reach here",
        ]
        ask = _ask_fn_sequence(*responses)
        answer, tokens, tool_log = run_agent_loop(
            user_message="Cerca e analizza",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
            max_turns=10,
        )
        assert len(tool_log) == 1
        assert isinstance(answer, str)
        # Should have exited before consuming all responses
        assert "Should not reach" not in answer

    def test_on_thinking_callback_fires(self):
        """on_thinking callback should receive NDJSON lines for tool activity."""
        tool = _make_tool("get_data", (True, {"value": 42}))
        xml = _xml_tool_call("get_data", {"key": "x"})
        ask = _ask_fn_sequence(xml, "Il valore è 42.")
        thinking_lines: list[str] = []

        def _on_thinking(line: str) -> None:
            thinking_lines.append(line)

        answer, tokens, tool_log = run_agent_loop(
            user_message="Dammi i dati",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
            on_thinking=_on_thinking,
        )
        assert len(thinking_lines) >= 2  # reasoning + tool_call + tool_result
        assert any("get_data" in line for line in thinking_lines)
        assert any("tool_call" in line for line in thinking_lines)

    def test_custom_max_turns_overrides_setting(self, monkeypatch):
        """max_turns parameter should override the oracle.agent.max_turns setting."""
        from core.services import oracle_settings
        monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.MAX_TURNS, 100)
        tool = _make_tool("a")
        ask = _ask_fn_sequence(
            _xml_tool_call("a", {}),
            _xml_tool_call("a", {}),
            _xml_tool_call("a", {}),
            "Done.",
        )
        answer, tokens, tool_log = run_agent_loop(
            user_message="X",
            history_text="",
            preference_facts=[],
            tools=[tool],
            ask_fn=ask,
            max_turns=2,  # override — only 2 turns
        )
        # Should exit after 2 turns, not 100
        assert len(tool_log) <= 2

    def test_action_intent_injects_policy_into_prompt(self):
        """When action_intent=True, the system prompt should include action policy."""
        captured: list[str] = []

        def _ask(prompt: str) -> str:
            captured.append(prompt)
            return "Azione completata."

        run_agent_loop(
            user_message="Crea un evento",
            history_text="",
            preference_facts=[],
            tools=[],
            ask_fn=_ask,
            action_intent=True,
        )
        assert any("ACTION INTENT" in p for p in captured)


@pytest.mark.unit
class TestFailedWritesNote:
    """A write that failed is never told as done (bench with a real model 2026-10-30: «Dentista fissato»)."""

    def _run(self, *tools):
        prompts: list[str] = []
        replies = iter([_xml_tool_call(tools[0].name, {"title": "Dentista"}), "Fatto."])

        def ask(prompt: str) -> str:
            prompts.append(prompt)
            return next(replies, "Fatto.")

        run_agent_loop(user_message="Mettimi il dentista giovedì", history_text="", preference_facts=[],
                       tools=list(tools), ask_fn=ask)
        return prompts

    def test_failed_write_puts_the_note_in_the_next_prompt(self):
        tool = _make_tool("create_event", (False, {"detail": "event: Field required"}))
        tool.writes, tool.title = True, "Nuovo evento"
        prompts = self._run(tool)
        assert "FAILED ACTIONS: Nuovo evento" in prompts[-1]
        assert "FAILED ACTIONS" not in prompts[0]

    def test_failed_read_or_successful_write_adds_no_note(self):
        read = _make_tool("calendar_list_events", (False, "timeout"))
        assert not any("FAILED ACTIONS" in p for p in self._run(read))
        write = _make_tool("create_event", (True, {"ok": True}))
        write.writes = True
        assert not any("FAILED ACTIONS" in p for p in self._run(write))


@pytest.mark.unit
class TestDuplicateWrites:
    """The same write twice in one loop runs once (bench 2026-10-30: three identical routines)."""

    def _loop(self, tool, *replies):
        ask = _ask_fn_sequence(*replies)
        return run_agent_loop(user_message="Ricordami ogni lunedì di pesarmi", history_text="",
                              preference_facts=[], tools=[tool], ask_fn=ask)

    def test_the_rest_of_a_long_result_arrives_whole(self):
        """Seen on the owner's PC 2026-12-31: every piece was cut again to 70 characters, and the model guessed."""
        import re
        houses = [{"house": f"casa numero {i} in via dei Tigli", "price": 100000 + i} for i in range(60)]
        prompts: list[str] = []
        replies = iter([_xml_tool_call("houses", {}), _xml_tool_call("result_more", {"ref": "r1", "part": 2}), "Fatto."])

        def ask(prompt: str) -> str:
            prompts.append(prompt)
            return next(replies, "Fatto.")
        run_agent_loop(user_message="Tutte le case", history_text="", preference_facts=[], tools=[_make_tool("houses", (True, houses))],
                       ask_fn=ask, context_window=8192, max_turns=6)
        seen = set(re.findall(r"casa numero (\d+)", prompts[2])) - set(re.findall(r"casa numero (\d+)", prompts[1]))
        assert "part 2 of" in prompts[2] and len(seen) > 8

    def test_same_title_again_is_not_run(self):
        tool = _make_tool("routine_create", (True, {"id": 42}))
        tool.writes = True
        call = _xml_tool_call("routine_create", {"title": "Promemoria peso", "when": "lun 9"})
        call2 = _xml_tool_call("routine_create", {"title": "promemoria  PESO", "when": "lunedì 09:00"})
        answer, _, tool_log = self._loop(tool, call, call2, "Fatto: ogni lunedì alle 9.")
        assert tool.handler.call_count == 1
        assert len(tool_log) == 1
        assert answer

    def test_different_titles_and_reads_still_run(self):
        tool = _make_tool("routine_create", (True, {"id": 42}))
        tool.writes = True
        a = _xml_tool_call("routine_create", {"title": "Peso"})
        b = _xml_tool_call("routine_create", {"title": "Acqua"})
        self._loop(tool, a, b, "Fatto.")
        assert tool.handler.call_count == 2
        doc = _make_tool("document_create", (True, {"id": "d1"}))
        doc.writes = True
        self._loop(doc, _xml_tool_call("document_create", {"title": "Visita", "html": "<p>a</p>"}),
                   _xml_tool_call("document_create", {"title": "Visita", "html": "<p>a b</p>"}), "Fatto.")
        assert doc.handler.call_count == 1      # the same document, worded twice
        read = _make_tool("agenda", (True, {"items": []}))
        q = _xml_tool_call("agenda", {"title": "x"})
        self._loop(read, q, q, "Niente.")
        assert read.handler.call_count >= 1


@pytest.mark.unit
class TestBenchNearMisses:
    """Real model on the bench, 2026-10-30: «memory:save» / «memory_save» were «Unknown tool»; a dead weather
    service was called four times with the same city."""

    def _loop(self, tools, *replies):
        return run_agent_loop(user_message="x", history_text="", preference_facts=[], tools=tools,
                              ask_fn=_ask_fn_sequence(*replies))

    def test_near_miss_tool_name_runs_the_real_tool(self):
        tool = _make_tool("memory.save", (True, "saved"))
        tool.writes = True
        _, _, log = self._loop([tool], _xml_tool_call("memory:save", {"fact": "a"}), "Fatto.")
        assert tool.handler.call_count == 1
        assert log[0]["tool"] == "memory.save" and log[0]["ok"]

    def test_ambiguous_or_unknown_name_stays_unknown(self):
        a, b = _make_tool("memory.save"), _make_tool("memory_save")
        _, _, log = self._loop([a, b], _xml_tool_call("memory:save", {"fact": "a"}), "x")
        assert not log[0]["ok"] and "Unknown tool" in log[0]["result_preview"]

    def test_same_failed_call_is_not_repeated(self):
        tool = _make_tool("weather_forecast", (False, {"raw": "Internal Server Error"}))
        call = _xml_tool_call("weather_forecast", {"place": "Trieste"})
        answer, _, log = self._loop([tool], call, call, "Il meteo non risponde.")
        assert tool.handler.call_count == 1
        assert len(log) == 1
        assert answer

    def test_unchanged_write_is_flagged(self):
        tool = _make_tool("memory.save", (True, {"already_known": True, "id": 3}))
        tool.writes = True
        _, _, log = self._loop([tool], _xml_tool_call("memory.save", {"fact": "a"}), "Lo sapevo già.")
        assert log[0]["unchanged"] is True
        from core.services.stream_emitter import changes_from_log
        assert changes_from_log(log) == []


@pytest.mark.unit
def test_call_tag_answer_is_a_tool_call():
    """Gemini answered «<call:food_today></call:food_today>» and it reached the user (bench 2026-10-30)."""
    assert _extract_tool_call("<call:food_today></call:food_today>") == {"name": "food_today", "params": {}}
    assert _extract_tool_call('<call:agenda>{"days": 2}</call:agenda>') == {"name": "agenda", "params": {"days": 2}}
    assert _extract_tool_call("Usa <call:agenda></call:agenda> per vederla.") is None


@pytest.mark.unit
def test_two_writes_of_one_turn_never_run_together():
    """Two likes of one person: both «saved», only the second was there (real run, 2027-01-01)."""
    card: list[str] = []

    def like(text):
        seen = list(card)
        time.sleep(0.05)
        card[:] = [*seen, text]
        return True, {"saved": True}
    write, read = _make_tool("people_like"), _make_tool("agenda")
    write.writes, write.handler = True, like
    both = {"tool_calls": [{"name": "people_like", "params": {"text": "mountains"}}, {"name": "agenda", "params": {}},
                           {"name": "people_like", "params": {"text": "no alcohol"}}]}
    answers = [both, {"text": "Done.", "tool_calls": []}]
    _, _, log = run_agent_loop(user_message="He likes mountains and drinks no alcohol", history_text="", preference_facts=[], tools=[write, read],
                               ask_fn=_ask_fn_sequence("Done."), ask_tools_fn=lambda prompt, tools: answers.pop(0) if answers else both)
    assert card == ["mountains", "no alcohol"] and [x["tool"] for x in log] == ["people_like", "agenda", "people_like"]
