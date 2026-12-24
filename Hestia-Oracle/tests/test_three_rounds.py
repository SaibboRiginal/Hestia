"""Faults of the three review rounds (docs/work/2026-12-23-three-review-rounds), Oracle part."""
from __future__ import annotations

import io
import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from agents.providers.base import with_file_text
from core.agent_loop import ToolDefinition, run_agent_loop
from core.document import capabilities
from core.document.analyser import DocumentAnalyser
from core.document.extractor import extract_text
from core.document.rag import DocumentRAG
from core.services import chat_sessions, opener
from core.services.memory_intent import is_fact_grounded_in_message, same_fact
from core.services.memory_service import MemoryService, MemoryUnavailable
from core.services.module_registry import ModuleToolRegistry
from core.oracle_engine import OracleEngine
from core.services.retrieval_service import RetrievalService
from core.services.user_control_service import ControlsUnavailable, UserControlService
from hestia_common import file_kinds

pytestmark = pytest.mark.unit

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _memory(route):
    ctx = MagicMock(max_history_messages=10, max_history_chars=500)
    svc = MemoryService(archive_url="", hub_api_url="http://hub/api", scribe_agent=MagicMock(), context_builder=ctx)
    svc._route_archive = MagicMock(side_effect=route)
    return svc


# ── files ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name,declared,mime", [
    ("notes.md", "", "text/markdown"), ("notes.md", "application/octet-stream", "text/markdown"),
    ("bank.csv", "application/vnd.ms-excel", "text/csv"), ("sheet.xls", "application/vnd.ms-excel", "application/vnd.ms-excel"),
    ("memo.m4a", "audio/x-m4a", "audio/x-m4a"), ("app.exe", "application/octet-stream", "application/octet-stream"),
    (None, "Image/PNG; x=1", "image/png"), ("main.js", "application/javascript", "text/plain"),
    ("main.ts", "video/mp2t", "text/plain")])
def test_the_type_of_a_file_comes_from_its_name_when_the_browser_does_not_know(name, declared, mime):
    assert file_kinds.mime_of(name, declared) == mime
    assert file_kinds.readable(mime) == (not str(name).endswith(".exe"))


def test_a_model_that_reads_only_text_gets_the_words_of_the_file_or_says_no():
    assert "scade il 3" in with_file_text(b"scade il 3", "text/plain", "When?")
    with pytest.raises(RuntimeError):
        with_file_text(b"PK\x00broken", DOCX, "What does it say?")
    with pytest.raises(RuntimeError):
        with_file_text(b"\x00\x01", "application/zip", "What does it say?")


def test_text_files_of_windows_are_read_clean():
    assert extract_text("\ufeffcittà".encode("utf-8"), "text/plain") == "città"
    assert extract_text("città".encode("utf-16"), "text/plain") == "città"
    assert extract_text("20 €".encode("cp1252"), "text/plain") == "20 €"
    assert "\x00" not in extract_text(b"a\x00b", "text/plain")


def _analyser(analyst, archiver):
    hub = MagicMock()
    hub.hub_get.return_value = {}
    return DocumentAnalyser(hub, archiver, analyst, lambda: "style")


def test_a_file_nobody_could_read_is_not_archived_as_if_it_was():
    analyst, archiver = MagicMock(), MagicMock()
    analyst.ask_with_attachment.side_effect = RuntimeError("down")
    lines = [json.loads(x) for x in _analyser(analyst, archiver).analyse(b"\x00", "image/png", "What is it?", "s1")]
    assert lines[-1]["type"] == "final"
    archiver.archive.assert_not_called()
    assert not any(x.get("event") == "document_saved" for x in lines)


def test_a_readable_file_is_kept_also_when_no_model_answers():
    analyst, archiver = MagicMock(), MagicMock()
    analyst.ask_with_attachment.side_effect = analyst.ask.side_effect = RuntimeError("down")
    out = "".join(_analyser(analyst, archiver).analyse(b"rent ends in March", "text/plain", "When?", "s1"))
    lines = [json.loads(x) for x in out.splitlines()]
    assert any(x.get("event") == "document_saved" for x in lines)
    assert archiver.archive.call_args.args[2] == ""        # never her «I can't» as the content


def test_a_search_of_documents_that_could_not_run_raises_for_who_asked():
    hub = MagicMock()
    hub.post.side_effect = RuntimeError("archive down")
    rag = DocumentRAG(hub, lambda _t: [0.1], lambda _t: {"query_vectors": [{"vector": [0.1]}]})
    assert rag.search_relevant_chunks("rent", None, None) == []
    with pytest.raises(RuntimeError):
        rag.search_relevant_chunks("rent", None, None, strict=True)
    with pytest.raises(RuntimeError):
        DocumentRAG(hub, lambda _t: [], lambda _t: {}).search_relevant_chunks("rent", None, None, strict=True)


def test_current_models_see_images_also_behind_an_aggregator():
    for name in ("claude-sonnet-9", "openai/gpt-4o", "gpt-5-mini", "qwen2.5vl:7b", "gemini-flash-latest"):
        assert capabilities.model_supports_vision(name), name
    assert not capabilities.model_supports_vision("deepseek/deepseek-r1")
    assert capabilities.model_supports_audio("gemini-flash-latest")


# ── memory ─────────────────────────────────────────────────────────────────────
def test_memory_store_down_is_never_nothing_known():
    svc = _memory(lambda *_a, **_k: None)
    with pytest.raises(MemoryUnavailable):
        svc.list_memories()
    assert svc.search_memories("tea")[0] is False
    assert svc.save_memory("I like tea")[0] is False
    ok, why = svc.save_note(["I like tea"])
    assert not ok and "Archive" in why
    assert not any(c.args[0] == "POST" for c in svc._route_archive.call_args_list)


def test_only_memories_of_the_owner_count_as_memories():
    rows = [{"id": 3, "fact": '[CONTROL] {"proactive_enabled": false}', "memory_class": "durable_user_preference"},
            {"id": 2, "fact": "[COMMITMENT] active subscription x", "memory_class": "assistant_commitment"},
            {"id": 1, "fact": "Likes tea", "memory_class": "durable_user_preference"}]
    assert [m["id"] for m in _memory(lambda *_a, **_k: rows).list_memories()] == [1]
    assert _memory(lambda *_a, **_k: rows[:2]).list_memories() == []


def test_facts_in_any_alphabet():
    assert is_fact_grounded_in_message("Живёт в Москве", "Я живу в Москве")
    assert same_fact("Работает в больнице", "Работает в больнице города")


def test_controls_are_not_replaced_by_the_defaults_when_they_cannot_be_read():
    hub = MagicMock()
    hub.get.side_effect = lambda _e, default=None, **_k: default
    svc = UserControlService(hub, MagicMock())
    with pytest.raises(ControlsUnavailable):
        svc.update_controls({"proactive_enabled": False})
    hub.post.assert_not_called()


def test_a_new_control_retires_the_old_rows():
    hub = MagicMock()
    hub.get.side_effect = lambda *_a, **_k: [{"id": 7, "fact": '[CONTROL] {"reminder_aggressiveness": "low"}'},
                                             {"id": 6, "fact": "Likes tea"}]
    controls, saved = UserControlService(hub, MagicMock()).update_controls({"proactive_enabled": False})
    assert saved and controls["reminder_aggressiveness"] == "low" and controls["proactive_enabled"] is False
    assert [c.args[1] for c in hub.route_to_service.call_args_list] == ["api/memory/7"]


# ── modules, records, conversations ────────────────────────────────────────────
def test_hub_away_for_a_moment_does_not_empty_the_modules():
    reg = ModuleToolRegistry(module_tool_urls=[], ttl_seconds=0, hub_api_url="http://hub/api")
    services = {"services": [{"name": "scout", "topology_tags": ["layer:domain"], "capabilities": {
        "module_tool_domains": ["real_estate"], "owns_tool_domains": ["real_estate"]}}]}
    answers = {"module-tools": {"mapping": {"real_estate": ["http://scout"]}}, "services": services}
    ok = lambda url, **_k: MagicMock(status_code=200, json=lambda: answers[url.rsplit("/", 1)[-1]])
    with patch("core.services.module_registry.requests.get", side_effect=ok):
        reg.refresh()
    before = (dict(reg._domain_to_urls), dict(reg._domain_to_services))
    assert before[1]
    with patch("core.services.module_registry.requests.get", side_effect=OSError("restarting")):
        reg.refresh()
    assert (reg._domain_to_urls, reg._domain_to_services) == before


def test_records_that_cannot_be_read_are_an_error():
    registry = MagicMock()
    registry.query.return_value = []
    svc = RetrievalService(archive_url="", hub_api_url="http://hub/api", module_registry=registry, embedder=lambda _t: [])
    with patch("core.services.retrieval_service.requests.post", side_effect=OSError("down")), pytest.raises(RuntimeError):
        svc._archive_search("real_estate", {}, {}, {}, None, "desc", None)


def test_undo_of_a_title_gives_back_no_title():
    sent = []

    def route(method, _path, body=None, query=None):
        sent.append(body)
        return {"tags": [], "before": {}}
    chat_sessions.tool_tag(route, session_id="s", replace=[], title="", pinned=False)
    assert sent[-1]["title"] == ""
    chat_sessions.tool_tag(route, session_id="s", tags="work")
    assert "title" not in sent[-1]


def test_a_message_that_begins_with_nothing_is_still_a_message():
    assert opener.clean("Nothing beats a walk today") == "Nothing beats a walk today"
    assert opener.clean("NOTHING.") == opener.clean("NOTHING to say") == opener.clean("Nothing") == ""


# ── the answer ─────────────────────────────────────────────────────────────────
def _loop(ask, stream):
    replies = iter([{"tool_calls": [{"name": "peek", "params": {}}]}, {"text": ""}])
    tool = ToolDefinition("peek", "look", {"type": "object", "properties": {}}, lambda **_k: (True, "ok"))
    return run_agent_loop("hi", "", [], [tool], ask, ask_tools_fn=lambda *_a: next(replies, {"text": ""}),
                          stream_fn=stream, max_turns=6)


def test_a_stream_that_breaks_never_ends_in_an_empty_answer():
    def broken(_prompt):
        yield "Half an"
        raise RuntimeError("cut")
    asked = iter(["  ", "The whole answer"])
    answer, tokens, _ = _loop(lambda _p: next(asked), broken)
    assert answer == "The whole answer" and tokens == [answer]

    def dead(_p):
        raise RuntimeError("dead")
    answer, tokens, _ = _loop(dead, broken)
    assert answer.strip()


# ── HTTP ───────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def main_mod():
    with patch("core.oracle_engine.OracleEngine", return_value=MagicMock()), patch("requests.post"):
        import main  # noqa: PLC0415
        yield main


@pytest.mark.api
def test_store_down_is_said_by_the_pages(main_mod):
    engine = MagicMock()
    engine._memory_service.list_memories.side_effect = MemoryUnavailable("down")
    engine._doc_rag.search_relevant_chunks.side_effect = RuntimeError("down")
    engine._memory_service.correct.side_effect = LookupError("9")
    with patch.object(main_mod, "engine", engine):
        c = TestClient(main_mod.app)
        assert c.get("/api/ui/memory").status_code == 502
        assert c.get("/api/documents/search", params={"query": "rent"}).status_code == 503
        assert c.patch("/api/ui/memory/9", json={"fact": "x"}).status_code == 404
        engine._doc_rag.search_relevant_chunks.side_effect = ConnectionError("http://hestia_hub:19001 refused")
        answer = c.get("/api/documents/search", params={"query": "rent"})
        assert answer.status_code == 503 and "19001" not in answer.text        # the address stays in the log


@pytest.mark.api
def test_a_file_without_a_type_is_accepted_by_its_name(main_mod):
    engine = MagicMock()
    engine.analyze_document.return_value = iter(['{"type": "final", "message": "ok"}\n'])
    with patch.object(main_mod, "engine", engine):
        c = TestClient(main_mod.app)
        r = c.post("/api/chat/document", data={"message": "read", "session_id": "kinds"},
                   files={"file": ("notes.md", io.BytesIO(b"# hi"), "application/octet-stream")})
        assert r.status_code == 200
        assert engine.analyze_document.call_args.kwargs["mime_type"] == "text/markdown"
        r = c.post("/api/chat/document", files={"file": ("a.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
        assert r.status_code == 415


@pytest.mark.api
@pytest.mark.parametrize("path,body,method", [
    ("/api/format", {"command": "x", "payload": {"a": 1}}, "format_payload"),
    ("/api/embed", {"text": "x"}, "_embed"),
    ("/api/chat/compact?session_id=s", {}, "compact_context")])
def test_no_model_now_is_not_a_fault_of_oracle(main_mod, path, body, method):
    from core.services.llm_chains import ChainExhausted
    engine = MagicMock()
    with patch.object(main_mod, "engine", engine):
        c = TestClient(main_mod.app)
        getattr(engine, method).side_effect = ChainExhausted("no usable step")
        assert c.post(path, json=body).status_code == 503
        getattr(engine, method).side_effect = ValueError("bug")
        assert c.post(path, json=body).status_code == 500


@pytest.mark.unit
def test_a_card_whose_action_failed_can_be_tapped_again():
    import threading
    engine = OracleEngine.__new__(OracleEngine)
    engine._questions_lock, engine._session_clients, engine._hub = threading.Lock(), {}, MagicMock()
    engine._append_interaction_ledger, engine._trace_headers = MagicMock(), MagicMock(return_value={})
    engine._policy_timeout = MagicMock(return_value=5)
    engine._pending_questions = {"q1": {"question_id": "q1", "session_id": "s", "resolved": False,
                                        "actions": {"yes": {"service": "themis", "path": "/x"}}}}
    engine._hub.route_to_service.side_effect = [(False, "away"), (True, {"ok": True})]
    assert engine.answer_question("q1", "yes") and engine.run_question_action("q1", "yes")["ok"] is False
    assert engine.answer_question("q1", "yes") and engine.run_question_action("q1", "yes")["ok"] is True
    assert engine.answer_question("q1", "yes") is False


@pytest.mark.unit
def test_an_archive_that_is_down_does_not_close_a_question():
    from core.services import user_questions
    hub = MagicMock()
    hub.route_to_service.return_value = (False, "away")
    with pytest.raises(ConnectionError):
        user_questions.load(hub, "ask_1")
