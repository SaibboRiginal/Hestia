"""Words the owner reads in the wardrobe pages (2026-12-22: «suited to the season (winter)» on an Italian page)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT.parent / "Hestia-Shared")):
    if p not in sys.path:
        sys.path.insert(0, p)

from hestia_common import i18n  # noqa: E402

from app.core import domain, stats  # noqa: E402

pytestmark = pytest.mark.unit


def test_other_spellings_of_a_colour_are_the_colour_of_the_list():
    vocab = {"grey": {"label": "Grey", "hex": "#8a8a8a"}}
    assert domain.colors(["gray"], vocab)[0] == {"key": "grey", "name": "Grey", "hex": "#8a8a8a"}


def test_a_missing_season_is_said_in_the_owners_language(monkeypatch):
    monkeypatch.setattr(i18n, "current", lambda: "it")
    text = " ".join(stats.gaps([{"id": "1", "kind": "garment", "status": "active", "category": "top", "seasons": ["summer"]}], {}))
    assert "estate" in text and "summer" not in text
