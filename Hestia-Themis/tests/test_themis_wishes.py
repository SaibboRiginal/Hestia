"""«Ask for it in words»: the model's choice becomes old → new, checked like a hand-made change; nothing is saved."""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core import wishes
from hestia_common.i18n import t as tr

pytestmark = pytest.mark.unit

ITEMS = [
    {"key": "athena.talk.max_per_day", "label": "How many times a day", "type": "int", "min": 0, "max": 6, "value": 2, "help": ""},
    {"key": "oracle.chat.tone", "label": "Tone", "type": "enum", "value": "warm",
     "options": [{"value": "warm", "label": "Warm"}, {"value": "direct", "label": "Direct"}]},
    {"key": "oracle.providers", "label": "Providers", "type": "object", "value": {}},
    {"key": "hub.timeout", "label": "Timeout", "type": "int", "value": 5, "technical": True},
]


class Brain:
    def __init__(self, answer): self.answer, self.prompt = answer, ""

    def ok(self, service, method, path, body=None, timeout=0):
        assert (service, path, body["use_case"]) == ("oracle", "api/llm/generate", "themis.wishes")
        self.prompt = body["prompt"]
        return {"response": self.answer if isinstance(self.answer, str) else json.dumps(self.answer)}


def test_words_become_old_and_new():
    brain = Brain('```json\n{"changes":[{"key":"athena.talk.max_per_day","value":"1"}]}\n```')
    got = wishes.understand(brain, ITEMS, "write to me less")
    assert got == {"kind": "change", "changes": [{"key": "athena.talk.max_per_day", "label": tr("How many times a day"), "before": 2, "value": 1}]}
    assert "oracle.providers" not in brain.prompt and "hub.timeout" not in brain.prompt


@pytest.mark.parametrize("change", [
    {"key": "athena.talk.max_per_day", "value": 99}, {"key": "invented.key", "value": 1}, {"key": "hub.timeout", "value": 1},
    {"key": "athena.talk.max_per_day", "value": 2}, {"key": "oracle.chat.tone", "value": "rude"}])
def test_what_the_model_gets_wrong_is_never_shown(change):
    assert wishes.understand(Brain({"changes": [change]}), ITEMS, "something else") == {"kind": "none"}


def test_choices_of_the_client_count_too():
    local = [{"key": "client.theme", "label": "Colours", "value": "light", "options": [{"value": "light", "label": "Light"}, {"value": "dark", "label": "Dark"}]}]
    got = wishes.understand(Brain({"changes": [{"key": "client.theme", "value": "dark"}]}), ITEMS, "dark, please", local)
    assert got["changes"][0]["value"] == "dark"


def test_hours_belong_to_the_agenda():
    assert wishes.understand(Brain({"agenda": True}), ITEMS, "nothing after nine in the evening") == {"kind": "agenda"}


def test_an_answer_without_json_is_an_error():
    with pytest.raises(ValueError):
        wishes.understand(Brain("I don't know"), ITEMS, "something")
