"""A dictated message put in order (docs/work/2027-01-01-usable-chat)."""
import pytest

from core.services import dictation, llm_chains

SAID = "allora ehm puoi dire a estia di di cercare tre case a milano"      # voice: what an engine hears


def _model(monkeypatch, answer):
    asked = []

    class Agent:
        def ask(self, prompt, thinking=None):
            asked.append(prompt)
            if isinstance(answer, Exception):
                raise answer
            return answer
    monkeypatch.setattr(llm_chains, "agent_for", lambda uc: Agent())
    return asked


@pytest.mark.unit
class TestTidy:
    def test_in_order_with_the_conversation_beside(self, monkeypatch):
        asked = _model(monkeypatch, "Puoi dire a Hestia di cercare tre case a Milano?")
        out = dictation.tidy(SAID, [{"role": "assistant", "content": "<p>Ciao, sono Hestia</p>"}], "Hestia")
        assert out == {"text": "Puoi dire a Hestia di cercare tre case a Milano?", "changed": True, "said": SAID}
        assert "ASSISTANT: Ciao, sono Hestia" in asked[0] and "NAMES: Hestia" in asked[0]

    @pytest.mark.parametrize("answer", [
        "Certo! Ho trovato tre appartamenti interessanti per te, ecco i dettagli completi con prezzi e foto.",
        "", "ok", RuntimeError("no model")])
    def test_his_words_stay_when_it_is_not_the_same_message(self, monkeypatch, answer):
        _model(monkeypatch, answer)
        assert dictation.tidy(SAID) == {"text": SAID, "changed": False, "said": SAID}

    def test_few_words_are_not_sent_to_a_model(self, monkeypatch):
        asked = _model(monkeypatch, "x")
        assert dictation.tidy("sì domani")["text"] == "sì domani" and not asked
