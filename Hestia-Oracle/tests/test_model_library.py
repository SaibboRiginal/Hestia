"""Any local model searched and measured before downloading (docs/work/2026-12-24-any-local-model). No network: the
public pages are short copies of their real markup."""
from __future__ import annotations

import pytest

from core.services import llm_providers, llm_setup, model_library as lib

pytestmark = pytest.mark.unit

PI = {"ram_gb": 3.7, "vram_gb": 0, "free_gb": 15}


def _row(path, text="", labels=(), extra=""):
    spans = "".join(f'<span class="x">{w}</span>' for w in labels)
    return f'<li class="b"><a href="{path}"><h2 title="x"><span>x</span></h2>{spans}<p class="t">{text}</p>{extra}</a></li>'


SEARCH = ('<link href="/public/icon.png"><ul>'
          + _row("/library/all-minilm", "Small &amp; quick", ("embedding", "22m", "33m"),
                 '<span title="4,200,000 downloads"><svg></svg><span >4.2M</span></span>')
          + _row("/library/big-cloud", "Only there", ("tools", "cloud"),
                 '<span title="Context window"><svg></svg><span >1M</span></span>')
          + _row("/library/qwen3", "Chats", ("tools", "thinking", "0.6b", "8b"))
          + _row("/library/huge", "Chats", ("tools", "70b"))
          + _row("/someone/bge-reranker", "", ()) + _row("/use-cases/coding", "", ()) + "</ul>")

TAGS = "".join(f'<div><a href="/library/qwen3:{tag}"><span>qwen3:{tag}</span><span>{digest}</span> • {size} • 40K context window</a></div>'
               for tag, digest, size in (("latest", "500a1f067a9f", "5.2GB"), ("0.6b", "7df6b6e09427", "523MB"),
                                         ("8b", "500a1f067a9f", "5.2GB"), ("235b", "aaaaaaaaaaaa", "142GB"),
                                         ("max-cloud", "bbbbbbbbbbbb", "")))


class _Resp:
    def __init__(self, status=200, text="", data=None):
        self.status_code, self.text, self._data, self.ok = status, text, data, status < 400

    def json(self):
        return self._data

    def raise_for_status(self):
        pass


@pytest.fixture(autouse=True)
def web(monkeypatch):
    """The public pages, by address; anything else does not exist."""
    pages = {f"{lib.OLLAMA}/search": _Resp(text=SEARCH), f"{lib.OLLAMA}/library/qwen3/tags": _Resp(text=TAGS),
             f"{lib.HUGGINGFACE}/api/models": _Resp(data=[
                 {"id": "org/e5-GGUF", "tags": ["gguf"], "pipeline_tag": "sentence-similarity"},
                 {"id": "org/Chatty-GGUF", "tags": ["gguf"], "pipeline_tag": "text-generation"}])}
    monkeypatch.setattr(lib, "_get", lambda url, params=None, headers=None: pages.get(url, _Resp(404)))
    lib._cache.clear()
    return pages


@pytest.mark.parametrize("typed, name", [
    ("bge-m3", "bge-m3"), (" qwen3:0.6b ", "qwen3:0.6b"), ("ollama pull bge-m3", "bge-m3"),
    ("https://ollama.com/library/bge-m3", "bge-m3"), ("ollama.com/jina/embeddings:latest", "jina/embeddings:latest"),
    ("https://huggingface.co/org/Repo-GGUF/tree/main", "hf.co/org/Repo-GGUF"), ("hf.co/org/repo:Q4_K_M", "hf.co/org/repo:Q4_K_M"),
    ("a model for italian", ""), ("../../etc/passwd", ""), ("http://192.168.1.1/x/y/z", ""), ("", "")])
def test_a_name_is_recognised_however_it_is_written(typed, name):
    assert lib.clean_name(typed) == name


def test_search_page_is_read_without_mistaking_downloads_for_sizes():
    rows = {r["name"]: r for r in lib.parse_search(SEARCH)}
    assert rows["all-minilm"] == {"name": "all-minilm", "text": "Small & quick", "use": "embedding", "sizes": ["22m", "33m"],
                                  "source": "ollama"}
    assert "big-cloud" not in rows and "use-cases/coding" not in rows      # nothing to download there
    assert rows["someone/bge-reranker"]["use"] == "other"                  # sorts results: neither chat nor memory


def test_search_keeps_the_use_and_adds_hugging_face():
    memory = [r["name"] for r in lib.search("small models", "embedding")["models"]]
    assert memory == ["all-minilm", "hf.co/org/e5-GGUF"]
    chat = [r["name"] for r in lib.search("small models", "chat")["models"]]
    assert chat == ["qwen3", "huge", "hf.co/org/Chatty-GGUF"]


def test_without_text_the_models_too_heavy_are_left_out():
    assert [r["name"] for r in lib.search("", "chat", hw=PI)["models"]] == ["qwen3"]
    assert "huge" in [r["name"] for r in lib.search("huge", "chat", hw=PI)["models"]]      # asked by name: always there


def test_an_exact_name_comes_first_even_for_the_other_use():
    first = lib.search("all-minilm", "chat")["models"][0]
    assert first["name"] == "all-minilm" and first["exact"] and first["use"] == "embedding"


def test_a_name_that_does_not_exist_is_said_at_once(web):
    web[f"{lib.OLLAMA}/search"] = _Resp(text="<ul></ul>")
    web[f"{lib.HUGGINGFACE}/api/models"] = _Resp(data=[])
    out = lib.search("not-there", "embedding")
    assert out["models"] == [] and "not-there" in out["detail"]
    with pytest.raises(lib.LibraryError):
        lib.versions("not-there")


def test_one_place_down_leaves_the_other(web):
    web[f"{lib.OLLAMA}/search"] = _Resp(503)
    out = lib.search("small models", "embedding")
    assert [r["name"] for r in out["models"]] == ["hf.co/org/e5-GGUF"] and out["detail"] == ""


def test_versions_say_size_and_fit_and_name_the_same_file_once():
    out = lib.versions("qwen3", "chat", PI)
    got = [(v["model"], v["size_gb"], v["fit"]) for v in out["versions"]]
    assert got == [("qwen3:0.6b", 0.52, "ok"), ("qwen3:8b", 5.2, "heavy"), ("qwen3:235b", 142.0, "disk")]
    assert lib.versions("qwen3:8b", "chat", PI)["versions"][0]["tag"] == "8b"       # the one typed comes first


def test_a_version_missing_from_the_page_is_read_from_the_registry(web):
    web[f"{lib.REGISTRY}/v2/library/qwen3/manifests/odd"] = _Resp(data={"layers": [
        {"mediaType": "application/vnd.ollama.image.model", "size": 700_000_000}, {"mediaType": "x.params", "size": 100}]})
    assert lib.versions("qwen3:odd")["versions"][0] == {"model": "qwen3:odd", "tag": "odd", "size_gb": 0.7,
                                                        "default": False, "fit": ""}
    with pytest.raises(lib.LibraryError):
        lib.versions("qwen3:nope")


def test_hugging_face_files_become_versions(web):
    web[f"{lib.HUGGINGFACE}/api/models/org/Pix-GGUF/tree/main"] = _Resp(data=[
        {"path": "README.md", "size": 1}, {"path": "Pix-Q8_0.gguf", "size": 300_000_000}, {"path": "Pix-UD-Q4_K_XL.gguf", "size": 200_000_000},
        {"path": "mmproj-F16.gguf", "size": 900_000_000}, {"path": "Pix-F16-00001-of-00002.gguf", "size": 9}])
    web[f"{lib.HUGGINGFACE}/v2/org/Pix-GGUF/manifests/UD-Q4_K_XL"] = _Resp(data={"layers": [
        {"mediaType": "application/vnd.ollama.image.model", "size": 200_000_000},
        {"mediaType": "application/vnd.ollama.image.projector", "size": 900_000_000}]})
    out = lib.versions("hf.co/org/Pix-GGUF", "chat")
    # the part that sees pictures is downloaded too: it counts
    assert [(v["model"], v["size_gb"]) for v in out["versions"]] == [("hf.co/org/Pix-GGUF:UD-Q4_K_XL", 1.1), ("hf.co/org/Pix-GGUF:Q8_0", 1.2)]


@pytest.mark.parametrize("size, hw, want", [
    (0.64, PI, "ok"), (4.7, PI, "heavy"), (30, PI, "disk"), (5.2, {"ram_gb": 64, "vram_gb": 16}, "ok"),
    (19, {"ram_gb": 64, "vram_gb": 16}, "slow"), (1, {}, ""), (1, None, "")])
def test_fit(size, hw, want):
    assert lib.fit(size, hw) == want


def test_recommended_only_what_suits_the_computer(monkeypatch):
    memory = [r["model"] for r in lib.recommended("embedding", PI)]
    assert memory[0] == "embeddinggemma:300m-qat-q4_0" and "bge-m3:567m" not in memory
    for pc in ({"ram_gb": 16, "vram_gb": 0, "free_gb": 200}, {"ram_gb": 64, "vram_gb": 16, "free_gb": 200}):
        assert lib.recommended("embedding", pc)[0]["model"] == "embeddinggemma:300m"
    assert "qwen3-embedding:8b" in [r["model"] for r in lib.recommended("embedding", pc)]    # offered, never first
    assert lib.recommended("chat", PI) == []                   # 4 GB: no chat model is worth recommending
    assert llm_setup.recommend(0, 3.7)["model"] == "" and llm_setup.recommend(16, 64)["model"] == "qwen3:14b"


# ── Download ────────────────────────────────────────────────────────────────

class _Tags:
    status_code, ok = 200, True

    def __init__(self, names):
        self.names = names

    def json(self):
        return {"models": [{"name": n} for n in self.names]}


@pytest.fixture
def ollama(monkeypatch):
    import requests
    here: list[str] = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Tags(here))
    monkeypatch.setattr(llm_providers, "get", lambda name: {"type": "ollama"} if name == "ollama" else None)
    monkeypatch.setattr(llm_providers, "type_of", lambda name: "ollama")
    monkeypatch.setattr(llm_providers, "url", lambda name: "http://localhost:11434")
    added = []

    class _Jobs:
        def add(self, *args, **kw):
            added.append((args, kw))
            return {"id": args[0], "state": "queued"}
    monkeypatch.setattr(llm_setup, "downloads", lambda: _Jobs())
    return here, added


def test_pull_goes_to_the_ollama_chosen(ollama):
    here, added = ollama
    assert llm_setup.pull("https://ollama.com/library/bge-m3", use="embedding")["id"] == "ollama:bge-m3"
    out = llm_setup.pull("bge-m3", "ollama-192-168-1-20", "http://192.168.1.20:11434")
    assert out["id"] == "ollama@ollama-192-168-1-20:bge-m3" and added[1][0][3]["base"] == "http://192.168.1.20:11434"
    for bad in ("", "http://192.168.1.20:22", "https://192.168.1.20:11434", "http://192.168.1.20:x", "http://a b:11434"):
        assert llm_setup.pull("bge-m3", "elsewhere", bad)["ok"] is False


def test_a_model_deleted_by_hand_is_downloaded_again(tmp_path):
    from hestia_common.downloads import Downloads
    runs = []
    jobs = Downloads("t", state_path=tmp_path / "d.json")
    jobs.source("s", lambda job: runs.append(job.id))
    jobs.add("a", "A", "s"), jobs.wait("a", 5)
    jobs.add("a", "A", "s"), jobs.wait("a", 5)
    assert runs == ["a"]
    jobs.add("a", "A", "s", again=True), jobs.wait("a", 5)
    assert runs == ["a", "a"]


def test_a_downloaded_model_of_the_wrong_kind_is_said(monkeypatch):
    monkeypatch.setattr(llm_providers, "ollama_caps", lambda *a: {"completion"})
    import requests
    assert "smollm2" in llm_setup._unsuited("http://o", "smollm2", "embedding")
    monkeypatch.setattr(requests, "post", lambda *a, **k: _Resp(500, "Unable to generate parser"))
    monkeypatch.setattr(llm_providers, "ollama_caps", lambda *a: {"embedding"})
    assert "nemo" in llm_setup._unsuited("http://o", "nemo", "embedding")      # downloaded, but it does not start
    monkeypatch.setattr(llm_providers, "ollama_caps", lambda *a: {"completion"})
    assert llm_setup._unsuited("http://o", "smollm2", "chat") == "" and llm_setup._unsuited("http://o", "smollm2", "") == ""


# ── Vectors of any width ────────────────────────────────────────────────────

def test_vectors_of_any_width_fill_the_archive_column():
    from agents.universal_agent import _fit_embedding
    short_a, short_b = _fit_embedding([3.0, 4.0] * 192), _fit_embedding([4.0, 3.0] * 192)
    assert len(short_a) == 768 and sum(x * y for x, y in zip(short_a, short_b)) == pytest.approx(24 / 25)   # as before
    assert len(_fit_embedding([1.0] * 1024)) == 768 and _fit_embedding([]) == []
    same = [0.5] * 768
    assert _fit_embedding(same) == same


def test_a_model_not_on_the_computer_is_not_available(monkeypatch):
    """Raspberry 2026-12-24: Ollama answered but had no memory model, and the chain said «available» (404 on every call)."""
    import requests
    monkeypatch.setattr(llm_providers, "get", lambda name: {"name": name, "type": "ollama", "url": "http://o"})
    monkeypatch.setattr(llm_providers, "url", lambda name: "http://o")
    rows = [{"name": "bge-m3:567m"}, {"name": "gemma:latest"}]
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp(data={"models": rows}))
    llm_providers.forget_installed()
    assert llm_providers.available("ollama", "bge-m3:567m")[0] and llm_providers.available("ollama", "gemma")[0]
    ok, why = llm_providers.available("ollama", "qwen3-embedding:0.6b")
    assert not ok and "qwen3-embedding:0.6b" in why
    rows.append({"name": "qwen3-embedding:0.6b"})
    llm_providers.forget_installed()                       # what a finished download does
    assert llm_providers.available("ollama", "qwen3-embedding:0.6b")[0]

    def down(*a, **k):
        raise requests.ConnectionError("off")
    monkeypatch.setattr(requests, "get", down)
    llm_providers.forget_installed()
    assert llm_providers.available("ollama", "anything")[0]   # not known: tried, as before
    llm_providers.forget_installed()
