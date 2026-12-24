"""Tests for Athena MemoryConsolidator — all methods, mocked external deps."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

# Path setup
_ATHENA_ROOT = Path(__file__).parents[1]
_APP_PATH = _ATHENA_ROOT / "app"
_REPO_ROOT = _ATHENA_ROOT.parent
_SHARED_PATH = _REPO_ROOT / "Hestia-Shared"
for _p in [str(_APP_PATH), str(_SHARED_PATH)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("HUB_API_URL", "http://fake-hub:19001/api")

from core.consolidator import MemoryConsolidator


@pytest.fixture
def consolidator():
    """MemoryConsolidator with requests mocked."""
    with patch("core.consolidator.requests") as mock_req:
        mock_req.get.return_value.status_code = 200
        mock_req.get.return_value.json.return_value = []
        mock_req.post.return_value.status_code = 200
        mock_req.post.return_value.json.return_value = {"response": "{}"}
        mock_req.patch.return_value.status_code = 200
        c = MemoryConsolidator(hub_api_url="http://fake-hub:19001/api")
        c.learning._route = lambda *a, **k: (200, {})      # learning log: no network in unit tests
        yield c


# ═══════════════════════════════════════════════════════════════════════════════
# Scheduling
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestScheduling:
    def test_should_run_during_window(self, monkeypatch):
        """should_run() (Chronos-down fallback) follows the default agenda window."""
        import core.consolidator as consolidator_mod
        monkeypatch.setattr(consolidator_mod, "CONSOLIDATION_WINDOW_DEFAULT", (0, 24))
        c = consolidator_mod.MemoryConsolidator(hub_api_url="http://x")
        assert c.should_run() is True
        monkeypatch.setattr(consolidator_mod, "CONSOLIDATION_WINDOW_DEFAULT", (0, 0))
        assert c.should_run() is False

    def test_needs_consolidation_first_time(self, consolidator):
        """First consolidation for a session should always return True."""
        assert consolidator.needs_consolidation("new-session") is True

    def test_needs_consolidation_too_soon(self, consolidator):
        """After consolidation, shouldn't need it again immediately."""
        consolidator._last_consolidation["s1"] = time.time()
        assert consolidator.needs_consolidation("s1") is False


# ═══════════════════════════════════════════════════════════════════════════════
# Consolidation flow
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestConsolidate:
    def test_consolidate_empty_history(self, consolidator):
        """Empty history should return zero results."""
        result = consolidator.consolidate("empty-session")
        assert result["facts_extracted"] == 0
        assert result["session_id"] == "empty-session"

    def test_an_archive_that_does_not_answer_is_not_an_empty_one(self, consolidator):
        """Tried again later, never a night spent on «nothing known» (which saved again what was known already)."""
        import core.consolidator as module
        module.requests.get.return_value.json.return_value = {"status_code": 503, "payload": {"detail": "starting"}}
        assert consolidator.consolidate("s1").get("failed") is True
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "Mi piace il tè", "timestamp": datetime.now().astimezone().isoformat()}])
        consolidator._analyze_with_oracle = MagicMock()
        assert consolidator.consolidate("s2").get("failed") is True
        consolidator._analyze_with_oracle.assert_not_called()

    def test_consolidate_with_history_and_oracle_response(self, consolidator):
        """History + oracle response should extract facts."""
        # Mock chat history
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "Preferisco gli appartamenti in centro"},
            {"role": "assistant", "content": "Ho salvato la tua preferenza."},
        ])
        # Mock existing memories
        consolidator._fetch_active_memories = MagicMock(return_value=[
            {"id": 1, "fact": "Vecchia preferenza Milano", "weight": 1.0, "created_at": "2020-01-01"},
        ])
        # Mock oracle response
        consolidator._analyze_with_oracle = MagicMock(return_value={
            "facts": [{"fact": "Preferisce appartamenti centro storico", "quote": "preferisco gli appartamenti in centro",
                       "domain": "scout", "confidence": 0.9}],
            "conflicts": [],
            "patterns": [],
            "summary": "Extracted 1 fact.",
        })
        # Mock save
        consolidator._save_memory = MagicMock(return_value=True)

        result = consolidator.consolidate("test-session")

        assert result["facts_extracted"] == 1
        consolidator._save_memory.assert_called()

    def test_consolidate_detects_conflicts(self, consolidator):
        """When oracle detects conflicts, they should be resolved."""
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "In realtà preferisco Roma, non più Milano"},
        ])
        consolidator._fetch_active_memories = MagicMock(return_value=[
            {"id": 5, "fact": "Preferisce Milano", "weight": 1.0},
        ])
        consolidator._analyze_with_oracle = MagicMock(return_value={
            "facts": [{"fact": "Preferisce Roma", "domain": "scout", "confidence": 0.85}],
            "conflicts": [{"old_id": 5, "new_fact": "Preferisce Roma", "resolution": "replace_new"}],
            "patterns": [],
            "summary": "Resolved 1 conflict.",
        })
        consolidator._save_memory = MagicMock(return_value=True)
        consolidator._resolve_conflict = MagicMock()

        result = consolidator.consolidate("test-session")
        assert result["conflicts_detected"] == 1
        consolidator._resolve_conflict.assert_called()

    def test_consolidate_reinforces_patterns(self, consolidator):
        """Repeated patterns should be reinforced."""
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "budget 300k"},
            {"role": "user", "content": "massimo 300000"},
            {"role": "user", "content": "non superare 300k"},
        ])
        consolidator._fetch_active_memories = MagicMock(return_value=[])
        consolidator._analyze_with_oracle = MagicMock(return_value={
            "facts": [],
            "conflicts": [],
            "patterns": [{"fact": "Budget 300k", "occurrences": 3, "domains": ["scout"]}],
            "summary": "Reinforced budget pattern.",
        })
        consolidator._save_memory = MagicMock(return_value=True)
        consolidator._reinforce_pattern = MagicMock()

        result = consolidator.consolidate("test-session")
        assert result["patterns_reinforced"] == 1

    def test_consolidate_handles_oracle_error(self, consolidator):
        """Oracle failure should not crash consolidation."""
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "test"},
        ])
        consolidator._fetch_active_memories = MagicMock(return_value=[])
        consolidator._analyze_with_oracle = MagicMock(return_value=None)

        result = consolidator.consolidate("test-session")
        assert result["facts_extracted"] == 0  # No crash


# ═══════════════════════════════════════════════════════════════════════════════
# Preference decay
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestDecayPreferences:
    def test_decay_old_preferences(self, consolidator):
        """Preferences older than 90 days should be decayed."""
        old = [
            {"id": 1, "fact": "Old pref", "weight": 0.5,
             "created_at": "2020-01-01T00:00:00", "updated_at": None},
            {"id": 2, "fact": "Very old", "weight": 0.15,
             "created_at": "2019-01-01T00:00:00", "updated_at": "2019-06-01T00:00:00"},
        ]
        with patch("core.consolidator.requests") as mock_req:
            mock_req.patch.return_value.status_code = 200
            decayed = consolidator._decay_old_preferences(old)
            assert decayed == 1  # never changed since it was written: it counts too; the low one goes no lower
            assert mock_req.patch.call_args.kwargs["json"] == {"weight": 0.35}     # less important, never taken away

    def test_decay_no_old_preferences(self, consolidator):
        """Recent preferences should not be decayed."""
        # Relative date: a hardcoded one ages past the 90-day window and the test rots.
        fresh = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%S")
        recent = [
            {"id": 1, "fact": "Recent pref", "weight": 1.0,
             "created_at": fresh, "updated_at": fresh},
        ]
        with patch("core.consolidator.requests") as mock_req:
            mock_req.patch.return_value.status_code = 200
            decayed = consolidator._decay_old_preferences(recent)
            assert decayed == 0


# ═══════════════════════════════════════════════════════════════════════════════
# JSON extraction helper
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestExtractJson:
    def test_extract_clean_json(self):
        raw = '{"facts": [], "summary": "ok"}'
        result = MemoryConsolidator._extract_json(raw)
        parsed = json.loads(result)
        assert parsed["summary"] == "ok"

    def test_extract_json_with_surrounding_text(self):
        raw = 'Here is the analysis:\n{"facts": [{"fact": "test"}], "summary": "done"}\nHope this helps.'
        result = MemoryConsolidator._extract_json(raw)
        parsed = json.loads(result)
        assert parsed["facts"][0]["fact"] == "test"

    def test_extract_json_no_braces(self):
        raw = "No JSON here"
        result = MemoryConsolidator._extract_json(raw)
        assert result == raw


# ═══════════════════════════════════════════════════════════════════════════════
# Active sessions
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestActiveSessions:
    def test_get_active_sessions_empty(self, consolidator):
        """No sessions should return empty list."""
        sessions = consolidator.get_active_sessions()
        assert isinstance(sessions, list)

    def test_get_active_sessions_handles_error(self, consolidator):
        """API error should return empty list, not crash."""
        import core.consolidator as mod
        with patch.object(mod.requests, "get", side_effect=Exception("Connection refused")):
            sessions = consolidator.get_active_sessions()
            assert sessions is None      # not «nobody talked»: tried again


# ═══════════════════════════════════════════════════════════════════════════════
# Cindy 8 (docs/work/2026-10-24-whole-cindy-brainstorm W3): quote rule, skip without new turns
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestQuoteAndSkip:
    def test_fact_without_the_owner_words_is_dropped(self, consolidator):
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "Vado in palestra il martedì"}])
        consolidator._fetch_active_memories = MagicMock(return_value=[])
        consolidator._analyze_with_oracle = MagicMock(return_value={
            "facts": [{"fact": "Ama il nuoto", "quote": "adoro nuotare"},
                      {"fact": "Palestra il martedì", "quote": "palestra il martedì"}],
            "conflicts": [], "patterns": []})
        consolidator._save_memory = MagicMock(return_value=True)
        result = consolidator.consolidate("s1")
        assert result["facts_extracted"] == 1 and result["facts_unquoted"] == 1
        assert consolidator._save_memory.call_args.args[1]["fact"] == "Palestra il martedì"

    def test_no_new_owner_message_means_no_model_call(self, consolidator):
        old = (datetime.now() - timedelta(days=30)).isoformat()
        consolidator._fetch_chat_history = MagicMock(return_value=[
            {"role": "user", "content": "ciao", "timestamp": old},
            {"role": "assistant", "content": "ciao", "timestamp": datetime.now().isoformat()}])
        consolidator._analyze_with_oracle = MagicMock()
        result = consolidator.consolidate("s1")
        assert result["skipped"] == "no_new_user_turns"
        consolidator._analyze_with_oracle.assert_not_called()

    def test_quote_matching_ignores_case_and_punctuation(self):
        from core.learning import quote_found
        assert quote_found("Preferisco Roma!", ["in realtà preferisco roma, non Milano"])
        assert not quote_found("odio Roma", ["preferisco roma"])
        assert not quote_found("", ["qualsiasi"])


# ═══════════════════════════════════════════════════════════════════════════════
# Core review 2026-11-27: conflicts and patterns never lose or duplicate memories
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
class TestConflictsAndPatternsSafe:
    def test_conflict_with_unknown_id_retires_nothing(self, consolidator):
        assert consolidator._resolve_conflict({"old_id": 99, "new_fact": "Roma"}, {"5"}, ["Roma"]) is False
        from core import consolidator as mod
        mod.requests.patch.assert_not_called()

    def test_conflict_without_saved_new_fact_keeps_old(self, consolidator):
        """The new fact was dropped (no exact quote): the old memory must stay."""
        assert consolidator._resolve_conflict({"old_id": 5, "new_fact": "Prefers Rome"}, {"5"}, []) is False
        from core import consolidator as mod
        mod.requests.patch.assert_not_called()

    def test_conflict_with_saved_new_fact_retires_old(self, consolidator):
        from core import consolidator as mod
        mod.requests.patch.return_value.content = b""
        assert consolidator._resolve_conflict({"old_id": 5, "new_fact": "Prefers Rome"}, {"5"},
                                              ["Prefers Rome"]) is True
        mod.requests.patch.assert_called_once()

    def test_pattern_raises_weight_of_existing_memory_no_new_memory(self, consolidator):
        from core import consolidator as mod
        mod.requests.patch.return_value.content = b""
        mod.requests.post.reset_mock()
        mems = [{"id": 7, "fact": "Budget 300k", "weight": 0.5}]
        assert consolidator._reinforce_pattern({"fact": "budget 300k", "occurrences": 3}, mems) is True
        assert mod.requests.patch.call_args.kwargs["json"] == {"weight": 0.8}
        mod.requests.post.assert_not_called()      # no «[REINFORCED x3] …» copy

    def test_pattern_without_memory_does_nothing(self, consolidator):
        from core import consolidator as mod
        mod.requests.post.reset_mock()
        assert consolidator._reinforce_pattern({"fact": "Budget 300k", "occurrences": 5}, []) is False
        mod.requests.post.assert_not_called()
        mod.requests.patch.assert_not_called()
