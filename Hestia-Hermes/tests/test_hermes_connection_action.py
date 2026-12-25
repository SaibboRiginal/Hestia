"""A button that links a service (docs/work/2026-12-24-real-test-fixes): the site opens its card, others run the command."""
import pytest

from modules.notifications import normalize_actions, public_actions

pytestmark = pytest.mark.unit


def test_the_card_travels_with_the_command():
    a = normalize_actions([{"text": "Sign in", "command": "link_google", "connection": "hecate.google"}])
    assert a[0]["command"] == "link_google"
    assert public_actions(a) == [{"id": "a0", "label": "Sign in", "style": "default", "connection": "hecate.google"}]


def test_a_wrong_card_is_left_out():
    for bad in ("https://x.example/", "google", "a.b/../c", None):
        assert "connection" not in public_actions(normalize_actions([{"text": "x", "command": "y", "connection": bad}]))[0]
