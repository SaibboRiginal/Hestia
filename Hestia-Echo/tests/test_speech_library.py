"""Any listening model and any voice, searched and downloaded (docs/work/2026-12-24-any-local-model). No network."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core import speech_library as lib
from app.core import standards
from hestia_common.downloads import Downloads

pytestmark = pytest.mark.unit

VOICE = "someone/italian-voices/Aurora/it_IT-aurora-medium.onnx"
TREES = {
    "someone/italian-voices": {"Aurora/it_IT-aurora-medium.onnx": 63_000_000, "Aurora/it_IT-aurora-medium.onnx.json": 7_000,
                               "lonely.onnx": 5},
    "someone/whisper-it-ct2": {"model.bin": 480_000_000, "config.json": 2_000, "tokenizer.json": 2_000_000, "README.md": 9},
    "openai/whisper-tiny": {"model.safetensors": 1, "config.json": 1},
}
FOUND = [
    {"id": "Systran/faster-whisper-small", "pipeline_tag": "automatic-speech-recognition", "siblings": [{"rfilename": "model.bin"}]},
    {"id": "someone/whisper-it-ct2", "siblings": [{"rfilename": "model.bin"}]},
    {"id": "someone/translator-ct2", "pipeline_tag": "translation", "siblings": [{"rfilename": "model.bin"}]},
]


class _Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.ok = body, status, status < 400

    def json(self):
        return self.body


@pytest.fixture(autouse=True)
def site(monkeypatch, tmp_path):
    lib._cache.clear()

    def get(path, params=None):
        if path == "api/models":
            return _Resp(FOUND)
        tree = TREES.get(path.removeprefix("api/models/").removesuffix("/tree/main"))
        return _Resp([{"type": "file", "path": p, "size": s} for p, s in tree.items()]) if tree else _Resp({}, 404)
    monkeypatch.setattr(lib, "_get", get)
    monkeypatch.setattr(standards, "MODELS_DIR", tmp_path)


@pytest.fixture
def manager(monkeypatch):
    d = Downloads("echo")

    def files(job):
        for f in job.params["files"]:
            Path(f["dest"]).parent.mkdir(parents=True, exist_ok=True)
            Path(f["dest"]).write_text(json.dumps({"espeak": {"voice": "it"}}))
    d.source("files", files)
    monkeypatch.setattr(standards, "DOWNLOADS", d)
    monkeypatch.setattr(lib, "official_voices", lambda models: [])
    return d


@pytest.mark.parametrize("typed,repo", [("someone/whisper-it-ct2", "someone/whisper-it-ct2"), ("small", ""), ("../x/y", ""),
                                        ("https://huggingface.co/someone/whisper-it-ct2/tree/main", "someone/whisper-it-ct2")])
def test_names(typed, repo):
    assert lib.clean_repo(typed) == repo


def test_search_shows_only_what_echo_can_run():
    assert [m["name"] for m in lib.search("whisper", "listen")["models"]] == ["someone/whisper-it-ct2"]   # «small» is in the list already
    said = lib.search("openai/whisper-tiny", "listen")
    assert "openai/whisper-tiny" in said["detail"] and not any(m.get("exact") for m in said["models"])
    assert lib.search("someone/whisper-it-ct2", "listen")["models"][0]["exact"]


def test_versions_with_size_and_fit():
    pi = {"ram_gb": 3.7, "vram_gb": 0, "free_gb": 15}
    [one] = lib.versions("someone/whisper-it-ct2", "listen", pi)["versions"]
    assert one["size_gb"] == 0.48 and one["fit"] == "ok"
    assert [v["model"] for v in lib.versions("someone/italian-voices", "voice")["versions"]] == [VOICE]
    with pytest.raises(lib.LibraryError):
        lib.versions("nobody/nothing", "voice")


def test_a_voice_downloaded_is_in_the_list_with_its_language(manager, tmp_path):
    lib.download(manager, tmp_path, VOICE, "voice")
    assert manager.wait(lib.job_id(VOICE), 5)["state"] == "done"
    row = next(v for v in standards.Piper().voices({}, "it") if v["id"] == VOICE)
    assert row == {"id": VOICE, "label": "Aurora", "lang": "it"}
    assert standards.Piper()._download(VOICE).exists()
    assert standards.prefetch("piper", voice=VOICE) == []                       # nothing left to fetch


def test_a_listening_model_lost_is_downloaded_again(manager, tmp_path):
    place = lib.ensure(manager, tmp_path, "someone/whisper-it-ct2", "listen", 5)
    assert (place / "model.bin").exists() and not (place / "README.md").exists()
    (place / "model.bin").unlink()
    assert (lib.ensure(manager, tmp_path, "someone/whisper-it-ct2", "listen", 5) / "model.bin").exists()
    assert "someone/whisper-it-ct2" in [m["id"] for m in standards.WhisperLocal().models({})]


@pytest.mark.parametrize("name", ["../../etc/x.onnx", "a/b/../../c.onnx", "someone/italian-voices/lonely.onnx", "someone/italian-voices/README.md"])
def test_strange_names_are_refused(manager, tmp_path, name):
    with pytest.raises(lib.LibraryError):
        lib.download(manager, tmp_path, name, "voice")
    assert manager.list() == []


def test_same_person_with_two_qualities_is_told_apart(manager, monkeypatch):
    monkeypatch.setattr(lib, "official_voices", lambda models: [{"id": f"it_IT-serena-{q}"} for q in ("high", "medium")])
    labels = [v["label"] for v in standards.Piper().voices({}, "it") if "serena" in v["id"]]
    assert len(set(labels)) == 2 and all(x.startswith("Serena · ") for x in labels)
