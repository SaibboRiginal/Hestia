"""Regressions of the three review rounds before 1.1.0 (docs/work/2026-12-23-three-review-rounds)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import test_themis_service as service
from app.core import wishes
from app.core.hub import HubError
from app.core.registry import Registry
from app.core.service import Themis
from app.core.validation import SettingValueError, validate

pytestmark = pytest.mark.unit


def _themis():
    hub = service.FakeArchive()
    t = Themis(hub, Registry())
    t.registry.register("oracle", [{"key": "oracle.chat.tone", "type": "string", "scope": "user", "label": "Tone", "default": "warm"},
                                   {"key": "oracle.limit", "type": "int", "label": "Limit", "default": 3}])
    t.registry.register("webui", [{"key": "webui.density", "type": "string", "scope": "user", "label": "Density", "default": "wide"}])
    t._emit = lambda *a, **k: None
    t._notify_reload = lambda *a, **k: None
    return t, hub


def test_a_number_written_with_the_comma_is_read_and_an_impossible_one_refused():
    assert validate({"type": "float"}, "1,5") == 1.5
    for kind, bad in (("float", "nan"), ("float", float("inf")), ("int", float("inf")), ("float", "infinity")):
        with pytest.raises(SettingValueError):
            validate({"type": kind}, bad)


def test_an_approved_proposal_that_cannot_be_written_waits_again():
    t, hub = _themis()
    pid = t.propose("oracle.limit", 5, proposer="oracle")["proposal_id"]
    whole = hub.call

    def broken(svc, method, path, **kw):
        if path == "api/settings-store/values" and method == "PUT":
            return 500, {}
        return whole(svc, method, path, **kw)
    hub.call = broken
    with pytest.raises(HubError):
        t.decide(pid, True)
    assert hub.props[pid]["status"] == "pending"
    hub.call = whole
    assert t.decide(pid, True)["value"] == 5


def test_undo_from_the_chat_looks_where_the_owners_choice_lives():
    t, _hub = _themis()
    assert t.owner_target("oracle.limit") == ("system", "")
    assert t.owner_target("oracle.chat.tone")[0] == "profile"
    assert t.owner_target("webui.density") == ("client", "webui")


def test_choices_of_a_client_that_are_not_choices_are_left_out():
    row = wishes._candidates([], [{"key": "theme", "label": "Theme", "options": ["dark", {"value": "light", "label": "Light"}]}])["theme"]
    assert wishes._allowed(row)
