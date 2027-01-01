"""Echo: sound ↔ text, files and streams in blocks (dossier §2–§7). Never calls Oracle, never decides what to say.

- ``transcribe`` / ``speak``: one file in, one result out.
- ``listen`` stream: audio chunks in (``chunk``), partial text + trailing silence out, final text on ``end``.
- ``say`` stream: reply deltas in (``text``), spoken sentences out as soon as each is complete.
Each operation runs on its use's chain (or the external engine), writes a usage row and, when asked, keeps the
audio (``keep = {kind, session_id, message_id | notification_id, client}``).
"""
from __future__ import annotations

import base64
import binascii
import logging
import threading
import time
import uuid
from collections import deque
from typing import Any, Callable

from . import audio
from . import lang
from . import voice_catalog
from .blocks import Blocks, ChainExhausted
from .keep import Keep
from .standards import STANDARDS
from hestia_common import failures
from hestia_common.typed_numbers import typed_number
from hestia_common.i18n import current, identity_now, t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.service")

STREAM_IDLE_SECONDS = 60
# Text shown while he speaks. Only the part after the last pause is listened to again, so a long dictation costs the same.
PARTIAL_WAIT_SECONDS = 0.35      # a quick engine answers inside the same request, a slow one at the next
PARTIAL_CLOUD_EVERY = 5.0        # no engine at home: a cloud one has a few requests a day
PARTIAL_PAUSE_MS, PARTIAL_MIN_PIECE, PARTIAL_MAX_PIECE = 450, 2.5, 20.0
MUTE_PEAK = 0.003          # under this the loudest sample is silence: a mute voice is an error, not a «played»


class Invalid(ValueError):
    pass


class NotFound(LookupError):
    pass


def _b64(value: str) -> bytes:
    try:
        return base64.b64decode(str(value or "").split(",", 1)[-1], validate=False)
    except (binascii.Error, ValueError):
        raise Invalid(tr("invalid audio (base64)"))


def _price(value: Any) -> float:
    """A price as typed in the settings; words there cost nothing, they never stop a voice that already spoke."""
    return typed_number(value) or 0.0


def _opts(std, provider: dict, step: dict, direction: str) -> dict:
    defaults = {o["key"]: o["default"] for o in std.options if o.get("direction") in (None, direction)}
    return {**defaults, **(provider.get("options") or {}), **(step.get("options") or {})}


class Echo:
    def __init__(self, blocks: Blocks, keep: Keep, get: Callable[[str, Any], Any], *, dictionary: Any = None,
                 voiceprint: Any = None):
        self.blocks = blocks
        self.keep = keep
        self.get = get
        self.dictionary = dictionary          # personal words → engine hint (Cindy 17)
        self.voiceprint = voiceprint          # other voices → silence before listening (Cindy 10)
        self.recent: deque[dict] = deque(maxlen=20)
        self._streams: dict[str, dict] = {}
        self._lock = threading.Lock()

    def language(self, override: str | None = None) -> str:
        """``echo.language``: «auto» (default) = follow the conversation (listening recognises it, speaking reads
        the language of the text), or one language forced for listening."""
        return str(override or self.get("echo.language", "auto") or "auto")

    def speak_language(self, text: str, override: str | None = None) -> str:
        """The language to read ``text`` in: the caller's, else the text's own (Marko 2026-11-07: an English reply is
        spoken in English by an English voice), else the configured one (the owner's when it is «auto»)."""
        if override:
            return str(override)
        base = self.language()
        return lang.detect(text, current() if base == "auto" else base)

    # ── bookkeeping ──────────────────────────────────────────────────────────
    def _record(self, kind: str, info: dict, *, ms: int, ok: bool, seconds: float = 0.0, chars: int = 0,
                error: str = "") -> None:
        pricing = self.get("echo.pricing", {})
        pricing = pricing if isinstance(pricing, dict) else {}
        price = pricing.get(f"{info.get('provider')}/{info.get('model') or info.get('voice')}") or \
            pricing.get(str(info.get("provider") or "")) or {}
        cost = 0.0
        if isinstance(price, dict):
            cost = seconds / 60.0 * _price(price.get("minute")) + chars / 1e6 * _price(price.get("mchars"))
        row = {"kind": kind, "use_case": info.get("use_case"), "chain": info.get("chain"), "mode": info.get("mode"),
               "step": info.get("step"), "provider": info.get("provider"),
               "model": info.get("model") or info.get("voice"), "seconds": round(seconds, 2), "chars": chars,
               "ms": ms, "ok": ok, "cost": round(cost, 6), "fallback": bool(info.get("fallback")),
               "error": error[:200] if error else ""}
        self.recent.appendleft({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **row})
        self.keep.usage_add(row)
        if ok and self.blocks.limits is not None:
            self.blocks.limits.note_use(str(info.get("provider")), seconds=seconds, chars=chars)

    def _keep(self, keep: dict | None, cls_default: str, data: bytes, mime: str, meta: dict) -> str | None:
        if not isinstance(keep, dict):
            return None
        cls = str(keep.get("kind") or cls_default)
        try:
            if cls == "recording":
                data, mime = audio.keep_encode(data), audio.KEEP_MIME
            return self.keep.save(cls, data, mime, {**keep, **meta})
        except Exception as exc:
            logger.warning("[🔄] event=voice_keep_failed class=%s error=%s fallback=not_kept", cls, exc)
            return None

    # ── listening ────────────────────────────────────────────────────────────
    def _filtered(self, pcm: bytes, uc: str, cache: dict | None = None) -> tuple[bytes, dict]:
        if self.voiceprint is None:
            return pcm, {"applied": False}
        return self.voiceprint.filter(pcm, uc, cache)

    def _hint(self) -> str:
        try:
            words = self.dictionary.hint() if self.dictionary is not None else ""
        except Exception as exc:  # noqa: BLE001 — the archive being down never stops listening
            logger.debug("event=voice_dictionary_unavailable error=%s", exc)
            words = ""
        return _with_names(words, identity_now())

    def _heard(self, raw: bytes, mime: str, uc: str, language: str, *, record: bool = True,
               vcache: dict | None = None) -> tuple[dict, dict, bytes]:
        """Run the listening chain on one audio. Returns ``(result, info, pcm)``. Partials are not recorded."""
        try:
            pcm = audio.to_pcm16k(raw, mime)
        except audio.AudioError as exc:
            raise Invalid(tr("audio not readable: {0}", exc))
        pcm, vstats = self._filtered(pcm, uc, vcache)
        if vstats.get("applied") and vstats.get("muted") and not vstats.get("kept"):
            raise Invalid(tr("I didn't hear your voice"))
        hint = self._hint()
        seconds = audio.wav_duration(pcm)
        if seconds <= 0.1:
            raise Invalid(tr("empty audio"))
        if seconds > float(self.get("echo.listening.max_seconds", 600) or 600):
            raise Invalid(tr("audio too long"))

        def call(provider, step):
            std = STANDARDS[provider["type"]]
            # Local engines (and every engine in internal) get clean 16 kHz WAV; an external engine that accepts
            # common formats gets the audio as it came (the proxy does not reshape it).
            # A filtered audio (other voices muted) always goes as WAV.
            external = self.blocks.usecase_config(uc, "listen")["mode"] == "external" and not std.wants_pcm \
                and not vstats.get("muted")
            data, kind = (raw, mime) if external else (pcm, "audio/wav")
            opts = _opts(std, provider, step, "listen")
            if hint:
                for key in ("initial_prompt", "prompt"):
                    opts[key] = f"{opts.get(key) or ''} {hint}".strip()
            return std.transcribe(provider, step.get("model") or "", data, kind, language, opts)

        started = time.monotonic()
        try:
            result, info = self.blocks.run(uc, "listen", call)
        except ChainExhausted as exc:
            if record:
                self._record("listen", {"use_case": uc}, ms=int((time.monotonic() - started) * 1000), ok=False,
                             seconds=seconds, error=str(exc))
            raise
        if record:
            self._record("listen", info, ms=int((time.monotonic() - started) * 1000), ok=True, seconds=seconds)
        return {**result, "duration_s": seconds}, info, pcm

    def transcribe(self, body: dict) -> dict:
        raw = _b64(body.get("audio_b64"))
        if not raw:
            raise Invalid(tr("empty audio"))
        mime = str(body.get("mime_type") or "audio/ogg").split(";")[0].strip().lower()
        uc = str(body.get("use_case") or "echo.test.listening")
        try:
            result, info, _ = self._heard(raw, mime, uc, self.language(body.get("language")))
        except ChainExhausted:
            # What the owner said cannot be made again: the recording stays even when no engine understood it now.
            self._keep(body.get("keep"), "recording", raw, mime, {"use_case": uc})
            raise
        blob_id = self._keep(body.get("keep"), "recording", raw, mime,
                             {"use_case": uc, "duration_s": result["duration_s"], "text": result["text"],
                              "provider": info["provider"]})
        return {"text": result["text"], "language": result.get("language") or self.language(),
                "duration_s": result["duration_s"], "provider": info["provider"], "model": info["model"],
                "mode": info["mode"], "fallback": info["fallback"], "blob_id": blob_id}

    # ── speaking ─────────────────────────────────────────────────────────────
    def _spoken(self, text: str, uc: str, voice: str, language: str) -> tuple[bytes, str, dict]:
        """Run the speaking chain on already speakable text. Returns ``(audio, mime, info)``."""

        def call(provider, step):
            std = STANDARDS[provider["type"]]
            return std.speak(provider, step.get("model") or "", voice or step.get("voice") or "", text, language,
                             _opts(std, provider, step, "voice"))

        started = time.monotonic()
        try:
            (data, mime), info = self.blocks.run(uc, "voice", call)
        except ChainExhausted as exc:
            self._record("voice", {"use_case": uc}, ms=int((time.monotonic() - started) * 1000), ok=False,
                         chars=len(text), error=str(exc))
            raise
        self._record("voice", info, ms=int((time.monotonic() - started) * 1000), ok=True, chars=len(text))
        return data, mime, info

    # ── setup «Test»: one provider tried directly, before the choice is saved ──
    def _setup_provider(self, name: str, direction: str) -> tuple[dict | None, str]:
        p = self.blocks.providers().get(name)
        if p is None or direction not in STANDARDS[p["type"]].directions:
            return None, tr("It can't be tried from here.")
        state = self.blocks.provider_state(p)
        if state != "ready":
            return None, (tr("It can be tried once downloaded: I download it when you confirm.")
                          if p["type"] in {"whisper_local", "piper", "kokoro"} else tr("Enter the key first."))
        return p, ""

    def setup_preview(self, body: dict) -> dict:
        """«Listen» on a voice of the setup: a short sentence spoken by that provider and voice (no chain)."""
        p, why = self._setup_provider(str(body.get("provider") or ""), "voice")
        if p is None:
            return {"ok": False, "detail": why}
        std = STANDARDS[p["type"]]
        voice = str(body.get("voice") or "")
        step = {"provider": p["name"], "model": str(body.get("model") or "") or voice_catalog.speech_model(p),
                "voice": "" if voice == voice_catalog.USUAL else voice}
        own = std.voice_language(step["voice"] or step["model"])     # a voice tried speaks its own language
        speech = own or self.speak_language(str(body.get("text") or ""))
        text = str(body.get("text") or lang.sample(speech, identity_now()))[:200]
        try:
            data, mime = std.speak(p, step["model"], step["voice"], text, speech, _opts(std, p, step, "voice"))
            pcm = audio.to_pcm16k(data, mime)
            out, out_mime = audio.encode(data, str(body.get("format") or "mp3"))
        except Exception as exc:  # noqa: BLE001 — a failed try is an answer, not an error page
            logger.warning("[🔄] event=voice_setup_preview_failed provider=%s error=%s", p["name"], str(exc)[:200])
            return {"ok": False, "detail": failures.why(exc, p["label"]).text}
        seconds = audio.wav_duration(pcm)
        if seconds <= 0.2 or audio.peak(pcm) < MUTE_PEAK:
            logger.warning("[🔄] event=voice_setup_preview_mute provider=%s bytes=%s seconds=%s", p["name"], len(data), seconds)
            return {"ok": False, "detail": tr("It answered with silent audio: try another voice.")}
        return {"ok": True, "audio_b64": base64.b64encode(out).decode(), "mime_type": out_mime, "duration_s": seconds}

    def setup_hear(self, body: dict) -> dict:
        """«Test» of listening in the setup: what the user said, heard by that provider and model (no chain)."""
        p, why = self._setup_provider(str(body.get("provider") or ""), "listen")
        if p is None:
            return {"ok": False, "detail": why}
        raw = _b64(body.get("audio_b64"))
        mime = str(body.get("mime_type") or "audio/webm").split(";")[0].strip().lower()
        try:
            pcm = audio.to_pcm16k(raw, mime) if raw else b""
        except audio.AudioError:
            pcm = b""
        if not pcm or audio.wav_duration(pcm) <= 0.3:
            return {"ok": False, "detail": tr("I heard nothing: try again speaking a bit longer.")}
        std = STANDARDS[p["type"]]
        model = str(body.get("model") or "")
        step = {"provider": p["name"], "model": "" if model == voice_catalog.USUAL else model, "voice": ""}
        try:
            result = std.transcribe(p, step["model"], pcm, "audio/wav", self.language(), _opts(std, p, step, "listen"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=voice_setup_hear_failed provider=%s error=%s", p["name"], str(exc)[:200])
            return {"ok": False, "detail": failures.why(exc, p["label"]).text}
        text = str((result or {}).get("text") or "").strip()
        return {"ok": bool(text), "text": text, "detail": "" if text else tr("I understood nothing: try again.")}

    def prepare_text(self, text: str) -> str:
        clean = audio.speakable(text)
        short, cut = audio.shorten(clean, int(self.get("echo.voice.max_chars", 1200) or 1200))
        return short + (tr(" The rest is in the text.") if cut else "")

    def speak(self, body: dict) -> dict:
        text = str(body.get("text") or "").strip()
        if not text:
            raise Invalid(tr("empty text"))
        fmt = str(body.get("format") or "ogg_opus")
        uc = str(body.get("use_case") or "echo.test.voice")
        keep = body.get("keep") if isinstance(body.get("keep"), dict) else None
        ref = str((keep or {}).get("message_id") or (keep or {}).get("notification_id") or "")
        if ref:                                      # already made for this message: play it again
            try:
                row = self.keep.find(ref, text=text)
                if row is not None:
                    data, mime = self.keep.read(row["id"])
                    self.keep.touch(row)
                    if fmt != "ogg_opus" or mime != "audio/ogg":
                        data, mime = audio.encode(data, fmt)
                    d = row.get("data") or {}
                    return {"audio_b64": base64.b64encode(data).decode(), "mime_type": mime,
                            "duration_s": d.get("duration_s"), "provider": d.get("provider"), "voice": d.get("voice"),
                            "blob_id": row["id"], "reused": True}
            except Exception as exc:
                logger.debug("event=voice_reuse_failed ref=%s error=%s", ref, exc)
        clean = self.prepare_text(text)
        if not clean:
            raise Invalid(tr("nothing to read"))
        data, mime, info = self._spoken(clean, uc, str(body.get("voice") or ""),
                                        self.speak_language(clean, body.get("language")))
        try:
            pcm = audio.to_pcm16k(data, mime)
            out, out_mime = audio.encode(data, fmt)
        except audio.AudioError as exc:
            raise Invalid(tr("audio conversion: {0}", exc))
        seconds = audio.wav_duration(pcm)
        if seconds <= 0.2 or audio.peak(pcm) < MUTE_PEAK:   # «Listen» that plays nothing: say why instead
            logger.warning("[🔄] event=voice_speak_mute provider=%s bytes=%s seconds=%s", info["provider"], len(data), seconds)
            raise Invalid(tr("the voice ({0}) answered with silent audio", info['provider']))
        blob_id = None
        if keep:
            kept = out if fmt == "ogg_opus" else audio.encode(data, "ogg_opus")[0]
            blob_id = self._keep(keep, "generated", kept, "audio/ogg",
                                 {"use_case": uc, "duration_s": seconds, "text": text, "voice": info["voice"],
                                  "provider": info["provider"]})
        return {"audio_b64": base64.b64encode(out).decode(), "mime_type": out_mime, "duration_s": seconds,
                "provider": info["provider"], "voice": info["voice"] or info["model"], "mode": info["mode"],
                "fallback": info["fallback"], "blob_id": blob_id}

    # ── streams in blocks ────────────────────────────────────────────────────
    def _sweep(self) -> None:
        now = time.monotonic()
        with self._lock:
            for sid in [s for s, v in self._streams.items() if now - v["last"] > STREAM_IDLE_SECONDS]:
                self._streams.pop(sid, None)
                logger.info("event=voice_stream_idle_closed stream=%s", sid)

    def _stream(self, sid: str, kind: str) -> dict:
        self._sweep()
        with self._lock:
            st = self._streams.get(sid)
        if not st or st["kind"] != kind:
            raise NotFound(tr("stream closed or missing"))
        st["last"] = time.monotonic()
        return st

    def _open(self, kind: str, **data) -> dict:
        self._sweep()
        sid = uuid.uuid4().hex[:16]
        with self._lock:
            self._streams[sid] = {"kind": kind, "last": time.monotonic(), **data}
        return {"stream_id": sid}

    def listen_open(self, body: dict) -> dict:
        return self._open("listen", use_case=str(body.get("use_case") or "echo.test.listening"),
                          mime=str(body.get("mime_type") or "audio/webm").split(";")[0].strip().lower(),
                          language=self.language(body.get("language")), buf=bytearray(), partial="", seq=-1,
                          keep=body.get("keep"), vcache={}, done="", done_s=0.0, asked=0.0, tried_s=0.0, job=None)

    def listen_chunk(self, sid: str, body: dict) -> dict:
        st = self._stream(sid, "listen")
        seq = int(body.get("seq") if body.get("seq") is not None else st["seq"] + 1)
        if seq <= st["seq"]:                          # a retried chunk: already have it
            return {"partial": st["partial"], "silence_ms": 0, "duration_s": 0}
        st["seq"] = seq
        st["buf"] += _b64(body.get("audio_b64"))
        try:
            pcm = audio.to_pcm16k(bytes(st["buf"]), st["mime"])
        except audio.AudioError:
            return {"partial": st["partial"], "silence_ms": 0, "duration_s": 0}   # a fragment ffmpeg cannot read yet
        pcm, _ = self._filtered(pcm, st["use_case"], st["vcache"])   # other voices do not keep the turn open
        seconds = audio.wav_duration(pcm)
        silence = audio.trailing_silence_ms(pcm)
        if body.get("partial", True) and silence < (seconds - st["done_s"]) * 1000:
            self._write_while_speaking(sid, st, pcm, seconds, silence)
        return {"partial": st["partial"], "silence_ms": silence, "duration_s": seconds}

    def _write_while_speaking(self, sid: str, st: dict, pcm: bytes, seconds: float, silence: int) -> None:
        """The text of what is being said, one listening at a time and beside the request: a slow computer writes later,
        it never holds the microphone. At a pause the piece is closed and not listened to again."""
        job = st["job"]
        if (job is not None and job.is_alive()) or seconds - st["tried_s"] < 0.4:
            return
        home = self.blocks.home_step(st["use_case"])
        if home is None and time.monotonic() - st["asked"] < PARTIAL_CLOUD_EVERY:
            return
        piece = audio.cut_from(pcm, st["done_s"])
        length = seconds - st["done_s"]
        closes = (silence >= PARTIAL_PAUSE_MS and length >= PARTIAL_MIN_PIECE) or length >= PARTIAL_MAX_PIECE
        st["asked"], st["tried_s"] = time.monotonic(), seconds

        def work() -> None:
            try:
                if home is not None:
                    std, hint = STANDARDS[home[0]["type"]], self._hint()
                    opts = _opts(std, *home, "listen")
                    if hint:
                        opts["initial_prompt"] = f"{opts.get('initial_prompt') or ''} {hint}".strip()
                    text = std.transcribe(home[0], home[1].get("model") or "", piece, "audio/wav", st["language"], opts)["text"]
                else:
                    text = self._heard(piece, "audio/wav", st["use_case"], st["language"], record=False)[0]["text"]
            except Exception as exc:  # noqa: BLE001 — the text while speaking is a help, the recording is all there
                logger.debug("event=voice_partial_failed stream=%s error=%s", sid, exc)
                return
            text = str(text or "").strip()
            whole = " ".join(t for t in (st["done"], text) if t)
            if closes:
                st["done"], st["done_s"] = whole, seconds
            st["partial"] = whole

        st["job"] = threading.Thread(target=work, daemon=True, name="voice-partial")
        st["job"].start()
        st["job"].join(PARTIAL_WAIT_SECONDS)

    def listen_end(self, sid: str, body: dict | None = None) -> dict:
        st = self._stream(sid, "listen")
        with self._lock:
            self._streams.pop(sid, None)
        if body and body.get("audio_b64"):
            st["buf"] += _b64(body["audio_b64"])
        return self.transcribe({"audio_b64": base64.b64encode(bytes(st["buf"])).decode(), "mime_type": st["mime"],
                                "use_case": st["use_case"], "language": st["language"],
                                "keep": (body or {}).get("keep") or st.get("keep")})

    def say_open(self, body: dict) -> dict:
        return self._open("say", use_case=str(body.get("use_case") or "echo.test.voice"),
                          fmt=str(body.get("format") or "mp3"), voice=str(body.get("voice") or ""),
                          language=self.speak_language("", body.get("language")), sure=bool(body.get("language")),
                          cutter=audio.SentenceCutter(), seq=0, pcm=[], text="", keep=body.get("keep"), failed=0)

    def _say_blocks(self, st: dict, sentences: list[str]) -> list[dict]:
        blocks = []
        for sentence in sentences:
            clean = audio.speakable(sentence)
            if not clean:
                continue
            if not st.get("sure"):                    # the reply's language, read from its first long sentence
                st["language"] = lang.detect(clean, st["language"])
                st["sure"] = len(clean) >= 40
            try:
                data, mime, _ = self._spoken(clean, st["use_case"], st["voice"], st["language"])
                out, out_mime = audio.encode(data, st["fmt"])
                st["pcm"].append(audio.to_pcm16k(data, mime))
            except Exception as exc:                  # one sentence lost is better than a stopped reply
                st["failed"] += 1
                logger.warning("[🔄] event=voice_block_failed use_case=%s error=%s fallback=skip_sentence",
                               st["use_case"], str(exc)[:200])
                continue
            blocks.append({"seq": st["seq"], "text": sentence, "mime_type": out_mime,
                           "audio_b64": base64.b64encode(out).decode()})
            st["seq"] += 1
        return blocks

    def say_text(self, sid: str, body: dict) -> dict:
        st = self._stream(sid, "say")
        delta = str(body.get("delta") or "")
        st["text"] += delta
        if len(st["text"]) > int(self.get("echo.voice.max_chars", 1200) or 1200) * 4:
            return {"blocks": []}                     # very long replies: the text is there, the voice stops
        return {"blocks": self._say_blocks(st, st["cutter"].feed(delta))}

    def say_end(self, sid: str, body: dict | None = None) -> dict:
        st = self._stream(sid, "say")
        with self._lock:
            self._streams.pop(sid, None)
        if body and body.get("delta"):
            st["text"] += str(body["delta"])
        last = st["cutter"].feed(str(body["delta"])) if body and body.get("delta") else []
        blocks = self._say_blocks(st, [*last, *st["cutter"].flush()])
        blob_id = None
        keep = (body or {}).get("keep") or st.get("keep")
        if keep and st["pcm"]:
            try:
                frames = b"".join(audio.wav_frames(p)[0] for p in st["pcm"])
                whole = audio.wav_bytes(frames, 16000)
                blob_id = self._keep(keep, "generated", audio.encode(whole, "ogg_opus")[0], "audio/ogg",
                                     {"use_case": st["use_case"], "duration_s": audio.wav_duration(whole),
                                      "text": st["text"], "voice": st["voice"]})
            except Exception as exc:
                logger.warning("[🔄] event=voice_say_keep_failed error=%s", exc)
        return {"blocks": blocks, "failed": st["failed"], "blob_id": blob_id}

    def streams(self) -> int:
        self._sweep()
        return len(self._streams)


def _with_names(words: str, ident: dict[str, str]) -> str:
    """The recognition hint with the assistant's name and the owner's name first, so a renamed assistant is
    written right from the first word (docs/work/2026-11-16-name-everywhere)."""
    known = {w.strip().lower() for w in words.rstrip(".").split(",") if w.strip()}
    names = []
    for name in (ident.get("assistant"), ident.get("owner")):
        if name and name.lower() not in known and name not in names:
            names.append(name)
    if not names:
        return words
    rest = words.rstrip(".")
    return ", ".join([*names, *([rest] if rest else [])]) + "."
