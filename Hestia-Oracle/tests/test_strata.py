"""Strata, a program for local models (dossier 2026-12-31-strata): found by itself, its key, its thinking levels, and a
computer that is off never holds the next model of the list."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from agents.providers import openai_compat
from agents.providers.endless import Endless, Watch
from agents.providers.openai_compat import OpenAICompatProvider
from core.services import live_turns, llm_chains, llm_providers, llm_setup, local_window, model_choice, oracle_settings

pytestmark = pytest.mark.unit
MODEL = "test-model-iq3_s"


def _piece(delta, finish=None):
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


class _Strata(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self._say(200, {"status": "ok", "model": MODEL, "max_context": 131072})
        if self.headers.get("Authorization") != "Bearer good":
            return self._say(401, {"error": "key"})
        self._say(200, {"data": [{"id": MODEL, "context_length": 131072, "meta": {"n_ctx": 131072}}]} if self.path == "/v1/models" else {})

    def do_POST(self):
        self.server.asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.server.asked.get("stream"):
            return self._say(200, {"choices": [{"message": {"content": "ok"}}]})
        self.send_response(200)
        self.end_headers()
        try:
            for piece in self.server.pieces:
                line = piece if isinstance(piece, str) else "data: " + json.dumps(piece)
                self.wfile.write(f"{line}\n\n".encode())
                self.wfile.flush()
                if line.startswith(":"):
                    time.sleep(0.05)
        except OSError:
            pass    # the caller gave up

    def _say(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def strata(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _Strata)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/v1"
    blocks = {"strata": {"type": "openai", "label": "Strata", "url": base}}
    monkeypatch.setattr(oracle_settings.settings, "get", lambda key, default=None: blocks if key == oracle_settings.PROVIDERS_KEY else default)
    monkeypatch.delenv("ORACLE_KEY_STRATA", raising=False)
    llm_providers.forget_installed()
    local_window.reset()
    server.base = base
    server.pieces = [_piece({"role": "assistant"}), _piece({"content": "ok"}), _piece({}, "stop"), "data: [DONE]"]
    yield server
    server.shutdown()
    server.server_close()
    llm_providers.forget_installed()


def test_the_page_says_what_is_missing_the_key_or_the_program(strata, monkeypatch):
    assert model_choice.state("strata") == (False, model_choice.tr("The key is missing."))
    assert not llm_setup.test("strata")["ok"]
    monkeypatch.setenv("ORACLE_KEY_STRATA", "good")
    llm_providers.forget_installed()
    assert model_choice.state("strata")[0]
    assert llm_setup.test("strata")["models"] == [MODEL]
    monkeypatch.setattr(llm_providers, "url", lambda name: "http://127.0.0.1:9/v1")
    llm_providers.forget_installed()
    assert model_choice.state("strata") == (False, model_choice.tr("The program is off."))


def test_its_window_is_read_with_the_key(strata, monkeypatch):
    monkeypatch.setenv("ORACLE_KEY_STRATA", "good")
    assert local_window.window_of("strata", MODEL) == (131072, "runtime")


@pytest.mark.parametrize("thinking,level", [(False, "none"), (True, "low"), ("deep", "high")])
def test_its_thinking_follows_the_chat_mode(strata, thinking, level):
    """Without a level Strata thinks at the highest at every answer."""
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 5})
    assert provider.ask(MODEL, "", "hello", thinking) == "ok"
    assert strata.asked["reasoning_effort"] == level


def test_other_programs_never_get_the_levels_of_strata(monkeypatch):
    blocks = {"lmstudio": {"type": "openai", "url": "http://127.0.0.1:1234/v1"}, "home": {"type": "openai", "url": "http://10.0.0.2:47832/v1"},
              "deepseek": {"type": "openai", "url": "https://api.deepseek.com/v1"}}
    monkeypatch.setattr(oracle_settings.settings, "get", lambda key, default=None: blocks)
    assert [n for n in blocks if llm_providers.is_strata(n)] == ["home"]


def test_a_computer_that_is_off_is_passed_over_at_once(strata, monkeypatch):
    seen = {}

    def post(url, **kw):
        seen.update(kw)
        raise requests.ConnectTimeout("off")
    monkeypatch.setattr(requests, "post", post)
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 180})
    with pytest.raises(requests.ConnectTimeout):
        provider.ask(MODEL, "", "hello")
    assert seen["timeout"] == (llm_providers.CONNECT_SEC, 180)


def test_found_on_another_computer_once_and_not_as_llama_cpp(monkeypatch):
    monkeypatch.setattr(llm_setup, "_ollama_up", lambda: False)
    monkeypatch.setattr(llm_setup, "_host", lambda: "host.docker.internal")
    monkeypatch.setattr(llm_setup, "_ollama_models", lambda *a, **k: None)
    monkeypatch.setattr(llm_setup, "_ollama_embed", lambda base: [])
    monkeypatch.setattr(llm_providers, "providers", lambda: {})
    monkeypatch.setattr(llm_setup, "_is_strata", lambda base: "10.0.0.2" in base)
    answers = {"http://10.0.0.2:47832/v1": llm_setup.LOCKED, "http://10.0.0.2:8080/v1": [MODEL], "http://10.0.0.3:8080/v1": ["other"]}
    monkeypatch.setattr(llm_setup, "_probe_openai", lambda base: answers.get(base))
    rows = {r["name"]: r for r in llm_setup.runtimes(0, "10.0.0.2,10.0.0.3") if r["found"]}
    assert set(rows) == {"strata-10-0-0-2", "llamacpp-pc-10-0-0-3"}
    assert rows["strata-10-0-0-2"]["locked"] and rows["strata-10-0-0-2"]["models"] == []
    here = [r["name"] for r in llm_setup.runtimes(0)]
    assert here.count("strata") == 1                          # three ports, one row


def test_a_tool_call_in_pieces_is_put_together(strata):
    strata.pieces = [
        _piece({"role": "assistant"}), _piece({"reasoning_content": "look"}),
        _piece({"tool_calls": [{"index": 0, "id": "a", "function": {"name": "scout_search", "arguments": ""}}]}),
        _piece({"tool_calls": [{"index": 0, "function": {"arguments": '{"balcony": '}}]}),
        _piece({"tool_calls": [{"index": 0, "function": {"arguments": "true}"}}]}),
        _piece({"tool_calls": [{"index": 1, "id": "b", "function": {"name": "away_status", "arguments": "{}"}}]}),
        _piece({}, "tool_calls"), "data: [DONE]"]
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 5})
    got = provider.ask_with_tools(MODEL, "", "houses with a balcony", [{"name": "scout_search"}, {"name": "away_status"}])
    assert [(c["name"], c["params"]) for c in got["tool_calls"]] == [("scout_search", {"balcony": True}), ("away_status", {})]


@pytest.mark.parametrize("call", ["ask", "ask_stream"])
def test_ready_but_silent_is_given_up_although_it_keeps_the_line_open(strata, monkeypatch, call):
    """No video memory left: the model is «ready», keep-alive lines go on, no answer ever begins (2026-12-31)."""
    monkeypatch.setattr(openai_compat, "_first_piece_sec", lambda body: 0.3)
    strata.pieces = [_piece({"role": "assistant"})] + [": keep-alive"] * 60
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 180})
    started = time.monotonic()
    with pytest.raises(openai_compat.Silent):
        "".join(getattr(provider, call)(MODEL, "", "hello"))
    assert time.monotonic() - started < 2


def test_an_answer_cut_halfway_is_not_an_answer(strata):
    strata.pieces = [_piece({"content": "I found"})]
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 5})
    with pytest.raises(RuntimeError):
        provider.ask(MODEL, "", "hello")


@pytest.mark.parametrize("error,rests", [(openai_compat.Silent("x"), True), (Endless("x"), True), (requests.ConnectTimeout("x"), True),
                                         (requests.ReadTimeout("x"), False), (RuntimeError("x"), False)])
def test_a_silent_computer_rests_so_the_next_steps_do_not_wait_again(monkeypatch, error, rests):
    seen = []
    monkeypatch.setattr(llm_chains, "rest", lambda uc, step, seconds=60: seen.append(step["provider"]))
    llm_chains.ChainAgent("oracle.general")._failed({"provider": "strata", "model": MODEL}, error, [])
    assert bool(seen) is rests


@pytest.mark.parametrize("field", ["content", "reasoning_content"])
@pytest.mark.parametrize("call", ["ask", "ask_stream"])
def test_a_model_that_repeats_itself_without_end_is_stopped(strata, call, field):
    """Seen on the PC (2027-01-01): the same word for 55 minutes."""
    strata.pieces = [_piece({"content": "Certo. "})] + [_piece({field: "crema "})] * 20000
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 180})
    got = []
    with pytest.raises(Endless):
        got.extend(getattr(provider, call)(MODEL, "", "hello"))
    assert len("".join(got)) < 3000


def test_the_same_word_with_other_marks_is_stuck_too():
    watch, sent = Watch(), 0
    with pytest.raises(Endless):
        for i in range(2000):
            piece = "App" + ("..." if i % 3 else ". ") + ("\n" if i % 7 == 0 else "")
            watch.add(piece)
            sent += len(piece)
    assert sent < 3000


def test_data_and_tables_are_not_stuck():
    for text in ("0, 0, 0, 0,\n" * 120, "| | | |\n" * 150,
                 "".join(f"| {i} | crema | sì |\n" for i in range(300))):
        watch = Watch()
        for at in range(0, len(text), 7):
            watch.add(text[at:at + 7])


def test_an_answer_has_an_end_even_when_it_never_repeats(strata, monkeypatch):
    monkeypatch.setattr(openai_compat, "ANSWER_SEC", 0.2)
    strata.pieces = [p for i in range(60) for p in (_piece({"content": f"{i} "}), ": keep-alive")]
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 180})
    with pytest.raises(requests.Timeout):
        provider.ask(MODEL, "", "hello")


@pytest.mark.parametrize("text", [
    "| | | | |\n" * 60, "-" * 1500, "".join(f"- {i}. zucchine, 2 euro\n" for i in range(400)),
    "    " * 2000, "".join(f"Lunedì {i}: panca piana 4x8, rematore 4x10, riposo 90 secondi.\n" for i in range(200))])
def test_long_lists_tables_and_dividers_are_not_a_loop(text):
    watch = Watch()
    for at in range(0, len(text), 7):
        watch.add(text[at:at + 7])


def test_the_owner_is_told_that_it_got_stuck():
    told = llm_chains.ChainAgent._why([{"provider": "strata", "model": MODEL}],
                                      [f"strata/{MODEL}: {Endless('stuck repeating itself: crema')}"])
    assert llm_chains.tr("{0} got stuck on the same words, so I stopped it.", "strata") in told


@pytest.mark.parametrize("call", ["ask", "ask_stream", "ask_with_tools"])
def test_stop_reaches_the_model_that_is_writing(strata, call):
    """«Stop» told the page «stopped» and the graphics card went on writing for ten minutes (2027-01-01)."""
    strata.pieces = [p for i in range(2000) for p in (_piece({"content": f"{i} "}), ": keep-alive")]
    provider = OpenAICompatProvider({"name": "strata", "base_url": strata.base, "timeout_sec": 180})
    asked = []

    def turn():
        yield "{}"
        asked.append(1)
        try:
            out = getattr(provider, call)(MODEL, "", "hello", *([[]] if call == "ask_with_tools" else []))
            "".join(out)
        except Exception:      # noqa: BLE001 - whoever catches a fault must not take «Stop» for one
            asked.append("another model")
        yield "after"

    running = live_turns.start("stop-me", turn())
    for _ in range(100):
        if asked:
            break
        time.sleep(0.01)
    time.sleep(0.2)
    assert live_turns.stop("stop-me") == 1
    started = time.monotonic()
    while not running.done and time.monotonic() - started < 5:
        time.sleep(0.01)
    assert running.done and time.monotonic() - started < 1
    assert asked == [1] and "after" not in running.events and not any("error" in e for e in running.events)
