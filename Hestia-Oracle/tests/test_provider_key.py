"""The key of a model provider is typed on its card (docs/work/2026-12-22-connections-review): saved by Hephaestus,
never written by hand, never returned. No network: the writer is replaced. Markers: unit, api"""
import os

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit


def test_key_saved_removed_and_unknown_provider_refused(monkeypatch):
    import main
    from hestia_common import connections
    sent = []

    def send(module, envs, hub_api_url=None):
        sent.append((module, dict(envs)))
        for k, v in envs.items():
            monkeypatch.setenv(k, v)

    monkeypatch.setattr(connections, "send_keys", send)
    out = main.ui_models_provider_key("deepseek", {"key": " Bearer sk-1 "})
    assert out == {"status": "ok", "key_set": True} and sent == [("oracle", {"ORACLE_KEY_DEEPSEEK": "sk-1"})]
    assert main.ui_models_provider_key("deepseek", {"key": ""})["key_set"] is False
    with pytest.raises(HTTPException) as err:
        main.ui_models_provider_key("nobody", {"key": "x"})
    assert err.value.status_code == 404 and len(sent) == 2


def test_an_emptied_line_removes_the_key_after_a_restart(tmp_path, monkeypatch):
    from hestia_common import env_keys
    monkeypatch.setenv("ORACLE_KEY_OLD", "from-the-container")
    (tmp_path / ".env").write_text("ORACLE_KEY_OLD=\n", encoding="utf-8")
    assert env_keys.reload(tmp_path / ".env", "ORACLE_KEY_") == [] and "ORACLE_KEY_OLD" not in os.environ
