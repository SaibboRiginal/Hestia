"""Any local model, searched and measured before downloading (docs/work/2026-12-24-any-local-model).

Hestia keeps no list of models: what exists is read live from where Ollama downloads.
- ``search(q, use)``: the Ollama library (its search page; empty text = the most used ones) and Hugging Face's GGUF
  models. A name typed whole, or the address of a model's page, is recognised even when the search does not list it.
- ``versions(name, use, …)``: every version of a model with its size and whether it suits the computer (``fit``).
Only fixed public hosts are called, with a checked name; the download itself is ``llm_setup.pull``.
"""
from __future__ import annotations

import html
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.model_library")

OLLAMA = "https://ollama.com"
REGISTRY = "https://registry.ollama.ai"
HUGGINGFACE = "https://huggingface.co"
TIMEOUT = 12
MAX_VERSIONS = 60
#: Memory kept for the system and Hestia's own modules (measured on a 4 GB Raspberry Pi: about 2 GB).
RESERVED_GB = 2.2
#: Disk that must stay free after a download.
DISK_MARGIN_GB = 1.5
_PART = r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"
NAME_RE = re.compile(rf"(?:(?:hf\.co|huggingface\.co)/{_PART}/{_PART}|{_PART}/{_PART}|{_PART})(?::{_PART})?")


class LibraryError(RuntimeError):
    """A reason the owner understands."""


# ── Names ───────────────────────────────────────────────────────────────────

def clean_name(text: str) -> str:
    """The Ollama name in what the owner typed or pasted ('' when it is not a name): ``qwen3:4b``, ``user/model``,
    ``hf.co/user/repo:Q4_K_M``, ``ollama pull bge-m3``, ``https://ollama.com/library/bge-m3``."""
    name = re.sub(r"^ollama\s+(?:pull|run)\s+", "", str(text or "").strip())
    name = re.sub(r"^https?://", "", name).split("?")[0].split("#")[0].rstrip("/")
    name = re.sub(r"^www\.", "", name)
    if name.startswith("huggingface.co/"):
        name = "hf.co/" + name.removeprefix("huggingface.co/")
    if name.startswith("hf.co/"):
        name = "/".join(name.split("/")[:3])        # …/tree/main, …/blob/main/file
    name = name.removeprefix("ollama.com/").removeprefix("library/").removesuffix("/tags")
    return name if NAME_RE.fullmatch(name) and ".." not in name else ""


def split_tag(name: str) -> tuple[str, str]:
    base, _, tag = name.partition(":")
    return base, tag


def is_hf(name: str) -> bool:
    return name.startswith("hf.co/")


# ── Reading the public pages ────────────────────────────────────────────────

_cache: dict[str, tuple[float, Any]] = {}
CACHE_SECONDS = 600


def _get(url: str, params: dict | None = None, headers: dict | None = None):
    import requests
    try:
        return requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as exc:
        logger.info("[🔄] event=model_library_unreachable url=%s error=%s", url, str(exc)[:160])
        raise LibraryError(tr("I cannot reach the internet to look for the models: try again shortly.")) from exc


def _cached(key: str, make):
    """Public answers are kept for ten minutes: typing and going back do not ask again."""
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    if len(_cache) > 300:
        _cache.clear()
    _cache[key] = (now, value)
    return value


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]{0,2000}>", " ", fragment))).strip()


def _use_of(words: set[str], name: str) -> str:
    """What a model is for, from the labels of its page, else from its name."""
    from core.services import llm_providers
    if "rerank" in name.lower():
        return "other"
    if "embedding" in words or llm_providers.is_embedding_name(name):
        return "embedding"
    return "chat"


def parse_search(page: str) -> list[dict[str, Any]]:
    """The rows of Ollama's search page: ``{name, text, use, sizes, source}``."""
    out: list[dict[str, Any]] = []
    for block in re.split(r"<li[\s>]", page)[1:]:
        link = re.search(r'href="/(?:library/)?([A-Za-z0-9][\w./-]{0,190})"', block)
        if not link or not re.search(r"<h2", block):
            continue
        name = clean_name(link.group(1))
        if not name or name.startswith("use-cases/") or any(r["name"] == name for r in out):
            continue
        # «10M» downloads and a «1M» context window are not sizes
        block = re.sub(r'title="(?:[\d,.]+ downloads|Context window)".{0,900}?</span></span>', ">", block, flags=re.S)
        text = re.search(r"<p[^>]{0,400}>([^<]{0,1000})</p>", block)
        labels = [_text(s).lower() for s in re.findall(r"<span[^>]{0,400}>([^<]{1,40})</span>", block)]
        sizes = [w for w in labels if re.fullmatch(r"[a-z]?\d+(?:\.\d+)?(?:x\d+(?:\.\d+)?)?[mbk]", w)]
        if "cloud" in labels and not sizes:
            continue                                   # answers only from Ollama's own servers: nothing to download
        out.append({"name": name, "text": _text(text.group(1)) if text else "", "use": _use_of(set(labels), name),
                    "sizes": sizes, "source": "ollama"})
    return out


def _search_ollama(q: str, use: str) -> list[dict[str, Any]]:
    params = {"q": q, **({"c": "embedding"} if use == "embedding" else {})}

    def page(number: int) -> list[dict[str, Any]]:
        resp = _get(f"{OLLAMA}/search", {**params, **({"p": number} if number > 1 else {})})
        if not resp.ok:
            raise LibraryError(tr("The library of the models does not answer: try again shortly."))
        return parse_search(resp.text)

    def read():
        rows = page(1)
        if not q and use == "chat":                    # the first page is mostly models of Ollama's own servers
            try:
                rows += [r for n in (2, 3) for r in page(n)]
            except LibraryError:
                logger.info("[🔄] event=model_library_more_pages_failed kept=%s", len(rows))
        return list({r["name"]: r for r in reversed(rows)}.values())[::-1]
    return _cached(f"search|{use}|{q.lower()}", read)


def _search_hf(q: str) -> list[dict[str, Any]]:
    def read():
        resp = _get(f"{HUGGINGFACE}/api/models", {"filter": "gguf", "search": q, "sort": "downloads", "limit": 30})
        if not resp.ok:
            raise LibraryError(tr("Hugging Face does not answer: try again shortly."))
        out = []
        for m in resp.json() or []:
            name = clean_name(f"hf.co/{m.get('id') or ''}")
            if not name:
                continue
            tags = {str(t) for t in m.get("tags") or []} | {str(m.get("pipeline_tag") or "")}
            embedding = bool(tags & {"embedding", "feature-extraction", "sentence-similarity", "sentence-transformers"})
            words = {"embedding"} if embedding else set()
            out.append({"name": name, "text": "", "use": _use_of(words, name), "sizes": [], "source": "huggingface"})
        return out
    return _cached(f"hf|{q.lower()}", read)


#: Shown first when nothing is typed (their size is read live). The chat ones are the setup's (``llm_setup.CATALOG``).
#: Memory ones: compared on Italian and English memories, 2026-12-24. Not here on purpose: embeddinggemma-2 and granite
#: r2 find everything similar to everything, so every memory would land in every area (``oracle.memory.domain_threshold``).
RECOMMENDED_MEMORY = [
    {"model": "embeddinggemma:300m-qat-q4_0", "size_gb": 0.24, "good": "Light and fast, good in Italian and English."},
    {"model": "embeddinggemma:300m", "size_gb": 0.62, "good": "The same model at full precision."},
    {"model": "qwen3-embedding:0.6b", "size_gb": 0.64, "good": "Reads many languages, needs more memory."},
    {"model": "bge-m3:567m", "size_gb": 1.2, "good": "Many languages, heavier."},
]


def recommended(use: str, hw: dict | None = None, limit: int = 4) -> list[dict[str, Any]]:
    """The recommended models that suit this computer: ``[{model, text, size_gb, fit}]``, best first."""
    from core.services import llm_setup
    if use == "embedding":
        rows = RECOMMENDED_MEMORY
    else:
        rows = list({m["model"]: m for t in reversed(llm_setup.CATALOG) for m in t["chat"]}.values())

    def measure(row: dict) -> dict[str, Any]:
        size = float(row.get("size_gb") or 0)
        try:
            size = versions(row["model"], use)["versions"][0]["size_gb"]
        except LibraryError:
            pass                                       # its page does not answer: the size written in the list
        return {"model": row["model"], "text": tr(row["good"]), "size_gb": size, "fit": fit(size, hw)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        out = [r for r in pool.map(measure, rows) if r["fit"] not in ("heavy", "disk")]
    return sorted(out, key=lambda r: _FIT_ORDER.index(r["fit"]))[:limit]


def _smallest_gb(sizes: list[str]) -> float:
    """About how much the smallest version weighs, from the parameters its page names («4b» → 2.6 GB; 0 = unknown)."""
    found = [float(m.group(1)) * (1 if m.group(2) == "b" else 1e-3) for s in sizes if (m := re.fullmatch(r"[a-z]?(\d+(?:\.\d+)?)([bm])", s))]
    return round(min(found) * 0.65, 2) if found else 0.0


def search(q: str = "", use: str = "chat", limit: int = 30, hw: dict | None = None) -> dict[str, Any]:
    """Models that can be downloaded: ``{models: [{name, text, use, sizes, source}], detail}``. A name typed whole
    comes first. One of the two places not answering leaves the other's rows; ``detail`` says it only when nothing
    is left to show. Without text, the models too heavy for the computer (*hw*) are left out; a search shows all."""
    use = "embedding" if use == "embedding" else "chat"
    q = " ".join(str(q or "").split())[:120]
    name = clean_name(q)
    base = split_tag(name)[0]
    words = re.sub(r"[/:]+", " ", base.removeprefix("hf.co/")) if name else q
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(_search_ollama, base if name and not is_hf(name) else words, use)]
        if len(words) >= 2:
            jobs.append(pool.submit(_search_hf, base.removeprefix("hf.co/") if name else words))
    rows: list[dict[str, Any]] = []
    problem = ""
    for job in jobs:
        try:
            rows += job.result()
        except LibraryError as exc:
            problem = problem or str(exc)
    # a name typed whole is shown even when it is for the other use: opened, it says so
    exact = next((r for r in rows if r["name"].lower() == base.lower()), None) if name else None
    rows = [r for r in rows if r["use"] == use and (q or fit(_smallest_gb(r["sizes"]), hw) not in ("heavy", "disk"))]
    if name and not exact and ("/" in name or ":" in name or not rows):
        try:
            found = versions(name, use)
            exact = {"name": found["name"], "text": "", "use": found["use"], "sizes": [], "source": found["source"]}
        except LibraryError as exc:
            problem = problem or ("" if rows else str(exc))
    if exact:
        rows = [{**exact, "exact": True, "tag": split_tag(name)[1]}] + [r for r in rows if r["name"] != exact["name"]]
    return {"models": rows[:limit], "detail": "" if rows else (problem or tr("No model with this name."))}


# ── Versions and sizes ──────────────────────────────────────────────────────

_FIT_ORDER = ("ok", "", "slow", "heavy", "disk")
_UNITS = {"KB": 1e-6, "MB": 1e-3, "GB": 1.0, "TB": 1e3}


def parse_tags(page: str, base: str) -> list[dict[str, Any]]:
    """The versions on a model's tags page: ``{model, tag, size_gb}``, one per file (the clearer of two names of the
    same file), in the order of the page. Versions without a size run only on Ollama's servers: left out."""
    out: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    path = base if "/" in base else f"library/{base}"
    parts = re.split(rf'href="/{re.escape(path)}:', page)
    for part in parts[1:]:
        tag = part.split('"', 1)[0]
        if not re.fullmatch(_PART, tag) or any(v["tag"] == tag for v in out):
            continue
        plain = _text(part[:3000].split(">", 1)[-1])
        size = re.search(r"(?<![\w.])(\d+(?:\.\d+)?) ?([KMGT]B)\b", plain)
        if not size:
            continue
        digest = re.search(r"\b([0-9a-f]{12})\b", plain)
        row = {"model": f"{base}:{tag}", "tag": tag, "size_gb": round(float(size.group(1)) * _UNITS[size.group(2)], 2),
               "default": tag == "latest"}
        twin = seen.get(digest.group(1)) if digest else None
        if twin:
            if twin["tag"] == "latest":                # «latest» and «0.6b» are the same file: the name that says it
                twin.update(model=row["model"], tag=tag)
            continue
        if digest:
            seen[digest.group(1)] = row
        out.append(row)
    return out[:MAX_VERSIONS]


def _manifest(base: str, tag: str) -> dict[str, Any] | None:
    """One version read from the registry Ollama downloads from (None = it does not exist)."""
    path = base if "/" in base else f"library/{base}"
    resp = _get(f"{REGISTRY}/v2/{quote(path)}/manifests/{quote(tag)}")
    if resp.status_code in (400, 401, 404):
        return None
    if not resp.ok:
        raise LibraryError(tr("The library of the models does not answer: try again shortly."))
    layers = (resp.json() or {}).get("layers") or []
    size = sum(int(layer.get("size") or 0) for layer in layers) / 1e9
    if not any(str(layer.get("mediaType", "")).endswith((".model", ".tensor")) for layer in layers):
        return None                                    # a name of Ollama's servers only
    return {"model": f"{base}:{tag}", "tag": tag, "size_gb": round(size, 2), "default": tag == "latest"}


def _ollama_versions(base: str, tag: str) -> tuple[list[dict[str, Any]], str]:
    path = base if "/" in base else f"library/{base}"
    rows: list[dict[str, Any]] = []
    use, listed = "", False
    try:
        resp = _get(f"{OLLAMA}/{path}/tags")
        if resp.ok:
            rows, listed = parse_tags(resp.text, base), True
            labels = {_text(s).lower() for s in re.findall(r"<span[^>]{0,400}>([^<]{1,40})</span>", resp.text)}
            use = "embedding" if "embedding" in labels else ""
    except LibraryError:
        logger.info("[🔄] event=model_library_tags_failed model=%s fallback=registry", base)
    if tag and not any(r["tag"] == tag for r in rows):
        one = _manifest(base, tag)
        if not one and tag != "latest":
            raise LibraryError(tr("{0} has no version «{1}».", base, tag) if rows
                               else tr("There is no model called «{0}».", f"{base}:{tag}"))
        rows = ([one] if one else []) + rows
    if not rows:
        one = _manifest(base, "latest")
        rows = [one] if one else []
    if not rows and listed:
        raise LibraryError(tr("{0} runs only on Ollama's own servers: there is nothing to download.", base))
    return rows, use


_QUANT = re.compile(r"(?:^|[-._])((?:UD-)?I?Q\d[A-Za-z0-9_]{0,12}|BF16|F16|F32|FP16)$", re.I)


def parse_files(files: list[dict], base: str) -> list[dict[str, Any]]:
    """The GGUF files of a Hugging Face model as versions; pictures' helpers and files split in parts are left out
    (Ollama does not take them)."""
    out: list[dict[str, Any]] = []
    for f in files:
        path = str(f.get("path") or "")
        stem = path.rsplit("/", 1)[-1]
        if not stem.lower().endswith(".gguf") or "mmproj" in stem.lower() or re.search(r"-\d{5}-of-\d{5}", stem):
            continue
        stem = stem[:-5]
        quant = _QUANT.search(stem)
        tag = quant.group(1) if quant else stem
        if not re.fullmatch(_PART, tag) or any(v["tag"].lower() == tag.lower() for v in out):
            continue
        out.append({"model": f"{base}:{tag}", "tag": tag, "size_gb": round(int(f.get("size") or 0) / 1e9, 2),
                    "default": tag.upper() == "Q4_K_M"})
    return sorted(out, key=lambda v: v["size_gb"])[:MAX_VERSIONS]


def _hf_versions(base: str) -> tuple[list[dict[str, Any]], str]:
    repo = base.removeprefix("hf.co/")
    resp = _get(f"{HUGGINGFACE}/api/models/{quote(repo)}/tree/main", {"recursive": "true"})
    if resp.status_code in (401, 403, 404):
        raise LibraryError(tr("There is no model called «{0}», or it asks for an account.", base))
    if not resp.ok:
        raise LibraryError(tr("Hugging Face does not answer: try again shortly."))
    rows = parse_files(resp.json() or [], base)
    if rows and any("mmproj" in str(f.get("path") or "").lower() for f in resp.json() or []):
        # the part that sees pictures comes along with every version: its size is in what Ollama downloads
        one = _get(f"{HUGGINGFACE}/v2/{quote(repo)}/manifests/{quote(rows[0]['tag'])}")
        layers = ((one.json() or {}).get("layers") or []) if one.ok else []
        extra = sum(int(x.get("size") or 0) for x in layers if "projector" in str(x.get("mediaType") or "")) / 1e9
        rows = [{**r, "size_gb": round(r["size_gb"] + extra, 2)} for r in rows]
    if not rows:
        raise LibraryError(tr("«{0}» has no file that Ollama can use: look for its GGUF version.", base))
    return rows, ""


def versions(name: str, use: str = "", hardware: dict | None = None) -> dict[str, Any]:
    """``{name, use, source, versions: [{model, tag, size_gb, default, fit}]}`` of a model; raises ``LibraryError``
    with the reason when it does not exist. The version typed in the name comes first."""
    clean = clean_name(name)
    if not clean:
        raise LibraryError(tr("Invalid model name."))
    base, tag = split_tag(clean)
    rows, label = _cached(f"versions|{base}|{tag}", lambda: _hf_versions(base) if is_hf(base) else _ollama_versions(base, tag))
    if not rows:
        raise LibraryError(tr("There is no model called «{0}».", clean))
    if tag:
        if is_hf(base) and not any(r["tag"].lower() == tag.lower() for r in rows):
            raise LibraryError(tr("{0} has no version «{1}».", base, tag))
    use = "embedding" if use == "embedding" else "chat"
    measured = [{**r, "fit": fit(r["size_gb"], hardware)} for r in rows]
    # the one typed, then those that suit the computer; otherwise the order of the page
    measured.sort(key=lambda v: (not (tag and v["tag"].lower() == tag.lower()), _FIT_ORDER.index(v["fit"])))
    return {"name": base, "source": "huggingface" if is_hf(base) else "ollama",
            "use": label or (use if is_hf(base) or "/" in base else _use_of(set(), base)),
            "versions": measured}


# ── Does it suit this computer ──────────────────────────────────────────────

def fit(size_gb: float, hardware: dict | None) -> str:
    """``ok`` · ``slow`` (does not fit the graphics card, it runs partly on the processor) · ``heavy`` (more than the
    memory left beside Hestia) · ``disk`` (more than the free disk) · ``''`` = computer unknown."""
    hw = hardware or {}
    ram, vram, free = (float(hw.get(k) or 0) for k in ("ram_gb", "vram_gb", "free_gb"))
    if free and size_gb + DISK_MARGIN_GB > free:
        return "disk"
    if not ram and not vram:
        return ""
    need = size_gb * 1.2 + 0.3                         # the file plus the text being read
    if vram and need <= vram:
        return "ok"
    left = max(0.0, ram - RESERVED_GB)
    if not vram and need <= left:
        return "ok"
    return "slow" if vram and need <= vram + left else "heavy"


#: The same words for the assistant (tool ``models_search``).
FIT_LEGEND = {"ok": "suits this computer", "slow": "bigger than the graphics card, slower",
              "heavy": "more than the free memory, probably too slow or fails", "disk": "not enough free disk"}

_hardware: tuple[float, dict] = (0.0, {})


def hardware(provider: str = "ollama", url: str = "") -> dict[str, Any]:
    """This computer's memory, graphics card and free disk, from Hephaestus; {} when the models run on another
    computer of the house (never measured) or it does not answer."""
    global _hardware
    from core.services import llm_setup
    if not llm_setup.runs_here(provider, url):
        return {}
    now = time.monotonic()
    if _hardware[1] and now - _hardware[0] < 60:
        return _hardware[1]
    from hestia_common.module_kit import Hub
    try:
        state = Hub(os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")).ok("hephaestus", "GET", "api/setup/state", timeout=5)
    except Exception as exc:
        logger.info("[🔄] event=model_library_hardware_unknown error=%s", str(exc)[:160])
        return _hardware[1]
    _hardware = (now, dict((state or {}).get("hardware") or {}))
    return _hardware[1]
