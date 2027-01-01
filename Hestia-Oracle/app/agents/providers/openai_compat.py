"""Provider type ``openai`` — any OpenAI-compatible server: llama.cpp ``llama-server``, vLLM, LM Studio,
DeepSeek, OpenRouter, Groq…  Address and key come from the named provider (setting ``oracle.providers``,
key ``ORACLE_KEY_<NAME>``, optional for local servers).
Prompt cache: the static part of the prompt (before ``SYSTEM_PROMPT_DYNAMIC_BOUNDARY``) goes in the
system message so every request starts with the same prefix; llama-server reuses it with
``cache_prompt`` (setting), vLLM with automatic prefix caching (server flag).
Thinking: ``fast`` sends ``chat_template_kwargs.enable_thinking=false`` (Qwen3-style templates); Strata also gets
its own level (``reasoning_effort``), because without one it thinks at the highest at every answer.
Silence: Strata with no video memory left (a game, a video program) says it is ready and never answers. Its answers are
read piece by piece: no first piece in time (``_first_piece_sec``) = ``Silent``, and the list passes to the next model.
An answer read in pieces has an end: stuck on the same words (``endless``) or longer than ``ANSWER_SEC`` it is stopped.
"""
from __future__ import annotations

import base64
import json
import logging
import time
from typing import Any, Iterator

import requests

from agents.providers.base import LLMProvider, picked_level, split_static, think_level, tool_result
from agents.providers.endless import Watch

logger = logging.getLogger("hestia_oracle.providers.openai")


class Silent(requests.Timeout):
    """The program accepted the question and does not begin to answer."""


PATIENT_SEC = 600      # «use it anyway» while another program holds the graphics card
ANSWER_SEC = 600       # from its first piece: at a home card's pace about fifty pages


def _first_piece_sec(body: dict) -> float:
    """How long the first piece may take: the longer the question, the longer the reading (about 2,500 characters a
    second is a quarter of what a home graphics card does)."""
    return 20 + len(json.dumps(body, ensure_ascii=False)) / 2500


class OpenAICompatProvider(LLMProvider):
    TYPE = "openai"
    LABEL = "OpenAI compatible"
    BILLING = "Local server · free"
    CONFIG_FIELDS = (
        {"key": "base_url", "type": "string", "label": "Address (…/v1)"},
        {"key": "api_key", "type": "secret_ref", "label": "API key (ORACLE_KEY_<NAME>)"},
        {"key": "cache_prompt", "type": "bool", "label": "Reuse the prompt cache", "default": True},
        {"key": "timeout_sec", "type": "int", "label": "Timeout (seconds)", "default": 180},
    )
    CAPABILITIES = frozenset({"chat", "tools", "stream", "vision", "embed", "thinking"})

    # ── Introspection ─────────────────────────────────────────────────────
    def available(self) -> tuple[bool, str]:
        if not self.config.get("base_url"):
            return False, "address not set"
        return True, "ok"

    def _url(self, path: str) -> str:
        return f"{str(self.config['base_url']).rstrip('/')}/{path.lstrip('/')}"

    def _headers(self) -> dict:
        key = self.config.get("api_key")
        return {"Authorization": f"Bearer {key}"} if key else {}

    def list_models(self) -> list[str]:
        if not self.available()[0]:
            return []
        try:
            resp = requests.get(self._url("models"), headers=self._headers(), timeout=5)
            resp.raise_for_status()
            return [str(m.get("id")) for m in (resp.json() or {}).get("data") or [] if m.get("id")]
        except Exception as exc:
            logger.warning("[🔄] event=openai_list_models_failed error=%s", exc)
            return []

    # ── Request building ──────────────────────────────────────────────────
    @staticmethod
    def _messages(system: str, prompt: str, user_content: Any = None) -> list[dict]:
        static, dynamic = split_static(prompt)
        system_text = "\n\n".join(p for p in (system, static) if p)
        messages = [{"role": "system", "content": system_text}] if system_text else []
        messages.append({"role": "user", "content": user_content if user_content is not None
                         else (dynamic or prompt or "(empty)")})
        return messages

    def _home(self) -> bool:
        """A server of the user (llama-server, vLLM, LM Studio…), which knows the extensions below."""
        from core.services import llm_providers
        name = str(self.config.get("name") or "")
        return llm_providers.is_local(name) if llm_providers.get(name) else True

    def _strata(self) -> bool:
        from core.services import llm_providers
        return llm_providers.is_strata(str(self.config.get("name") or ""))

    def _body(self, model: str, messages: list[dict], thinking: Any, **extra) -> dict:
        body: dict[str, Any] = {"model": model, "messages": messages, **extra}
        from core.services import llm_providers
        picked = picked_level()
        if not self._home():
            if picked and llm_providers.hosted_by(self.config.get("base_url"), "deepseek.com"):
                body["thinking"] = {"type": "disabled" if picked == "none" else "enabled"}
            if picked and not (picked == "none" and "thinking" in body):
                body["reasoning_effort"] = picked
            return body     # cloud services (OpenAI, Groq…) refuse the fields they do not know: 400 at every call
        if self.config.get("cache_prompt"):
            body["cache_prompt"] = True  # llama-server extension; ignored by most other servers
        level = think_level(thinking)
        if picked:
            level = "fast" if picked == "none" else "normal"
        if level == "fast":
            body["chat_template_kwargs"] = {"enable_thinking": False}
        if self._strata():
            body["reasoning_effort"] = {"fast": "none", "normal": "low", "deep": "high"}[level] if not picked else picked
        return body

    def _timeout(self) -> tuple[int, int]:
        """(to connect, to answer): a computer that is off is passed over at once, a slow model has all its time."""
        from core.services import llm_providers
        return llm_providers.CONNECT_SEC, int(self.config["timeout_sec"])

    def _post(self, body: dict, stream: bool = False):
        ok, detail = self.available()
        if not ok:
            raise RuntimeError(f"openai provider unavailable: {detail}")
        resp = requests.post(self._url("chat/completions"), json=body, headers=self._headers(),
                             timeout=self._timeout(), stream=stream)
        if not self._home():
            from core.services import service_rules
            service_rules.note_headers(str(self.config.get("name") or ""), str(body.get("model") or ""), resp.headers)
        resp.raise_for_status()
        return resp

    def _chunks(self, body: dict) -> Iterator[dict]:
        """The pieces of a streamed answer. The clock is ours: while it is stuck Strata still sends keep-alive lines."""
        from core.services import background_jobs, live_turns, llm_bus, service_rules
        background_jobs.state(background_jobs.RUNNING)
        limit = _first_piece_sec(body) if self._strata() else 0
        if limit and service_rules.patient(str(self.config.get("name") or "")):
            limit = PATIENT_SEC
        started, waiting = time.monotonic(), bool(limit)
        watches: dict[str, Watch] = {}
        first = 0.0
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
        with self._post(body, stream=True) as resp:
            for raw in resp.iter_lines():
                live_turns.check_stop()          # «Stop», or the owner's turn that needs the card: leaving closes the
                llm_bus.check_cancel()           # connection, and only that makes the program stop writing
                line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
                data = None
                if line.startswith("data:"):
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        return
                    try:
                        data = json.loads(chunk)
                    except ValueError:
                        data = None
                if isinstance(data, dict):
                    if data.get("error"):
                        raise RuntimeError(f"{self.label}: {str(data['error'])[:200]}")
                    for choice in data.get("choices") or []:
                        delta = (choice or {}).get("delta") or {}
                        if (choice or {}).get("finish_reason") or any(v for k, v in delta.items() if k != "role"):
                            waiting = False
                            first = first or time.monotonic()
                        background_jobs.piece(delta.get("content"), delta.get("reasoning_content") or delta.get("reasoning"))
                        for key in ("content", "reasoning_content", "reasoning"):
                            watches.setdefault(key, Watch()).add(str(delta.get(key) or ""))
                        for tc in delta.get("tool_calls") or []:
                            watches.setdefault(f"call {tc.get('index')}", Watch()).add(
                                str((tc.get("function") or {}).get("arguments") or ""))
                    yield data
                if first and time.monotonic() - first > ANSWER_SEC:
                    raise requests.Timeout(f"an answer without end: stopped after {ANSWER_SEC}s")
                if waiting and time.monotonic() - started > limit:
                    raise Silent(f"no answer begun in {limit:.0f}s (video memory full?)")

    def _complete(self, body: dict) -> dict:
        """The whole answer, in the form of a call that is not streamed."""
        from core.services import live_turns
        if not self._strata() and not (self._home() and live_turns.running()):
            return self._post(body).json() or {}
        text: list[str] = []
        thought: list[str] = []
        calls: dict[int, dict] = {}
        data: dict = {}
        ended = False
        for piece in self._chunks(body):
            data.update({k: piece[k] for k in ("model", "usage", "timings") if piece.get(k)})
            for choice in piece.get("choices") or []:
                delta = (choice or {}).get("delta") or {}
                ended = ended or bool((choice or {}).get("finish_reason"))
                text.append(str(delta.get("content") or ""))
                thought.append(str(delta.get("reasoning_content") or ""))
                for tc in delta.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    call = calls.setdefault(int(tc.get("index") or 0), {"name": "", "arguments": ""})
                    call["name"] += str(fn.get("name") or "")
                    call["arguments"] += str(fn.get("arguments") or "")
        if not ended:
            raise RuntimeError(f"{self.label}: the answer stopped halfway")
        message = {"content": "".join(text), "reasoning_content": "".join(thought),
                   "tool_calls": [{"function": calls[i]} for i in sorted(calls)]}
        return {**data, "choices": [{"message": message}]}

    def _stats(self, model: str, data: dict) -> None:
        try:
            from core.services import llm_stats
            llm_stats.record_openai(self.label, model, data)
        except Exception as exc:
            logger.debug("event=openai_stats_failed error=%s", exc)

    @staticmethod
    def _message(data: dict) -> dict:
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") if isinstance(choices[0], dict) else None
        return msg if isinstance(msg, dict) else {}

    @staticmethod
    def _reasoning(msg: dict) -> str:
        return str(msg.get("reasoning_content") or msg.get("reasoning") or "").strip()

    # ── Calls ─────────────────────────────────────────────────────────────
    def ask(self, model: str, system: str, prompt: str, thinking: Any = None) -> str:
        data = self._complete(self._body(model, self._messages(system, prompt), thinking))
        self._stats(model, data)
        return str(self._message(data).get("content") or "").strip()

    def ask_with_tools(self, model: str, system: str, prompt: str, tools: list[dict],
                       thinking: Any = None) -> dict:
        specs = [{
            "type": "function",
            "function": {
                "name": str(t.get("name", "")).strip(),
                "description": str(t.get("description", "")).strip(),
                "parameters": t.get("parameters") or {"type": "object", "properties": {}},
            },
        } for t in tools if str(t.get("name", "")).strip()]
        body = self._body(model, self._messages(system, prompt), thinking, **({"tools": specs} if specs else {}))
        data = self._complete(body)
        self._stats(model, data)
        msg = self._message(data)
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = (tc or {}).get("function") or {}
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args) if args.strip() else {}
                except ValueError:
                    args = {}
            calls.append({"name": str(fn.get("name") or ""), "params": args if isinstance(args, dict) else {}})
        return tool_result(calls, text=str(msg.get("content") or "").strip(), reasoning=self._reasoning(msg))

    def ask_stream(self, model: str, system: str, prompt: str, thinking: Any = None) -> Iterator[str]:
        for data in self._chunks(self._body(model, self._messages(system, prompt), thinking)):
            if data.get("usage") or data.get("timings"):
                self._stats(model, data)
            for choice in data.get("choices") or []:
                token = ((choice or {}).get("delta") or {}).get("content")
                if token:
                    yield token

    def ask_with_attachment(self, model: str, system: str, file_bytes: bytes, mime_type: str,
                            prompt: str, thinking: Any = None) -> str:
        if not mime_type.startswith("image/"):
            return super().ask_with_attachment(model, system, file_bytes, mime_type, prompt, thinking)
        url = f"data:{mime_type};base64,{base64.b64encode(file_bytes).decode('ascii')}"
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}]
        data = self._complete(self._body(model, self._messages(system, "", content), thinking))
        self._stats(model, data)
        return str(self._message(data).get("content") or "").strip()

    def embed(self, model: str, text: str) -> list[float]:
        resp = requests.post(self._url("embeddings"), json={"model": model, "input": text},
                             headers=self._headers(), timeout=self._timeout())
        resp.raise_for_status()
        rows = (resp.json() or {}).get("data") or [{}]
        return list(rows[0].get("embedding") or [])
