"""The page «Voice → Engines» and the two voice steps of the guided setup: the same page the models have (SDK ``ModelChoice``,
dossier ``docs/work/2027-01-01-models-and-voice``), one row per job with its ordered list from any service or computer.

A row is a chain (``blocks``) under the name of its job; nothing else is stored. ``set: true`` on a chain = the owner wrote
this list; ``auto: true`` = written here from what is connected, so the next service connected can change it again.
A single use can get a list of its own: a chain ``use.<use>`` plus its override.

What a list holds is a listening model or a voice: both travel as ``model`` to the page, and ``voice_catalog`` gives them
the name, the note and the marks (woman, man, calm…) a person reads.
"""
from __future__ import annotations

import logging
import re
import socket
import time
from typing import Any, Callable
from urllib.parse import urlsplit

from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.secret_hint import saved_hint

from . import voice_catalog, voice_setup
from .blocks import (CHAINS_KEY, DEFAULT_CHAINS, DEFAULT_PROVIDERS, PROVIDERS_KEY, SMALL_CHAINS, USECASES_KEY)
from .standards import STANDARDS, spoken

logger = logging.getLogger("hestia_echo.voice_choice")

# chain → (label, help, icon)
JOBS: dict[str, tuple[str, str, str]] = {
    "listen": ("When you speak to me", "Voice messages, live talk, dictation", "mic"),
    "voice": ("When I speak to you", "Answers and notices read aloud", "volume"),
    "listening-precise": ("Long recordings", "Meetings and audio files: slower, more accurate", "file"),
    "voice-natural": ("Long readings", "A more natural voice, for long texts", "book"),
}
OWN = "use."
FREE = voice_setup.FREE_CLOUD
KEY_LINKS = {"groq": "https://console.groq.com/keys", "openai": "https://platform.openai.com/api-keys",
             "elevenlabs": "https://elevenlabs.io/app/developers/api-keys", "google": "https://console.cloud.google.com/apis/credentials"}
# What to choose where the key is created, step by step: a key made without a permission is refused later, without saying why.
KEY_STEPS: dict[str, tuple[str, ...]] = {
    "groq": ("Sign in, also with your Google account: no card is needed.", "Press «Create API Key», give it any name, leave «No expiration».",
             "Copy the key and paste it here: they show it only once."),
    "elevenlabs": ("Sign in, also with your Google account: no card is needed.",
                   "Create a new key. «Restrict Key» is on at first: turn it off, or give these permissions: Text to Speech «Access», Speech to Text «Access», Voices «Read», User «Read».",
                   "«User» only serves to show you how much free voice is left.", "Copy the key and paste it here: they show it only once."),
    "openai": ("It is paid by use: first add some credit in «Billing».", "Press «Create new secret key» and leave the permissions on «All».",
               "Copy the key and paste it here: they show it only once."),
    "google": ("In your Google Cloud project turn on «Cloud Text-to-Speech API» and «Cloud Speech-to-Text API»: they ask for a card.",
               "Under «Credentials» press «Create credentials», then «API key».",
               "If you restrict the key, choose those two APIs and no restriction by website.", "Copy the key and paste it here."),
}
CHARS_A_MINUTE = 1000


class ChoiceError(ValueError):
    """A refused choice: the message is shown as it is."""

    def __init__(self, text: str, status: int = 400):
        super().__init__(text)
        self.status = status


class VoiceChoice:
    def __init__(self, blocks, put: Callable[..., Any], took: Callable[[str, Any], Any], language: Callable[[], str],
                 prefetch: Callable[[str, str, str], Any] | None = None, downloads: Callable[[], list[dict]] | None = None):
        self.blocks, self._store, self._took, self._language = blocks, put, took, language
        self._prefetch, self._downloads = prefetch, downloads
        self._awake: dict[str, tuple[float, bool]] = {}

    # ── reading ──────────────────────────────────────────────────────────────
    def home(self, p: dict) -> bool:
        """On this computer, or on another one of the house."""
        return p["type"] in voice_setup.LOCAL_TYPES or (p["type"] in ("openai", "wyoming") and voice_setup.is_home(p.get("url") or ""))

    def directions(self, p: dict) -> list[str]:
        """What a service can do for this owner: Groq's voices speak English and Arabic only."""
        out = list(STANDARDS[p["type"]].directions)
        if p["name"] == "groq" and spoken(self._language()) != "en":
            out = [d for d in out if d != "voice"]
        return out

    def _is_awake(self, p: dict) -> bool:
        """A program of the house is on (asked at most every 10 seconds)."""
        at, was = self._awake.get(p["name"], (0.0, False))
        if at and time.monotonic() - at < 10:
            return was
        parts = urlsplit(p["url"] if "://" in p["url"] else "tcp://" + p["url"])
        try:
            with socket.create_connection((parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)), timeout=1.5):
                on = True
        except OSError:
            on = False
        self._awake[p["name"]] = (time.monotonic(), on)
        return on

    def state(self, p: dict | None) -> tuple[bool, str]:
        """Whether a service can work now, and why not in words."""
        if p is None:
            return False, tr("This service is no longer connected.")
        raw = self.blocks.provider_state(p)
        if raw in ("no_key", "bad_key", "no_url", "not_installed"):
            return False, {"bad_key": tr("The key is not valid."), "no_key": tr("The key is missing."), "no_url": tr("The address is missing."),
                           "not_installed": tr("It is not on this computer.")}[raw]
        if p["type"] not in voice_setup.LOCAL_TYPES and self.home(p) and not self._is_awake(p):
            return False, tr("The program is off.")
        if self.blocks.silent(p["name"]):
            return False, tr("It does not answer now: I try it again by myself.")
        return True, ""

    def _step(self, s: dict, direction: str, provs: dict[str, dict], states: dict[str, tuple[bool, str]]) -> dict:
        p, model = provs.get(s["provider"]), (s["voice"] if direction == "voice" else s["model"]) or voice_catalog.USUAL
        ok, detail = states.get(s["provider"]) or self.state(p)
        if p is not None and ok and direction not in STANDARDS[p["type"]].directions:
            ok, detail = False, tr("It cannot do this.")
        what = s["model"] or s["voice"]
        until = self.blocks.exhausted_until(s["provider"], what)
        own = self.blocks.own_limit(p, s, direction) if p is not None and ok else 0.0
        return {"provider": s["provider"], "model": model, "thinking": "", "levels": [],
                "model_label": voice_catalog.label(p, direction, model, s.get("label") or ""), "provider_label": tr(p["label"]) if p else s["provider"],
                "available": ok, "detail": detail, "exhausted_until": _iso(max(until, own)), "own_limit": bool(own), "busy": "",
                "pull": voice_catalog.pull_id(p, model)}

    def rows(self, provs: dict | None = None, states: dict | None = None) -> list[dict]:
        provs = provs if provs is not None else self.blocks.providers()
        states = states if states is not None else {}
        uses: dict[str, list[dict]] = {}
        for u in self.blocks.describe_usecases():
            uses.setdefault(u["chain"], []).append({"id": u["id"], "label": tr(u["label"]), "help": tr(u.get("help") or "")})
        out, chains = [], self.blocks.chains()
        for name in [*JOBS, *[c for c in chains if c not in JOBS]]:
            chain, served = chains.get(name), uses.get(name, [])
            if chain is None or (name not in JOBS and not served):
                continue
            own = name.startswith(OWN)
            label, help_, icon = JOBS.get(name) or ("", "", "settings")
            if name not in JOBS:
                label, help_ = (served[0]["label"], served[0]["help"]) if len(served) == 1 else (chain["label"], ", ".join(u["label"] for u in served))
            out.append({"id": name, "label": tr(label) if name in JOBS else label, "help": tr(help_) if name in JOBS else help_, "icon": icon,
                        "own": own, "job": name in JOBS, "use": chain["direction"], "uses": served,
                        "steps": [self._step(s, chain["direction"], provs, states) for s in chain["steps"]]})
            if not chain["steps"]:
                best = next(iter(self.suited(chain["direction"], provs, states)), None)
                out[-1]["advice"] = best and {"provider": best["provider"], "model": best["model"] if chain["direction"] == "listen" else best["voice"],
                                              "model_label": best["label"], "provider_label": tr(provs[best["provider"]]["label"]), "here": True}
        return out

    def services(self, provs: dict | None = None, states: dict | None = None) -> list[dict]:
        """Every connected or known service: what it does, whether it works, what can be configured. Never a key."""
        known = provs if provs is not None else self.blocks.providers()
        states = states if states is not None else {n: self.state(p) for n, p in known.items()}
        used: dict[str, list[tuple[dict, str]]] = {}
        for chain in self.blocks.chains().values():
            for s in chain["steps"]:
                used.setdefault(s["provider"], []).append((s, chain["direction"]))
        out = []
        for name in [*known, *[n for n in DEFAULT_PROVIDERS if n not in known]]:
            saved = name in known
            p = known.get(name) or {"name": name, "key": "", **DEFAULT_PROVIDERS[name]}
            std, home = STANDARDS[p["type"]], self.home(p)
            ok, detail = states[name] if saved else (False, "")
            if p["type"] in voice_setup.LOCAL_TYPES and self.blocks.provider_state(p) == "not_installed" and name not in used:
                continue                     # an engine this installation does not have: nothing here can add it
            own = p["type"] in voice_setup.LOCAL_TYPES
            out.append({"name": name, "label": tr(p["label"]), "type": p["type"], "local": home, "saved": saved, "ready": ok, "key_set": bool(p["key"]),
                        "key_hint": saved_hint(p["key"]), "needs": "" if own else "address" if home or p["type"] == "wyoming" else "key",
                        "detail": detail if saved else "", "url": "" if own else p.get("url") or std.default_url, "key_link": KEY_LINKS.get(name, ""),
                        "key_steps": [tr(s) for s in KEY_STEPS.get(name, ())], "free": name in FREE, "lists": False,
                        "uses": self.directions(p), "note": tr(voice_setup.note(p, home, bool(self.blocks.small))),
                        "left": self._left(p) if ok else "", "paused": self._paused(name, used.get(name, [])) if ok else {},
                        "options": [{**o, "label": tr(o["label"]), "help": tr(o.get("help") or ""), "value": (p.get("options") or {}).get(o["key"], o["default"]),
                                     **({"options": [{**x, "label": tr(x["label"])} for x in o["options"]]} if o.get("options") else {})}
                                    for o in std.options]})
        rank = list(DEFAULT_PROVIDERS)
        return sorted(out, key=lambda s: (not s["local"], not s["free"], rank.index(s["name"]) if s["name"] in rank else len(rank)))

    def _left(self, p: dict) -> str:
        """How much free voice is left this month, where the service says it (ElevenLabs)."""
        if p["type"] != "elevenlabs" or self.blocks.limits is None:
            return ""
        told = self.blocks.limits._credit_of(p)
        if not told:
            return ""
        minutes = max(0, int((told["max"] - told["used"]) / CHARS_A_MINUTE))
        return tr("About {0} minutes of voice left this month.", minutes) if minutes else tr("The voice of this month is almost used up.")

    def _paused(self, name: str, steps: list[tuple[dict, str]]) -> dict:
        """Resting: every model of it in the lists has finished its quota, or reached the limit the owner set."""
        p, back = self.blocks.providers()[name], []
        for s, direction in steps:
            quota, own = self.blocks.exhausted_until(name, s["model"] or s["voice"]), self.blocks.own_limit(p, s, direction)
            if not quota and not own:
                return {}
            back.append((quota or own, "quota" if quota else "limit"))
        until, kind = min(back, default=(0.0, ""))
        return {"kind": kind, "back": _iso(until)} if kind else {}

    def view(self) -> dict:
        provs = self.blocks.providers()
        states = {n: self.state(p) for n, p in provs.items()}
        return {"rows": self.rows(provs, states), "services": self.services(provs, states), "level_labels": {}}

    def options(self, name: str, use: str) -> list[dict]:
        """What a service offers for *use* (listen | voice) as choices a person reads, the advised ones first."""
        p = self.blocks.providers().get(name)
        if p is None:
            raise ChoiceError(tr("This service is no longer connected."), 404)
        return voice_catalog.options(p, use, self._language(), small=bool(self.blocks.small)) if use in self.directions(p) else []

    def found(self, hosts: str = "") -> dict:
        """Speech programs that answer on this computer and on the ones named, and the others that can be installed."""
        rows, have = voice_setup.found_programs(self.blocks, hosts), self.blocks.providers()
        named = lambda n: any(h == n or h.startswith(n + "-") for h in [*have, *[r["name"] for r in rows]])   # noqa: E731
        return {"found": [{"name": r["name"], "label": r["label"], "url": r["url"], "host": "" if r["here"] else r["where"], "type": r["type"],
                           "configured": False, "locked": False, "models": len(r["listen"]) + len(r["voices"] or r["voice"])} for r in rows],
                "programs": [] if hosts or self.blocks.small else
                [{"name": sp["name"], "label": sp["label"], "site": sp["site"], "note": tr(sp["note"]), "configured": False}
                 for sp in voice_setup.SPEECH_PROGRAMS if sp.get("site") and not named(sp["name"])]}

    # ── the lists before the owner touches them ──────────────────────────────
    def suited(self, direction: str, provs: dict | None = None, states: dict | None = None, precise: bool = False) -> list[dict]:
        """The steps the services that work now give to a list: the cloud with a free part, the rest of the cloud, then
        this computer, which answers when the others are at their limit or the network is down."""
        provs = provs if provs is not None else self.blocks.providers()
        ready = [p for n, p in provs.items() if ((states or {}).get(n) or self.state(p))[0] and direction in self.directions(p)]
        # The credit of ElevenLabs is for its voice: what listens for free all day is another.
        ready = [p for p in ready if not (direction == "listen" and p["type"] == "elevenlabs")]
        cloud = sorted([p for p in ready if not self.home(p)], key=lambda p: p["name"] not in FREE)
        home = [p for p in ready if self.home(p)]
        if self.blocks.small:                             # the natural engine is too slow there
            home = [p for p in home if p["type"] != "kokoro"]
        out = []
        for p in [*cloud, *home]:
            best = voice_catalog.advised(p, direction, self._language(), small=bool(self.blocks.small), precise=precise)
            if best:
                out.append(self._new(p, direction, best["value"], best["label"]))
        return out

    def _untouched(self, name: str, chain: dict) -> bool:
        if chain.get("auto"):
            return True
        born = [(c.get(name) or {}).get("steps") for c in (DEFAULT_CHAINS, SMALL_CHAINS)]
        return not chain.get("set") and [{k: v for k, v in s.items() if k != "label"} for s in chain["steps"]] in born

    def fill(self) -> bool:
        chains = self.blocks.chains()
        names = [n for n in JOBS if n in chains and self._untouched(n, chains[n])]
        if not names:
            return False
        provs = self.blocks.providers()
        states, new = {n: self.state(p) for n, p in provs.items()}, {}
        for name in names:
            steps = self.suited(chains[name]["direction"], provs, states, precise=name == "listening-precise")
            if steps and steps != chains[name]["steps"]:
                new[name] = {**chains[name], "steps": steps, "set": True, "auto": True}
        if not new:
            return False
        self._put(CHAINS_KEY, {**chains, **new})
        logger.info("event=voice_lists_filled lists=%s", ",".join(new))
        return True

    # ── writing ──────────────────────────────────────────────────────────────
    def _put(self, key: str, value: dict) -> None:
        if not self._store(key, value, actor="user", reason=tr("Page Voice")):
            raise ChoiceError(tr("The settings did not accept the choice."), 502)
        self._took(key, value)                 # Themis pushes it back a moment later: the page reads it now

    @staticmethod
    def _new(p: dict, direction: str, model: str, label: str = "") -> dict:
        model = "" if model == voice_catalog.USUAL else model
        listens = direction == "listen"
        return {"provider": p["name"], "model": model if listens else voice_catalog.speech_model(p), "voice": "" if listens else model,
                "options": {}, "label": label}

    def _clean(self, steps: Any, old: list[dict], direction: str) -> list[dict]:
        provs, key = self.blocks.providers(), "voice" if direction == "voice" else "model"
        out: list[dict] = []
        for s in steps if isinstance(steps, list) else []:
            provider, model = str((s or {}).get("provider") or "").strip(), str((s or {}).get("model") or "").strip()
            bare = "" if model == voice_catalog.USUAL else model
            if not provider or not model or any(o["provider"] == provider and o[key] == bare for o in out):
                continue
            p = provs.get(provider)
            if p is None:
                raise ChoiceError(tr("This service is no longer connected."))
            if direction not in STANDARDS[p["type"]].directions:
                raise ChoiceError(tr("{0} cannot do this.", p["label"]))
            same = next((o for o in old if o["provider"] == provider and o[key] == bare), None)
            out.append(same or self._new(p, direction, model, str(s.get("model_label") or "")[:80]))
        if not out:
            raise ChoiceError(tr("At least one model is needed: add another one first."))
        return out

    def save(self, row: str, steps: Any) -> None:
        chains = self.blocks.chains()
        if row not in chains:
            raise ChoiceError(tr("I don't know this list."), 404)
        old = chains[row]
        new = self._clean(steps, old["steps"], old["direction"])
        self._put(CHAINS_KEY, {**chains, row: {"label": old["label"], "direction": old["direction"], "steps": new, "set": True}})
        provs = self.blocks.providers()
        for s in new:                          # chosen now: it starts to arrive now, not at the first word
            if s not in old["steps"] and self._prefetch and provs[s["provider"]]["type"] in voice_setup.LOCAL_TYPES:
                self._prefetch(provs[s["provider"]]["type"], s["model"], s["voice"])
        logger.info("event=voice_row_saved row=%s steps=%d", row, len(new))

    def _overrides(self) -> dict:
        value = self.blocks.get(USECASES_KEY, None)
        return {k: dict(v) for k, v in value.items() if isinstance(v, dict)} if isinstance(value, dict) else {}

    def give_own(self, use_case: str) -> None:
        use = next((u for u in self.blocks.describe_usecases() if u["id"] == str(use_case or "").strip().lower()), None)
        if use is None:
            raise ChoiceError(tr("I don't know this use."), 404)
        chains, row = self.blocks.chains(), OWN + use["id"]
        source = chains.get(use["chain"]) or chains[use["direction"]]
        self._put(CHAINS_KEY, {**chains, row: {"label": use["label"], "direction": use["direction"], "steps": [dict(s) for s in source["steps"]], "set": True}})
        overrides = self._overrides()
        self._put(USECASES_KEY, {**overrides, use["id"]: {**overrides.get(use["id"], {}), "chain": row}})

    def drop_own(self, row: str) -> None:
        if not row.startswith(OWN):
            raise ChoiceError(tr("This list cannot be removed."))
        overrides = self._overrides()
        use, entry = row[len(OWN):], {k: v for k, v in overrides.pop(row[len(OWN):], {}).items() if k != "chain"}
        self._put(USECASES_KEY, {**overrides, **({use: entry} if entry else {})})
        self._put(CHAINS_KEY, {k: v for k, v in self.blocks.chains().items() if k != row})

    def _saved(self) -> dict[str, dict]:
        return {n: {k: p[k] for k in ("type", "label", "url", "options")} for n, p in self.blocks.providers().items()}

    def save_service(self, name: str, label: str = "", url: str = "", kind: str = "", options: dict | None = None) -> None:
        """Connect a service (a known one, a program found at home with its *kind*, an address of the usual standard) or change it."""
        name = re.sub(r"[^a-z0-9_-]+", "-", str(name or label or "").strip().lower()).strip("-")[:40]
        if not name:
            raise ChoiceError(tr("Give it a name."))
        provs, url = self._saved(), url.strip()
        entry = dict(provs.get(name) or DEFAULT_PROVIDERS.get(name) or
                     {"type": kind if kind in ("openai", "wyoming") else "openai", "label": label or name, "url": "", "options": {}})
        std = STANDARDS[entry["type"]]
        if label.strip():
            entry["label"] = label.strip()[:60]
        if url and not re.fullmatch(r"(tcp|https?)://[^\s]+", url):
            raise ChoiceError(tr("The address starts with http:// or https://"))
        if url and url != std.default_url:
            entry["url"] = url
        if std.needs_url and not (entry["url"] or std.default_url):
            raise ChoiceError(tr("The address is missing."))
        if options:
            keys = {o["key"] for o in std.options}
            entry["options"] = {**(entry.get("options") or {}), **{k: v for k, v in options.items() if k in keys}}
        self._awake.pop(name, None)
        self._put(PROVIDERS_KEY, {**provs, name: entry})

    def drop_service(self, name: str) -> None:
        """Remove a service and its models from every list; a list it held alone is filled by what stays connected."""
        provs = self._saved()
        if name not in provs or len(provs) < 2:
            raise ChoiceError(tr("This service is no longer connected."), 404)
        chains, changed = self.blocks.chains(), False
        for chain in chains.values():
            kept = [s for s in chain["steps"] if s["provider"] != name]
            if len(kept) == len(chain["steps"]):
                continue
            chain["steps"], changed = kept, True
            if not kept:
                chain.update(set=True, auto=True)
        if changed:
            self._put(CHAINS_KEY, chains)
        self._put(PROVIDERS_KEY, {n: p for n, p in provs.items() if n != name})

    def test(self, name: str) -> dict:
        """Does it answer? Its list read with the key, nothing spent. When it does, the lists nobody touched use it too."""
        self._awake.pop(name, None)
        out = voice_setup.check(self.blocks, name, self._language())
        if out.get("ok"):
            self.blocks.note_answered(name)
            voice_catalog.forget(name)
            self.fill()
        elif out.get("problem") == "key":
            self.blocks.note_key(name, False)
        return {"ok": bool(out.get("ok")), "detail": out.get("detail") or ""}


def _iso(at: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(at).isoformat(timespec="minutes") if at else ""

