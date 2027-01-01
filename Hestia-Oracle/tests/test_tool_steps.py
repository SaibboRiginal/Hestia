"""What a tool did, as frames a person can open (docs/work/2027-01-01-usable-chat)."""
import json

import pytest

from core.agent_loop import ToolDefinition, run_agent_loop
from core.services import external_agent, tool_steps
from hestia_common.display import action, display, item, page

HOUSES = {"text": "two houses", "display": display(
    "Houses", subtitle="2 found", open=page("houses", {"city": "Rome", "empty": ""}),
    items=[item("Flat", ["100.000 €"], url="https://x/1", image="https://x/1.jpg", open=page("houses/1")), item("Loft")],
    actions=[action("Search", "scout_search")])}


def _tool(seen=None, result=HOUSES):
    def handler(**kw):
        return True, dict(result)
    return ToolDefinition(name="scout_search", description="d", parameters={}, handler=handler, title="Search houses",
                          service="scout")


@pytest.mark.unit
class TestFrames:
    def test_block_is_for_people_only(self):
        block, rest = tool_steps.take(HOUSES)
        assert block["title"] == "Houses" and rest == {"text": "two houses"}
        assert tool_steps.take("text") == (None, "text")

    def test_ended_says_it_at_every_depth(self):
        meta = json.loads(tool_steps.ended("t", "T", 1, ok=True, ms=5, text="x" * 5000, block=HOUSES["display"],
                                           service="scout", params={"city": "Rome", "session_id": "s", "no": None}))["metadata"]
        assert meta["asked"] == {"city": "Rome"}
        assert len(meta["result"]) <= tool_steps.MAX_RESULT + 1
        assert meta["shows"]["service"] == "scout" and meta["shows"]["count"] == 2 and "actions" not in meta["shows"]
        assert meta["shows"]["open"] == {"page": "houses", "params": {"city": "Rome"}}

    def test_nothing_to_look_at_and_failures_have_no_button(self):
        assert tool_steps.shows(display("Saved", tone="success")) is None
        meta = json.loads(tool_steps.ended("t", "T", 1, ok=False, ms=1, text="no", block=HOUSES["display"]))["metadata"]
        assert "shows" not in meta

    def test_records_of_a_plain_search(self):
        block, rows = tool_steps.take([{"title": "Flat", "url": "https://x/1"}, {"n": 1}])
        assert len(rows) == 2 and [i["title"] for i in block["items"]] == ["Flat"]


@pytest.mark.unit
def test_agent_loop_keeps_the_block_from_the_model():
    frames, prompts, calls = [], [], iter([{"tool_calls": [{"name": "scout_search", "params": {"city": "Rome"}}]}])

    def ask(prompt, tools):
        prompts.append(prompt)
        call = next(calls, None)
        return {"tool_calls": call["tool_calls"], "text": ""} if call else {"tool_calls": [], "text": "Two."}
    run_agent_loop(user_message="houses?", history_text="", preference_facts=[], tools=[_tool()], ask_fn=lambda p: "Two.",
                   ask_tools_fn=ask, on_thinking=lambda line: frames.append(json.loads(line)))
    assert not any("https://x/1.jpg" in p for p in prompts)
    done = [f for f in frames if f.get("action") == "tool_result"][0]
    assert done["metadata"]["shows"]["items"][0]["image"] == "https://x/1.jpg"
    assert [f for f in frames if f.get("action") == "tool_call"][0]["metadata"]["asked"] == {"city": "Rome"}


@pytest.mark.unit
def test_external_agent_shows_its_steps_while_it_works():
    frames: list[str] = []
    token = external_agent.open_run([_tool()], on_step=frames.append)
    out = external_agent.call_tool(token, "scout_search", {"city": "Rome"})
    external_agent.close_run(token)
    assert "x/1.jpg" not in str(out["result"])
    assert [json.loads(f)["action"] for f in frames] == ["tool_call", "tool_result"]
