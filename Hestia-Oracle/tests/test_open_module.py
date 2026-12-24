"""The model opens a module it was not given: the area chosen by the classifier is a start, not a fence (run with a real
model, docs/work/2026-12-24-oracle-real-ai)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.agent_loop import ToolDefinition, run_agent_loop
from core.services import confirmations, external_agent, mcp_bridge
from core.services.chat_classifier import ChatClassifier
from core.services.module_registry import ModuleToolRegistry
from core.services.turn_guards import TurnGuards

pytestmark = pytest.mark.unit


def _tool(name, handler=None, **kw):
    return ToolDefinition(name=name, description=name, parameters={"type": "object", "properties": {}},
                          handler=handler or (lambda **_: (True, {"ok": True})), **kw)


def _registry(services):
    r = ModuleToolRegistry([], ttl_seconds=10_000, hub_api_url="http://hub")
    import requests
    def get(url, timeout=0):
        body = {"services": services} if url.endswith("/registry/services") else {"mapping": {}}
        return SimpleNamespace(status_code=200, json=lambda: body)
    old, requests.get = requests.get, get
    try:
        r.refresh()
    finally:
        requests.get = old
    r._domain_to_urls = r._domain_to_urls or {"-": []}       # nothing to refresh again
    return r


SERVICES = [
    {"name": "plutus", "topology_tags": ["layer:domain"], "capabilities": {
        "when_to_use": "expenses", "manual": "How to log.", "module_tool_domains": ["finance"], "mcp_endpoint": "x"}},
    {"name": "metis", "topology_tags": ["layer:cognition"], "capabilities": {
        "when_to_use": "what to do now, features to discover", "mcp_endpoint": "x"}},
    {"name": "hermes", "topology_tags": ["layer:foundation"], "capabilities": {"when_to_use": "notifications"}},
]


def test_a_module_that_owns_no_domain_is_an_area_of_its_own():
    r = _registry(SERVICES)
    assert r.extra_areas() == ["metis"]                       # hermes has no tools: nothing to open
    assert r.get_domain_owners("metis") == ["metis"] and r.get_domain_owners("finance") == ["plutus"]
    assert r.services_of("plutus") == ["plutus"] == r.services_of("finance")
    assert r.services_of("nobody") == [] and r.manual("finance") == "How to log."
    assert r.area_hints(["finance", "metis"]) == {"finance": "expenses", "metis": "what to do now, features to discover"}


def test_the_classifier_reads_what_each_area_covers():
    prompt = ChatClassifier._build_prompt("ciao", "", ["finance", "general"], {}, None, {"finance": "expenses"})
    assert "- finance: expenses" in prompt and "- general" not in prompt


def test_the_loop_uses_the_tools_that_joined():
    """The model asks for the manual, the module's tools join, the next step can call them."""
    inbox: list = []
    done = []
    late = _tool("metis_now", lambda **_: (done.append(1), (True, {"now": "walk"}))[1])
    opener = _tool("module_manual", lambda module="": (inbox.append(late), (True, {"tools_you_have_now": ["metis_now"]}))[1])
    seen = []

    def ask_tools(prompt, manifest):
        seen.append([t["name"] for t in manifest])
        if len(seen) == 1:
            return {"tool_call": {"name": "module_manual", "params": {"module": "metis"}}}
        if len(seen) == 2:
            return {"tool_call": {"name": "metis_now", "params": {}}}
        return {"text": "Walk."}
    answer, _, log = run_agent_loop("what now?", "", [], [opener], ask_fn=lambda p: "Walk.", ask_tools_fn=ask_tools,
                                    tool_inbox=inbox, max_turns=6)
    assert done and [e["tool"] for e in log] == ["module_manual", "metis_now"] and answer == "Walk."
    assert "metis_now" not in seen[0] and "metis_now" in seen[1]


def test_a_tool_called_by_name_opens_its_module():
    """Round 3: the model calls a tool it remembers from the conversation, its module was not opened for this message."""
    inbox, asked, answers = [], [], [{"tool_call": {"name": "metis_now", "params": {}}}, {"text": "Walk."}]

    def open_tool(name):
        asked.append(name)
        inbox.append(_tool("metis_now"))
    _, _, log = run_agent_loop("what now?", "", [], [_tool("ask_user")], ask_fn=lambda p: "Walk.",
                               ask_tools_fn=lambda p, m: answers.pop(0), tool_inbox=inbox, open_tool=open_tool, max_turns=6)
    assert asked == ["metis_now"] and [(e["tool"], e["ok"]) for e in log] == [("metis_now", True)]


def test_the_external_brain_gets_them_and_is_told():
    inbox: list = []
    opener = _tool("module_manual", lambda **_: (inbox.append(_tool("metis_now")), (True, "ok"))[1])
    token = external_agent.open_run([opener], inbox)
    out = external_agent.call_tool(token, "module_manual", {"module": "metis"})
    assert out["tools_changed"] and "metis_now" in [t["name"] for t in external_agent.list_tools(token)]
    assert not external_agent.call_tool(token, "metis_now", {})["tools_changed"]
    sent = []
    reply = mcp_bridge.handle({"id": 1, "method": "tools/call", "params": {"name": "module_manual"}},
                              http=lambda *a: out, notify=sent.append)
    assert sent == [{"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}] and not reply["result"]["isError"]


# ── deleting: the owner's words ───────────────────────────────────────────────────────────────
def test_a_yes_to_her_question_about_deleting_is_his_word():
    drop = _tool("finance_delete", MagicMock(return_value=(True, {})), writes=True)
    TurnGuards("sì", asked="Vuoi che elimini la spesa della pizza?").wrap([drop])
    assert drop.handler(id=3)[0]
    other = _tool("finance_delete", MagicMock(return_value=(True, {})), writes=True)
    TurnGuards("sì", asked="Ti segno la cena di ieri?").wrap([other])
    assert other.handler(id=3)[1].startswith("BLOCKED")


@pytest.mark.parametrize("words", ["butta la maglia grigia", "scarta quel documento", "get rid of the grey shirt"])
def test_other_words_for_deleting(words):
    drop = _tool("wardrobe_delete", MagicMock(return_value=(True, {})), writes=True)
    TurnGuards(words).wrap([drop])
    assert drop.handler(id=1)[0]


def test_a_tool_behind_the_card_is_never_refused_by_the_words(monkeypatch):
    monkeypatch.setattr(confirmations, "_setting", lambda: ("auto", 600))
    drop = _tool("people_delete", MagicMock(return_value=(True, {})), writes=True, title="Delete", service="hera")
    confirmations.gate([drop], "s-open", {"level": "user"})
    TurnGuards("non la sento più da anni, Giulia").wrap([drop])
    ok, out = drop.handler(id=1, confirm_text="Giulia")
    assert ok and out["waiting_confirmation"]


def test_one_card_for_the_tools_that_joined_too(monkeypatch):
    monkeypatch.setattr(confirmations, "_setting", lambda: ("auto", 600))
    turn = {"id": ""}
    first, late = (_tool(n, MagicMock(return_value=(True, {})), writes=True, service="x") for n in ("a_delete", "b_delete"))
    confirmations.gate([first], "s-one", {"level": "user"}, turn)
    confirmations.gate([late], "s-one", {"level": "user"}, turn)
    ids = {t.handler(id=1)[1]["confirm"]["question_id"] for t in (first, late)}
    assert len(ids) == 1


def test_no_search_tool_where_nothing_can_be_searched():
    """«food.search» answered [] for modules that keep no searchable records, and it read as «you have none»."""
    r = _registry(SERVICES)
    assert not r.has_entities("finance")
    r._domain_to_urls["real_estate"] = ["http://scout/api/module-tools"]
    assert r.has_entities("real_estate")


# ── answers to the cards ────────────────────────────────────────────────────────
def _card_engine(resolved=False):
    import threading
    from types import SimpleNamespace
    from core.oracle_engine import OracleEngine
    e = OracleEngine.__new__(OracleEngine)
    e._questions_lock = threading.Lock()
    e._last_card = {"s": "themis:1"}
    e._pending_questions = {"themis:1": {"session_id": "s", "prompt": "«Tone»: warm → short", "resolved": resolved,
                                         "options": [{"value": "approve"}, {"value": "reject"}]}}
    e.done = []
    e.answer_question = lambda qid, a: True
    e.run_question_action = lambda qid, a, client="": (e.done.append((qid, a)), {"ok": True})[1]
    return e


@pytest.mark.unit
def test_a_typed_yes_answers_the_card_of_a_module_only_right_after_it():
    e = _card_engine()
    assert e._typed_on_card("s", "Sì!")["approved"] and e.done == [("themis:1", "approve")]
    assert e._typed_on_card("s", "sì") is None and len(e.done) == 1
    e = _card_engine()
    assert not e._typed_on_card("s", "no")["approved"] and e.done == [("themis:1", "reject")]
    e = _card_engine()
    assert e._typed_on_card("s", "che ore sono?") is None and e._typed_on_card("s", "sì") is None and not e.done
    assert _card_engine(resolved=True)._typed_on_card("s", "sì") is None      # already tapped


@pytest.mark.unit
def test_a_failure_is_told_in_words_not_in_json():
    from core.oracle_engine import _plain_error
    assert _plain_error('{"error":"più scadenze corrispondono: Bollo auto, Bollo auto"}').startswith("più scadenze")
    assert _plain_error('{"status_code":500,"trace":[1,2') == "" and _plain_error("Garmin non collegato") == "Garmin non collegato"
    assert _plain_error('{"detail":"say \\"hi\\" and more text cut at the li') == 'say "hi" and more text cut at the li'


@pytest.mark.unit
def test_the_agent_of_a_module_is_named_like_the_site_does():
    from core.services.module_agents import AgentSpec
    assert AgentSpec(module="plutus", when="").label == "Expenses" and AgentSpec(module="hecate", when="").label == "Accounts and devices"
