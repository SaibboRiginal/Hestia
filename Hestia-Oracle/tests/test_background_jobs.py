"""What the assistant does in the background: the jobs, their words, what stays out
(docs/work/2027-01-01-what-i-am-doing). No network."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

from core.services import background_jobs as bg, llm_bus, llm_chains


class _Agent:
    plan: dict = {}

    def __init__(self, role_prompt="", provider="", model_name="", thinking=False, label=""):
        self.provider_name, self.model_name, self.thinking = provider, model_name, thinking

    def _run(self):
        out = _Agent.plan.get(self.model_name, "ok")
        if isinstance(out, Exception):
            raise out
        return out() if callable(out) else out

    def ask(self, prompt, thinking=None):
        return self._run()

    def ask_with_tools(self, prompt, tools, thinking=None):
        return self._run()

    def embed(self, text):
        return [0.1]

    def ask_stream(self, prompt):
        yield from ("Three ", "rooms")


@pytest.fixture
def sent(monkeypatch):
    """Two models, and what goes to Archive (read back from the same list)."""
    bg.reset()
    _Agent.plan = {}
    rows: list[dict] = []
    monkeypatch.setattr("agents.universal_agent.UniversalAgent", _Agent)
    monkeypatch.setattr(llm_chains, "step_thinking", lambda step, raw: False)
    monkeypatch.setattr(llm_chains, "usable", lambda *_a, **_k: [
        (0, {"provider": "ollama", "model": "one"}), (1, {"provider": "ollama", "model": "two"})])
    monkeypatch.setattr(llm_chains, "wait_card", lambda *_a, **_k: None)
    monkeypatch.setattr(bg, "_send", rows.extend)
    monkeypatch.setattr(bg, "_push", lambda row: bg._send([row]))
    monkeypatch.setattr(bg, "_stored", lambda **q: [r for r in rows if not q.get("job") or r["job"] == q["job"]])
    yield rows
    bg.reset()


def _ask(text="read this", use_case="scout.listings"):
    return llm_chains.ChainAgent(use_case).ask(text)


@pytest.mark.unit
class TestWhatIsRecorded:
    def test_question_steps_and_answer(self, sent):
        _Agent.plan = {"one": RuntimeError("boom"), "two": "Three rooms"}
        assert _ask() == "Three rooms"
        [job] = bg.day()["jobs"]
        assert (job["status"], job["model"], job["said"]) == ("done", "ollama/two", "Three rooms")
        [x] = bg.conversation(job["id"])["exchanges"]
        assert (x["asked"], x["answer"]) == ("read this", "Three rooms")
        assert x["steps"][0]["kind"] == "failed" and "one" in x["steps"][0]["text"]

    def test_the_owners_chat_and_the_vectors_stay_out(self, sent):
        with llm_bus.priority(llm_bus.CHAT):
            _ask()
        llm_chains.ChainAgent("oracle.embedding").embed("x")
        assert sent == [] and bg.now()["rev"] == 0

    def test_a_module_asking_for_the_owner_is_there(self, sent):
        with llm_bus.priority(llm_bus.CHAT), bg.module_call():
            _ask()
        assert len(sent) == 1

    def test_calls_close_together_are_one_job(self, sent):
        _ask(), _ask()
        _ask(use_case="athena.recap")
        assert sorted(j["calls"] for j in bg.day()["jobs"]) == [1, 2]
        for job in bg._last.values():
            job[2] -= bg.GAP_S + 1
        _ask()
        assert len(bg.day()["jobs"]) == 3

    def test_all_failed_says_why_and_when_it_went_well_later(self, sent):
        _Agent.plan = {"one": RuntimeError("boom"), "two": RuntimeError("boom")}
        with pytest.raises(llm_chains.ChainExhausted):
            _ask()
        [job] = bg.day()["jobs"]
        assert job["status"] == "failed" and job["detail"] and "RuntimeError" not in job["detail"]
        _Agent.plan = {}
        for j in bg._last.values():
            j[2] -= bg.GAP_S + 1
        time.sleep(0.01)
        _ask()
        good, bad = bg.day()["jobs"]
        assert good["status"] == "done" and bad["again"]["id"] == good["id"]

    def test_the_tools_a_model_asks_for_are_steps(self, sent):
        _Agent.plan = {"one": {"text": "", "reasoning_content": "I need the day", "tool_calls": [{"name": "day_view", "params": {"day": "today"}}]}}
        llm_chains.ChainAgent("oracle.general").ask_with_tools("go", [])
        [x] = bg.conversation(bg.day()["jobs"][0]["id"])["exchanges"]
        assert x["thought"] == "I need the day" and x["steps"][0]["kind"] == "tool" and "day_view" in x["steps"][0]["more"]

    def test_a_stream_is_one_exchange(self, sent):
        assert "".join(llm_chains.ChainAgent("oracle.general").ask_stream("go")) == "Three rooms"
        assert sent[0]["words"]["answer"] == "Three rooms" and sent[0]["outcome"] == "ok"


@pytest.mark.unit
class TestRunningNow:
    def test_it_is_seen_while_it_writes(self, sent):
        seen = {}

        def answer():
            bg.piece("Three ro")
            running = bg.now()["running"]
            seen.update(running=running, open=bg.now(running[0]["id"])["open"])
            return "Three rooms"
        _Agent.plan = {"one": answer}
        _ask()
        assert seen["running"][0]["status"] == "running" and seen["running"][0]["ended_at"] is None
        assert seen["open"][0]["answer"] == "Three ro"
        assert bg.now()["running"] == [] and bg.now()["rev"] == 1

    def test_an_answer_begun_again_does_not_pile_up(self, sent):
        def answer():
            bg.piece("half")
            bg.state(bg.RUNNING)
            bg.piece("whole")
            return next(iter(bg._running.values())).text
        _Agent.plan = {"one": answer}
        assert _ask() == "whole"

    def test_a_routine_is_one_job_with_its_name(self, sent):
        def turn():
            yield _ask(use_case="oracle.general")
            yield _ask(use_case="oracle.reasoning")
        list(bg.bind(turn(), {"kind": "routine", "level": "routine", "label": "Monday listings"}))
        [job] = bg.day()["jobs"]
        assert job["name"] == "Monday listings" and job["calls"] == 2
        assert list(bg.bind(iter("ab"), {"level": "user"})) == ["a", "b"]


@pytest.mark.unit
class TestKeeping:
    def test_what_archive_refused_leaves_with_the_next(self, monkeypatch):
        bg.reset()
        got, down = [], [True]

        def send(rows):
            if down[0]:
                raise RuntimeError("down")
            got.extend(rows)
        monkeypatch.setattr(bg, "_send", send)
        bg._pending.append({"uid": "a"})
        bg.flush()
        assert got == [] and len(bg._pending) == 1
        down[0] = False
        bg._pending.append({"uid": "b"})
        bg.flush()
        assert [r["uid"] for r in got] == ["a", "b"] and not bg._pending
        bg.reset()

    def test_without_archive_memory_answers_and_says_it(self, sent, monkeypatch):
        _ask()
        monkeypatch.setattr(bg, "_stored", lambda **_q: None)
        got = bg.day()
        assert got["missing"] and len(got["jobs"]) == 1
        yesterday = datetime.now().astimezone().date() - timedelta(days=1)
        assert bg.day(yesterday)["jobs"] == []

    def test_words_gone_the_fact_stays(self, sent, monkeypatch):
        _ask()
        bg._kept.clear()
        sent[0].update(words=None, said=None)
        [x] = bg.conversation(sent[0]["job"])["exchanges"]
        assert x["kept"] is False and x["model"] == "ollama/one"

    def test_the_tool_for_the_chat(self, sent):
        _ask()
        assert bg.tool()["display"]["items"] and bg.tool()["jobs"][0]["status"] == "done"
