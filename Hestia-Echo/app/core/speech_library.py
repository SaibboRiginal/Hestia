"""Any listening model and any voice, searched and measured before downloading (docs/work/2026-12-24-any-local-model).

The same doors and shapes as Oracle's search of the models, so the same element (``<hxk-models>``) draws both:
- ``listen``: the models Echo's own engine runs (faster-whisper format), read live from Hugging Face. Id = ``owner/model``;
- ``voice``: the official Piper voices are all in the engine's own list (``official_voices``); here come the ones other
  people publish on Hugging Face. Id = ``owner/model/path/of/the/voice.onnx``.
An id says where its files come from, so what gets lost is downloaded again by itself. Only huggingface.co is called.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import requests

from hestia_common import failures
from hestia_common import model_fit
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.speech_library")

SITE = "https://huggingface.co"
OFFICIAL_PIPER = "rhasspy/piper-voices"
TIMEOUT = 12
CACHE_SECONDS = 600
MAX_VERSIONS = 200
_PART = r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"
REPO_RE = re.compile(rf"{_PART}/{_PART}")
#: What ``WhisperModel`` reads from a model's folder.
WHISPER_FILES = re.compile(r"config\.json|preprocessor_config\.json|model\.bin|tokenizer\.json|vocabulary\.[a-z]{3,4}")
#: The same files as the sizes of the engine's own list («small», «medium»…).
_SAME_AS_SIZES = {f"systran/faster-whisper-{s}" for s in ("tiny", "base", "small", "medium", "large-v3")}


class LibraryError(RuntimeError):
    """A reason the owner understands."""


# ── Names and places ────────────────────────────────────────────────────────

def is_repo(name: str) -> bool:
    """A model of Hugging Face (``owner/model…``), not one of the engine's own names."""
    return "/" in name


def clean_repo(text: str) -> str:
    """``owner/model`` in what the owner typed or pasted, the page's address too ('' when there is none)."""
    name = re.sub(r"^https?://", "", str(text or "").strip()).split("?")[0].split("#")[0]
    name = re.sub(r"^(?:www\.)?(?:huggingface\.co|hf\.co)/", "", name)
    repo = "/".join(name.split("/")[:2])
    return repo if REPO_RE.fullmatch(repo) and ".." not in repo else ""


def _checked(name: str) -> tuple[str, str]:
    """``(owner/model, path)`` of an id."""
    repo, path = "/".join(name.split("/")[:2]), "/".join(name.split("/")[2:])
    if not REPO_RE.fullmatch(repo) or ".." in name or "\\" in name or len(name) > 240:
        raise LibraryError(tr("Invalid model name."))
    return repo, path


def whisper_dir(models: Path, name: str) -> Path:
    return models / "whisper-library" / quote(_checked(name)[0], safe="")


def voice_file(models: Path, name: str) -> Path:
    _checked(name)
    return models / "piper-library" / quote(name, safe="")


def on_disk(models: Path, use: str) -> list[str]:
    """The ids downloaded from here, whole."""
    if use == "listen":
        rows = [d.name for d in (models / "whisper-library").glob("*") if (d / "model.bin").exists() and (d / "config.json").exists()]
    else:
        rows = [f.name for f in (models / "piper-library").glob("*.onnx") if f.with_name(f.name + ".json").exists()]
    return sorted(unquote(r) for r in rows)


def voice_label(name: str) -> str:
    """«Aurora» for …/it_IT-aurora-medium.onnx."""
    stem = name.rsplit("/", 1)[-1].removesuffix(".onnx")
    parts = stem.split("-")
    word = parts[1] if re.fullmatch(r"[a-z]{2,3}_[A-Z]{2}", parts[0]) and len(parts) > 1 else stem
    return word.replace("_", " ").replace("-", " ").strip().capitalize() or stem


def voice_language(models: Path, name: str) -> str:
    """From the name, else from the settings that came with the voice."""
    stem = name.rsplit("/", 1)[-1]
    if re.match(r"[a-z]{2,3}_[A-Z]{2}-", stem):
        return stem.split("_")[0]
    try:
        conf = json.loads(voice_file(models, name).with_name(quote(name, safe="") + ".json").read_text(encoding="utf-8"))
        code = str((conf.get("language") or {}).get("code") or (conf.get("espeak") or {}).get("voice") or "")
        return re.split(r"[_-]", code)[0].lower()
    except Exception:
        return ""


# ── Hugging Face ────────────────────────────────────────────────────────────

_cache: dict[str, tuple[float, Any]] = {}


def _get(path: str, params: dict | None = None):
    try:
        return requests.get(f"{SITE}/{path}", params=params, timeout=TIMEOUT)
    except requests.RequestException as exc:
        logger.info("[🔄] event=speech_library_unreachable path=%s error=%s", path, str(exc)[:160])
        raise LibraryError(failures.why(exc, "Hugging Face").text) from exc


def _cached(key: str, make):
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = (now, value)
    return value


def _files(repo: str) -> list[dict[str, Any]]:
    def read():
        resp = _get(f"api/models/{quote(repo)}/tree/main", {"recursive": "true"})
        if resp.status_code in (401, 403, 404):
            raise LibraryError(tr("There is no model called «{0}», or it asks for an account.", repo))
        if not resp.ok:
            raise LibraryError(failures.of_answer(resp.status_code, what="Hugging Face").text)
        return [{"path": str(f.get("path") or ""), "size": int(f.get("size") or 0)} for f in resp.json() or [] if f.get("type") == "file"]
    return _cached(f"files|{repo}", read)


def _search(q: str, use: str) -> list[dict[str, Any]]:
    params = {"filter": "ctranslate2", "search": q} if use == "listen" else {"search": q if "piper" in q.lower() else f"piper {q}".strip()}

    def read():
        resp = _get("api/models", {**params, "sort": "downloads", "limit": 100, "full": "true"})
        if not resp.ok:
            raise LibraryError(failures.of_answer(resp.status_code, what="Hugging Face").text)
        out = []
        for m in resp.json() or []:
            repo = clean_repo(str(m.get("id") or ""))
            names = [str(s.get("rfilename") or "") for s in m.get("siblings") or []]
            if not repo or m.get("gated"):
                continue
            if use == "listen":
                speech = m.get("pipeline_tag") == "automatic-speech-recognition" or "whisper" in repo.lower()
                if not speech or "model.bin" not in names or repo.lower() in _SAME_AS_SIZES:
                    continue
                sizes = []
            else:
                voices = _voices_in(names)
                if not voices or repo == OFFICIAL_PIPER:
                    continue
                sizes = [tr("1 voice") if len(voices) == 1 else tr("{0} voices", len(voices))]
            out.append({"name": repo, "text": "", "use": use, "sizes": sizes, "source": "huggingface"})
        return out
    return _cached(f"search|{use}|{q.lower()}", read)


def _voices_in(names: list[str]) -> list[str]:
    have = set(names)
    return [n for n in names if n.endswith(".onnx") and n + ".json" in have]


def search(q: str = "", use: str = "listen", limit: int = 30) -> dict[str, Any]:
    """``{models: [{name, text, use, sizes, source}], detail}``; a name typed whole comes first."""
    q = " ".join(str(q or "").split())[:120]
    repo = clean_repo(q)
    rows, problem, exact = [], "", None
    try:
        rows = _search(repo.split("/")[1] if repo else q, use)
    except LibraryError as exc:
        problem = str(exc)
    if repo:
        exact = next((r for r in rows if r["name"].lower() == repo.lower()), None)
        if not exact:
            try:
                versions(repo, use)
                exact = {"name": repo, "text": "", "use": use, "sizes": [], "source": "huggingface"}
            except LibraryError as exc:
                problem = str(exc)                     # the reason of the name typed says more than the search's
    if exact:
        rows = [{**exact, "exact": True, "tag": ""}] + [r for r in rows if r["name"] != exact["name"]]
    nothing = tr("No other voice with this name.") if use == "voice" else tr("No model with this name.")
    return {"models": rows[:limit], "detail": problem if repo and not exact else "" if rows else problem or nothing}


def versions(name: str, use: str = "listen", hardware: dict | None = None) -> dict[str, Any]:
    """What can be downloaded of a model: a listening model is one thing, a voice repository has its voices."""
    repo = clean_repo(name)
    if not repo:
        raise LibraryError(tr("Invalid model name."))
    files = _files(repo)
    sizes = {f["path"]: f["size"] for f in files}
    if use == "voice":
        rows = [{"model": f"{repo}/{v}", "tag": v.rsplit("/", 1)[-1].removesuffix(".onnx"), "size_gb": round(sizes[v] / 1e9, 3)}
                for v in _voices_in(list(sizes)) if len(f"{repo}/{v}") <= 200][:MAX_VERSIONS]
        if not rows:
            raise LibraryError(tr("«{0}» has no voice Hestia can use: look for the Piper voices.", repo))
    else:
        if "model.bin" not in sizes or "config.json" not in sizes:
            raise LibraryError(tr("«{0}» is not in the format Hestia listens with: look for its faster-whisper version.", repo))
        total = sum(s for p, s in sizes.items() if WHISPER_FILES.fullmatch(p))
        rows = [{"model": repo, "tag": repo.split("/")[1], "size_gb": round(total / 1e9, 2)}]
    rows = [{**r, "default": len(rows) == 1, "fit": model_fit.fit(r["size_gb"], hardware)} for r in rows]
    rows.sort(key=lambda r: model_fit.FIT_ORDER.index(r["fit"]))
    return {"name": repo, "source": "huggingface", "use": use, "versions": rows}


# ── Download ────────────────────────────────────────────────────────────────

def job_id(name: str) -> str:
    return f"library:{name}"


def download(downloads, models: Path, name: str, use: str) -> dict[str, Any]:
    """Queue the files of an id (all of them already here → a finished job); raises ``LibraryError``."""
    repo, path = _checked(name)
    if use == "voice":
        if not path.endswith(".onnx"):
            raise LibraryError(tr("Invalid model name."))
        dest = voice_file(models, name)
        wanted = {path: dest, path + ".json": dest.with_name(dest.name + ".json")}
        what = tr("Voice {0}", voice_label(name))
    else:
        folder = whisper_dir(models, name)
        wanted = {}
        what = tr("Listening ({0})", repo.split("/")[1])
    if name in on_disk(models, use):
        return {"id": job_id(name), "what": what, "state": "done", "size": 0, "done": 0}
    sizes = {f["path"]: f["size"] for f in _files(repo)}
    if use != "voice":
        versions(repo, use)                            # not the right format: said before downloading
        # the model itself last: the folder counts as whole only with it
        wanted = {p: folder / p for p in sorted(sizes, key=lambda p: p == "model.bin") if WHISPER_FILES.fullmatch(p)}
    missing = [p for p in wanted if p not in sizes]
    if missing:
        raise LibraryError(tr("There is no model called «{0}».", name))
    downloads.files(job_id(name), what, [{"url": f"{SITE}/{quote(repo)}/resolve/main/{quote(p)}", "dest": str(d), "size": sizes[p]}
                                         for p, d in wanted.items()], again=True)
    return downloads.get(job_id(name)) or {}


def ensure(downloads, models: Path, name: str, use: str, timeout: float = 1800) -> Path:
    """The files of an id, downloaded now if they are missing (first use, or somebody cleaned the folder)."""
    place = voice_file(models, name) if use == "voice" else whisper_dir(models, name)
    if name in on_disk(models, use):
        return place
    if downloads is None:
        raise LibraryError(tr("{0}: download not finished", name))
    download(downloads, models, name, use)
    job = downloads.wait(job_id(name), timeout)
    if name not in on_disk(models, use):
        raise LibraryError(job.get("error") or tr("{0}: download not finished", name))
    return place


# ── The official Piper voices ───────────────────────────────────────────────

_official: tuple[float, list[dict]] = (0.0, [])
_reading = threading.Lock()


def official_voices(models: Path) -> list[dict[str, Any]]:
    """Every voice of the Piper project: ``[{id, name, lang, quality}]``, read once a day; without internet the last
    list read, else [] (the engine then shows the ones it knows)."""
    global _official
    with _reading:
        when, rows = _official
        now = time.monotonic()
        if when and now - when < (86400 if rows else 300):
            return rows
        kept = models / "piper" / "voices.json"
        try:
            resp = requests.get(f"{SITE}/{OFFICIAL_PIPER}/resolve/main/voices.json", timeout=5)
            resp.raise_for_status()
            data = resp.json()
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_text(json.dumps(data), encoding="utf-8")
        except Exception as exc:
            logger.warning("[🔄] event=piper_voices_list_failed error=%s fallback=last_list", str(exc)[:160])
            try:
                data = json.loads(kept.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        rows = [{"id": k, "name": str(v.get("name") or k), "lang": str((v.get("language") or {}).get("family") or ""),
                 "quality": str(v.get("quality") or "")} for k, v in data.items() if isinstance(v, dict) and k.count("-") == 2]
        _official = (now, rows)
        return rows
