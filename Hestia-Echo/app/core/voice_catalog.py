"""The listening models and the voices as a person reads them (dossier ``docs/work/2027-01-01-models-and-voice`` §3.9): a name,
whether it is a woman or a man, the language, the character, in the owner's language; the advised ones first. The id of a voice is
never shown: it is only the value of the choice.
"""
from __future__ import annotations

import threading
import time
from urllib.parse import urlsplit

from hestia_common.i18n import identity_now, t as tr  # fixed texts in the owner's language

from . import lang, voice_setup
from .standards import KOKORO_BY_LANG, PIPER_BY_LANG, STANDARDS, spoken

USUAL = "usual"            # the service chooses its own model or voice
KEPT_SEC = 600
BEST = 4                   # voices advised at the top
GENDERS = {"female": "Woman", "male": "Man"}
# The words the services use for a character, in the few a person chooses by.
CHARACTERS: dict[str, tuple[str, ...]] = {
    "Calm": ("calm", "soothing", "relaxed", "soft", "gentle", "wise", "laid", "laid-back", "serene", "whispery", "meditative", "pleasant", "chill", "velvety"),
    "Warm": ("warm", "friendly", "kind", "caring", "reassuring", "comforting", "captivating", "storyteller"),
    "Lively": ("upbeat", "energetic", "hyped", "excited", "sassy", "playful", "quirky", "cheerful", "bubbly", "enthusiastic", "expressive", "bright", "fierce"),
    "Serious": ("professional", "confident", "authoritative", "formal", "classy", "mature", "deep", "steady", "crisp", "knowledgable", "knowledgeable", "modulated", "educational", "dominant"),
}
PLEASANT = ("Warm", "Calm")          # for who answers every day, before the others
# The advised voices of the services that only give names.
OPENAI_GENDERS = {"alloy": "", "ash": "male", "ballad": "male", "cedar": "male", "coral": "female", "echo": "male", "fable": "", "marin": "female",
                  "nova": "female", "onyx": "male", "sage": "female", "shimmer": "female", "verse": "male"}
_kept: dict[tuple, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def forget(name: str = "") -> None:
    with _lock:
        for key in [k for k in _kept if not name or k[0] == name]:
            del _kept[key]


def character(words: object) -> str:
    """«Calm», «Warm», «Lively», «Serious», or nothing when the service says something else."""
    said = [w.strip(".,;:!").lower() for w in str(words or "").replace("/", " ").split()]
    return next((name for w in said for name, known in CHARACTERS.items() if w in known), "")


def _voices(p: dict, language: str) -> list[dict]:
    """The voices of a service with what it says of them, kept ten minutes (``{id, label, lang, langs, gender, character}``)."""
    key = (p["name"], p.get("url") or "", p.get("key") or "", spoken(language))
    home = p["type"] in voice_setup.LOCAL_TYPES
    with _lock:
        at, rows = _kept.get(key, (0.0, []))
    if not home and rows and time.monotonic() - at < KEPT_SEC:
        return rows
    rows = STANDARDS[p["type"]].voices(p, language)
    if rows and not home:
        with _lock:
            _kept[key] = (time.monotonic(), rows)
    return rows


def _best_voices(p: dict, rows: list[dict], code: str, small: bool) -> list[str]:
    """The few voices to try first: of the owner's language, pleasant, women and men in turn (first who is like the assistant)."""
    if p["type"] in ("piper", "kokoro"):
        pair = (PIPER_BY_LANG if p["type"] == "piper" else KOKORO_BY_LANG).get(code) or ()
        first, other = pair if pair else ("", "")
        return [] if small and p["type"] == "kokoro" else list(dict.fromkeys(v for v in ((other, first) if _he() else (first, other)) if v))

    def worth(v: dict) -> tuple:
        return (not (v.get("lang") == code or code in (v.get("langs") or ())), v.get("lang") not in (code, ""), v.get("character") not in PLEASANT, v.get("rank", 0))
    speaking = [v for v in rows if not worth(v)[0]]
    by = {g: sorted([v for v in (speaking if len(speaking) >= BEST else rows) if v.get("gender") == g], key=worth) for g in ("female", "male")}
    order = ("male", "female") if _he() else ("female", "male")
    turns = [v["id"] for pair in zip(*(by[g][:BEST] + [None] * (BEST - len(by[g])) for g in order)) for v in pair if v]
    return (turns or [v["id"] for v in rows])[:BEST]


def _he() -> bool:
    return str(identity_now().get("gender") or "").lower().startswith("m")


def options(p: dict, use: str, language: str, small: bool = False) -> list[dict]:
    """``[{value, label, note, tags, best}]`` of a service for *use* (listen | voice)."""
    return _models(p, small) if use == "listen" else _speaking(p, language, small)


def _speaking(p: dict, language: str, small: bool) -> list[dict]:
    code = spoken(language)
    rows = _voices(p, language)
    best = _best_voices(p, rows, code, small)
    out = []
    for v in rows:
        tags = [tr(f"voice::{x}") for x in (GENDERS.get(v.get("gender") or "", ""), v.get("character") or "") if x]
        speaks = lang.name(code) if code in (v.get("langs") or ()) else lang.name(v["lang"]) if v.get("lang") else ""
        heavy = tr("Too heavy for this computer.") if small and p["type"] == "kokoro" else ""
        out.append({"value": v["id"] or USUAL, "label": v["label"], "tags": tags, "best": v["id"] in best,
                    "note": " · ".join(x for x in (*tags, speaks.capitalize(), v.get("kind") or "", heavy) if x)})
    return sorted(out, key=lambda o: (best.index(o["value"]) if o["value"] in best else len(best)))


def _models(p: dict, small: bool) -> list[dict]:
    std = STANDARDS[p["type"]]
    if p["type"] == "google":
        rows = [{"id": "latest_short", "label": tr("Short sentences")}, {"id": "latest_long", "label": tr("Long audio")}]
    else:
        rows = [m for m in std.models(p) if m.get("id") is not None]
        if p["type"] not in ("whisper_local", "wyoming"):
            rows = [m for m in rows if any(w in m["id"].lower() for w in (*voice_setup._LISTEN_WORDS, "scribe"))]
    if p["type"] == "wyoming" and not rows:
        rows = [{"id": USUAL, "label": tr("The one it is set with")}]
    best = advised_model(p, rows, small)
    notes = {"whisper_local": voice_setup.whisper_note(small)}.get(p["type"]) or (lambda _id: CLOUD_MODEL_NOTES.get(_id, ""))
    out = [{"value": m["id"] or USUAL, "label": label(p, "listen", m["id"], m.get("label") or ""), "note": tr(notes(m["id"])) if notes(m["id"]) else "",
            "tags": [], "best": m["id"] == best} for m in rows]
    return sorted(out, key=lambda o: not o["best"])


CLOUD_MODEL_NOTES = {"whisper-large-v3-turbo": "Fast and accurate.", "whisper-large-v3": "The most accurate, a little slower.",
                     "gpt-4o-mini-transcribe": "Accurate and cheap.", "gpt-4o-transcribe": "The most accurate.", "scribe_v1": "Accurate, uses the same credit as the voice."}


def advised_model(p: dict, rows: list[dict], small: bool, precise: bool = False) -> str:
    ids = [m["id"] for m in rows]
    if p["type"] == "whisper_local":
        want = ["base"] if small else ["medium", "small"] if precise else ["small"]
    else:
        want = ["whisper-large-v3", "gpt-4o-transcribe"] if precise else ["whisper-large-v3-turbo", "gpt-4o-mini-transcribe"]
    return next((w for w in want if w in ids), ids[0] if ids else "")


def advised(p: dict, direction: str, language: str, small: bool = False, precise: bool = False) -> dict | None:
    """The one model or voice a list takes by itself from a service."""
    rows = options(p, direction, language, small)
    if direction == "listen":
        want = advised_model(p, [{"id": o["value"]} for o in rows], small, precise)
        return next((o for o in rows if o["value"] == want), None)
    return next((o for o in rows if o["best"]), None)


def speech_model(p: dict) -> str:
    """The speech model a voice of an OpenAI-compatible program is read with ('' = the service's usual one)."""
    if p["type"] != "openai" or (urlsplit(p.get("url") or "").hostname or "api.openai.com") == "api.openai.com":
        return ""
    ids = [m["id"] for m in STANDARDS["openai"].models(p)]
    return next((i for i in ids if any(w in i.lower() for w in voice_setup._SPEAK_WORDS)), "")


def label(p: dict | None, direction: str, model: str, known: str = "") -> str:
    """The name of a model or a voice of a list; an id nobody can read becomes words."""
    if model in ("", USUAL):
        return tr("Its usual voice") if direction == "voice" else tr("Its usual model")
    if direction == "listen":
        if p and p["type"] == "google":
            return {"latest_short": tr("Short sentences"), "latest_long": tr("Long audio")}.get(model, model)
        name = model.split("/")[-1].replace("_", " ").replace("-", " ").strip()
        return f"Whisper {name}" if p and p["type"] == "whisper_local" and "whisper" not in name.lower() else name[:1].upper() + name[1:]
    if known and known != model:
        return known
    if p and p["type"] == "piper":
        return STANDARDS["piper"].label_of(model)
    if p and p["type"] == "kokoro":
        return model[3:].replace("_", " ").capitalize()
    if p and p["type"] == "google":
        return google_name(model)
    if p and p["type"] == "elevenlabs":
        return tr("A voice of yours")
    return model[:1].upper() + model[1:]


def google_name(voice: str) -> str:
    """«it-IT-Chirp3-HD-Achernar» → «Achernar», «it-IT-Neural2-A» → «Neural2 A»."""
    parts = voice.split("-")[2:]
    return " ".join(parts[-1:] if parts and len(parts[-1]) > 1 else parts) or voice


def pull_id(p: dict | None, model: str) -> str:
    """How the download of this choice is called ('' = nothing to download)."""
    from . import speech_library
    if p is None or p["type"] not in voice_setup.LOCAL_TYPES:
        return ""
    if speech_library.is_repo(model):
        return speech_library.job_id(model)
    return {"whisper_local": f"whisper:{model}", "piper": f"piper:{model}", "kokoro": "kokoro:"}[p["type"]]
