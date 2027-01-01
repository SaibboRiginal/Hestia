import io
import os
import time
import logging
import requests
import json
from google import genai
from google.genai import types

from agents.providers import get_provider, is_provider_type
from agents.providers.base import picked_level
from core.services.llm_providers import CONNECT_SEC

logger = logging.getLogger(f"hestia_oracle.{__name__}")

# Said here, not left to the library: google-genai 3 moved its default to «v1», where the «…-latest» names of the
# default chains do not exist (404 on every call, 2026-12-22). The model list is read from the same version.
GEMINI_API_VERSION = "v1beta"


def ollama_post(url: str, payload: dict, timeout: float) -> dict:
    """One Ollama call (``/api/generate`` or ``/api/chat``) that the owner's turn can stop (llm_bus ``Preempted``).

    A background call holding the local worker is sent as a stream and read chunk by chunk: when the bus asks it
    to stop, the connection is closed (Ollama stops generating, the GPU is free) and ``Preempted`` is raised.
    The chunks are merged back into the same dict a non-streamed answer has (text, thinking, tool calls, stats).
    Any other call is sent as before."""
    from core.services import live_turns, llm_bus
    if not live_turns.running() and (getattr(llm_bus._held, "cancel", None) is None or llm_bus.current() == llm_bus.CHAT):
        response = requests.post(url, json=payload, timeout=(min(CONNECT_SEC, timeout), timeout))
        response.raise_for_status()
        return response.json() or {}
    from core.services import background_jobs
    background_jobs.state(background_jobs.RUNNING)
    body = {**payload, "stream": True}
    started = time.monotonic()
    texts: list[str] = []
    thoughts: list[str] = []
    contents: list[str] = []
    msg_thoughts: list[str] = []
    tool_calls: list = []
    final: dict = {}
    has_message = False
    with requests.post(url, json=body, timeout=(min(CONNECT_SEC, timeout), timeout), stream=True) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            live_turns.check_stop()
            llm_bus.check_cancel()    # leaving the with-block closes the connection
            if time.monotonic() - started > float(timeout):
                raise requests.Timeout(f"Ollama answer longer than {timeout}s")
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except ValueError:
                continue
            said = chunk.get("message") if isinstance(chunk.get("message"), dict) else {}
            background_jobs.piece(chunk.get("response") or said.get("content"), chunk.get("thinking") or said.get("thinking"))
            texts.append(str(chunk.get("response") or ""))
            thoughts.append(str(chunk.get("thinking") or ""))
            msg = chunk.get("message")
            if isinstance(msg, dict):
                has_message = True
                contents.append(str(msg.get("content") or ""))
                msg_thoughts.append(str(msg.get("thinking") or ""))
                if isinstance(msg.get("tool_calls"), list):
                    tool_calls.extend(msg["tool_calls"])
            if chunk.get("done"):
                final = chunk
                break
    llm_bus.check_cancel()
    out = dict(final)
    out["response"] = "".join(texts)
    if any(thoughts):
        out["thinking"] = "".join(thoughts)
    if has_message:
        out["message"] = {"role": "assistant", "content": "".join(contents),
                          **({"thinking": "".join(msg_thoughts)} if any(msg_thoughts) else {}),
                          **({"tool_calls": tool_calls} if tool_calls else {})}
    return out


_OPENAPI_KEYS = {"type", "description", "enum", "properties", "required", "items", "format", "nullable",
                 "minimum", "maximum", "minItems", "maxItems", "anyOf", "default", "title"}


def _openapi_subset(schema):
    """JSON Schema → the subset the old ``parameters`` field takes: unknown keys dropped, arrays get ``items``."""
    if not isinstance(schema, dict):
        return schema
    out = {k: v for k, v in schema.items() if k in _OPENAPI_KEYS}
    if isinstance(out.get("properties"), dict):
        out["properties"] = {k: _openapi_subset(v) for k, v in out["properties"].items()}
    if out.get("type") == "array":
        out["items"] = _openapi_subset(out.get("items") or {"type": "string"})
    if isinstance(out.get("anyOf"), list):
        out["anyOf"] = [_openapi_subset(v) for v in out["anyOf"]]
    return out


class UniversalAgent:
    """One provider + model. *provider* is a named provider (``core.services.llm_providers``: ``ollama``,
    ``gemini``, ``deepseek``…); ``self.provider`` is its type (standard), ``self.provider_name`` its name.
    Fallback across models is not here: ``llm_chains.ChainAgent`` tries the steps of a chain."""

    def __init__(self, role_prompt: str = "", provider: str = "", model_name: str = "", thinking: bool = True,
                 label: str = ""):
        from core.services import llm_providers
        self.role_prompt = role_prompt
        self.label = label or "generic"  # use case, for runtime stats
        self.provider_name = str(provider or "").strip().lower()
        self.provider = llm_providers.type_of(self.provider_name) or self.provider_name
        self.model_name = model_name
        self.thinking = thinking
        self.client = None
        # Provider types in agents/providers (openai, anthropic, claude_cli): every call is delegated.
        self._impl = None

        if is_provider_type(self.provider_name):
            self._impl = get_provider(self.provider_name)
            self._impl.label = self.label
            ok, detail = self._impl.available()
            if not ok:
                logger.debug("event=llm_provider_unavailable provider=%s model=%s detail=%s",
                             self.provider_name, self.model_name, detail)

        elif self.provider == "gemini":
            api_key = llm_providers.api_key(self.provider_name)
            if api_key:
                self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version=GEMINI_API_VERSION))

        elif self.provider == "ollama":
            self._init_ollama_defaults()

    def available(self) -> tuple[bool, str]:
        """Can this provider be called now (key, login, address)? No network probe."""
        from core.services import llm_providers
        return llm_providers.available(self.provider_name)

    def _init_ollama_defaults(self) -> None:
        from core.services import llm_providers
        self.ollama_url = f"{llm_providers.url(self.provider_name or 'ollama')}/api/generate"

    # Timeouts / tool-call mode: central settings, read at every call (live).
    @property
    def ollama_timeout_sec(self) -> int:
        from core.services import oracle_settings
        return oracle_settings.get_int(oracle_settings.OLLAMA_TIMEOUT, 1)

    @property
    def ollama_embed_timeout_sec(self) -> int:
        from core.services import oracle_settings
        return oracle_settings.get_int(oracle_settings.OLLAMA_EMBED_TIMEOUT, 1)

    @property
    def ollama_tool_call_mode(self) -> str:
        from core.services import oracle_settings
        return str(oracle_settings.settings.get(oracle_settings.OLLAMA_TOOL_MODE) or "auto").strip().lower()

    def _ollama_options(self) -> dict:
        """keep_alive, and num_ctx only when the window is forced from Hestia: identical on every call (no model
        reload). On «automatic» Ollama keeps the window the owner set there (core.services.local_window)."""
        from core.services import oracle_settings
        opts = oracle_settings.ollama_request_options(self.model_name)
        self._sent_num_ctx = int(opts["options"].get("num_ctx") or 0)
        return opts

    def _ollama_stats(self, data: dict, prompt_chars: int) -> None:
        try:
            from core.services import llm_stats, local_window
            local_window.note_call(self.model_name, getattr(self, "_sent_num_ctx", 0), self.ollama_url)
            llm_stats.record_ollama(self.label, self.model_name, data, prompt_chars)
        except Exception as exc:  # stats never break a call
            logger.debug("event=ollama_stats_failed error=%s", exc)

    def _gemini_stats(self, response) -> None:
        try:
            from core.services import llm_stats
            llm_stats.record_gemini(self.label, self.model_name, response)
        except Exception as exc:  # stats never break a call
            logger.debug("event=gemini_stats_failed error=%s", exc)

    # ─────────────────────────────────────────────────────────────────
    #  Internal retry helper
    # ─────────────────────────────────────────────────────────────────

    def _with_retry(self, fn, *args, **kwargs):
        """Call fn(*args, **kwargs) with exponential backoff on failure.

        Raises the last exception if all attempts are exhausted.
        """
        from core.services import oracle_settings
        max_retries = oracle_settings.get_int(oracle_settings.LLM_RETRIES, 1)
        base_delay = oracle_settings.get_float(oracle_settings.LLM_RETRY_DELAY, 0.0)
        from core.services import llm_chains
        last_exc = None
        from core.services import llm_bus
        for attempt in range(max_retries):
            try:
                return fn(*args, **kwargs)
            except llm_bus.Preempted:
                raise    # stopped for the owner's turn: the bus puts it back in line
            except Exception as exc:
                last_exc = exc
                if llm_chains.is_quota_error(exc):  # out of quota: retrying is useless, the chain moves on
                    raise
                if attempt < max_retries - 1:
                    delay = base_delay * (2 ** attempt)
                    time.sleep(delay)
        raise last_exc

    # ─────────────────────────────────────────────────────────────────
    #  Core ask
    # ─────────────────────────────────────────────────────────────────

    def _ollama_think(self, thinking=None) -> bool | str:
        """Ollama's ``think``: the level picked for the conversation, else what the chat mode asks."""
        picked = picked_level()
        if picked:
            return {"none": False, "on": True}.get(picked, picked)
        return bool(thinking if thinking is not None else self.thinking)

    def _gemini_config(self, **extra) -> types.GenerateContentConfig:
        """System prompt and, when one was picked for the conversation, the level of reasoning."""
        picked = picked_level()
        if picked:
            extra["thinking_config"] = {"thinking_level": picked.upper()}
        return types.GenerateContentConfig(system_instruction=self.role_prompt, **extra)

    def _level(self, thinking=None):
        """Thinking level for a provider type: the use-case setting can switch it off."""
        if not self.thinking:
            return False
        return True if thinking is None else thinking

    def ask(self, user_message: str, thinking: bool | str | None = None) -> str:
        if self._impl is not None:  # provider SDK/CLI handles its own retries
            return self._impl.ask(self.model_name, self.role_prompt, user_message, self._level(thinking))
        return self._with_retry(self._ask_once, user_message, thinking=thinking)

    def ask_with_tools(self, user_message: str, tools: list[dict], thinking: bool | None = None) -> dict:
        """Ask model with native tool-calling when provider/model supports it.

        When *thinking* is not None, it overrides ``self.thinking`` for this
        call only — safe for concurrent sessions sharing the same agent instance.

        Returns:
          {"tool_call": {"name": str, "params": dict}, "text": str}
          or
          {"tool_call": None, "text": str}
        """
        if self._impl is not None:
            return self._impl.ask_with_tools(self.model_name, self.role_prompt, user_message, tools,
                                             self._level(thinking))
        return self._with_retry(self._ask_with_tools_once, user_message, tools, thinking=thinking)

    def _ask_with_tools_once(self, user_message: str, tools: list[dict], thinking: bool | None = None) -> dict:
        if not tools:
            return {"tool_call": None, "text": self._ask_once(user_message, thinking=thinking)}

        if self.provider == "gemini":
            return self._ask_with_tools_gemini(user_message, tools)

        if self.provider == "ollama":
            if self.ollama_tool_call_mode in {"native", "auto"}:
                try:
                    return self._ask_with_tools_ollama_native(user_message, tools, thinking=thinking)
                except Exception as exc:
                    from core.services import llm_bus
                    if self.ollama_tool_call_mode == "native" or isinstance(exc, llm_bus.Preempted):
                        raise
                    logger.trace(
                        "event=ollama_native_tool_call_fallback Ollama native tool calling unavailable, falling back to prompt mode: %s", exc)
            # prompt fallback for models without native tool calling
            return {
                "tool_call": None,
                "text": self._ask_once(user_message, thinking=thinking),
            }

        return {"tool_call": None, "text": self._ask_once(user_message, thinking=thinking)}

    def _ask_once(self, user_message: str, thinking: bool | None = None) -> str:
        if self.provider == "gemini":
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=user_message,
                config=self._gemini_config()
            )
            self._gemini_stats(response)
            return (response.text or "").strip()  # None when Gemini blocks/empty

        elif self.provider == "ollama":
            payload = {
                "model": self.model_name,
                "prompt": f"{self.role_prompt}\n\nUser: {user_message}\nAnswer:",
                "stream": False,
                **self._ollama_options(),
            }
            _think = payload["think"] = self._ollama_think(thinking)
            data = ollama_post(self.ollama_url, payload, self.ollama_timeout_sec)
            self._ollama_stats(data, len(payload["prompt"]))
            raw = str(data.get("response", "") or "").strip()
            reasoning_raw = str(data.get("reasoning_content") or data.get("thinking") or "").strip()
            logger.info(
                "event=ollama_ask_thinking_response model=%s think=%s "
                "reasoning_len=%d response_len=%d response_keys=%s",
                self.model_name, _think, len(reasoning_raw), len(raw),
                sorted(data.keys()) if data else [])
            return raw

        raise RuntimeError(f"Unknown provider: {self.provider}")

    def _ask_with_tools_gemini(self, user_message: str, tools: list[dict]) -> dict:
        # parameters_json_schema takes the tools' JSON Schema as is: the OpenAPI-subset `parameters` field is
        # refused by the SDK (contentMediaType) or by the API (array without items) and one bad tool fails the call.
        declarations: list[types.FunctionDeclaration] = []
        for tool in tools:
            schema = tool.get("parameters") or {"type": "object", "properties": {}}
            decl = {"name": str(tool.get("name", "")).strip(), "description": str(tool.get("description", "")).strip()}
            if "parameters_json_schema" in types.FunctionDeclaration.model_fields:
                decl["parameters_json_schema"] = schema
            else:   # google-genai < 1.20 (CI pins an older httpx): the OpenAPI subset, cleaned
                decl["parameters"] = _openapi_subset(schema)
            declarations.append(types.FunctionDeclaration(**decl))

        response = self.client.models.generate_content(
            model=self.model_name,
            contents=user_message,
            config=self._gemini_config(tools=[types.Tool(function_declarations=declarations)]),
        )
        self._gemini_stats(response)

        # Native function call path
        fn_calls = getattr(response, "function_calls", None) or []
        if fn_calls:
            calls = [{"name": str(getattr(c, "name", "") or ""), "params": dict(getattr(c, "args", {}) or {})}
                     for c in fn_calls]      # Gemini may ask for several at once: all of them run
            return {"tool_call": calls[0], "tool_calls": calls, "text": ""}

        # Candidate parts fallback path
        try:
            candidates = getattr(response, "candidates", None) or []
            if candidates:
                parts = getattr(candidates[0].content, "parts", None) or []
                for part in parts:
                    fn = getattr(part, "function_call", None)
                    if fn:
                        return {
                            "tool_call": {
                                "name": str(getattr(fn, "name", "") or ""),
                                "params": dict(getattr(fn, "args", {}) or {}),
                            },
                            "text": "",
                        }
        except Exception:
            pass

        return {"tool_call": None, "text": (response.text or "").strip()}

    def _ask_with_tools_ollama_native(self, user_message: str, tools: list[dict], thinking: bool | None = None) -> dict:
        chat_url = self.ollama_url.replace("/api/generate", "/api/chat")
        ollama_tools = [
            {
                "type": "function",
                "function": {
                    "name": str(t.get("name", "")).strip(),
                    "description": str(t.get("description", "")).strip(),
                    "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                },
            }
            for t in tools
        ]
        # Hestia's persona stays the system prompt (identity and tone: a separate «tool-calling engine» prompt made
        # local models answer «I am Hestia's reasoning engine», docs/work/2026-11-06-living-hestia v1.3);
        # a short tool rule is added after it. The agent-loop preamble with the tool list is in *user_message*.
        _TOOL_CALLING_SYSTEM = "\n\n".join(p for p in (self.role_prompt.strip(), (
            "TOOLS: if a tool is needed to answer or act, call it before writing. "
            "If none is needed, just answer, as yourself.")) if p)
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": _TOOL_CALLING_SYSTEM},
                {"role": "user", "content": user_message},
            ],
            "tools": ollama_tools,
            "stream": False,
            **self._ollama_options(),
        }
        _think = payload["think"] = self._ollama_think(thinking)

        logger.info(
            "event=ollama_tool_call_thinking model=%s think=%s tool_count=%d",
            self.model_name, _think, len(ollama_tools))
        logger.trace(
            "event=ollama_native_tool_call_request model=%s tool_count=%d "
            "prompt_len=%d system_len=%d",
            self.model_name, len(ollama_tools), len(user_message),
            len(_TOOL_CALLING_SYSTEM))

        t_req = time.time()
        data = ollama_post(chat_url, payload, self.ollama_timeout_sec)
        elapsed_ms = int((time.time() - t_req) * 1000)
        # Tool schemas are part of the prompt too; their JSON length approximates their tokens.
        self._ollama_stats(data, len(_TOOL_CALLING_SYSTEM) + len(user_message)
                           + len(json.dumps(ollama_tools, ensure_ascii=False)))

        message = data.get("message") if isinstance(
            data.get("message"), dict) else {}

        tool_calls = message.get("tool_calls") if isinstance(
            message.get("tool_calls"), list) else []
        content_text = str(message.get("content", "") or "").strip()
        reasoning_text = str(message.get("reasoning_content") or message.get("thinking") or "").strip()
        # Some models embed thinking in content with <｜end▁of▁thinking｜>/ thinking markers
        if not reasoning_text and " thinking" in (message.get("content", "") or "").lower():
            parts = (message.get("content", "") or "").split("<｜end▁of▁thinking｜>")
            if len(parts) > 1:
                reasoning_text = parts[0].replace(" thinking", "").strip()
                content_text = parts[1].strip()

        logger.info(
            "event=ollama_tool_call_thinking_response think=%s "
            "reasoning_len=%d content_len=%d tool_calls=%d msg_keys=%s",
            _think, len(reasoning_text), len(content_text),
            len(tool_calls), sorted(message.keys()) if message else [])
        logger.trace(
            "event=ollama_native_tool_call_response elapsed_ms=%d "
            "tool_calls_count=%d content_len=%d reasoning_len=%d content_preview=%s",
            elapsed_ms, len(tool_calls), len(content_text),
            len(reasoning_text),
            json.dumps(content_text[:150], ensure_ascii=False))

        if tool_calls:
            parsed: list[dict] = []
            for tc in tool_calls:
                tc_dict = tc if isinstance(tc, dict) else {}
                fn = tc_dict.get("function") if isinstance(
                    tc_dict.get("function"), dict) else {}
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                name = str(fn.get("name", "") or "")
                if name:
                    parsed.append({
                        "name": name,
                        "params": args if isinstance(args, dict) else {},
                    })

            if parsed:
                logger.info(
                    "event=ollama_native_tool_calls_selected count=%d tools=%s "
                    "reasoning_len=%d elapsed_ms=%d",
                    len(parsed),
                    [t["name"] for t in parsed],
                    len(reasoning_text), elapsed_ms)
                return {
                    "tool_calls": parsed,
                    "tool_call": parsed[0],  # Backward-compat: first tool
                    "text": "",
                    "reasoning_content": reasoning_text,
                }

        logger.info(
            "event=ollama_native_no_tool_call content=%s reasoning_len=%d elapsed_ms=%d",
            json.dumps(content_text[:120], ensure_ascii=False),
            len(reasoning_text), elapsed_ms)
        return {
            "tool_calls": [],
            "tool_call": None,
            "text": content_text,
            "reasoning_content": reasoning_text,
        }

    # ─────────────────────────────────────────────────────────────────
    #  Token-level streaming
    # ─────────────────────────────────────────────────────────────────

    def ask_stream(self, user_message: str):
        """Yield incremental token strings as they arrive from the provider.

        Falls back to a single chunk if the provider does not support streaming.
        """
        if self._impl is not None:
            yield from self._impl.ask_stream(self.model_name, self.role_prompt, user_message, self._level())
        elif self.provider == "gemini":
            yield from self._ask_stream_gemini(user_message)
        elif self.provider == "ollama":
            yield from self._ask_stream_ollama(user_message)
        else:
            yield self.ask(user_message)

    def _ask_stream_gemini(self, user_message: str):
        try:
            last = None
            for chunk in self.client.models.generate_content_stream(
                model=self.model_name,
                contents=user_message,
                config=self._gemini_config(),
            ):
                last = chunk
                if chunk.text:
                    yield chunk.text
            if last is not None:  # the last chunk carries the usage of the whole call
                self._gemini_stats(last)
        except Exception as exc:
            raise RuntimeError(
                f"Gemini stream error ({self.model_name}): {exc}") from exc

    def _ask_stream_ollama(self, user_message: str):
        import json as _json
        from core.services import live_turns
        payload = {
            "model": self.model_name,
            "prompt": f"{self.role_prompt}\n\nUser: {user_message}\nAnswer:",
            "stream": True,
            **self._ollama_options(),
        }
        payload["think"] = self._ollama_think()
        try:
            with requests.post(
                self.ollama_url,
                json=payload,
                timeout=(min(CONNECT_SEC, self.ollama_timeout_sec), self.ollama_timeout_sec),
                stream=True,
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    live_turns.check_stop()
                    if not line:
                        continue
                    try:
                        data = _json.loads(line)
                    except ValueError:
                        continue
                    token = data.get("response", "")
                    if token:
                        yield token
                    if data.get("done"):
                        self._ollama_stats(data, len(payload["prompt"]))
                        break
        except Exception as exc:
            raise RuntimeError(f"Ollama stream error: {exc}") from exc

    # ─────────────────────────────────────────────────────────────────
    #  Backward-compat alias
    # ─────────────────────────────────────────────────────────────────

    def complete(self, prompt: str) -> str:
        """Alias for ask() — kept for backward compatibility."""
        return self.ask(prompt)

    def ask_with_attachment(
        self,
        file_bytes: bytes,
        mime_type: str,
        user_message: str,
    ) -> str:
        """Reason over an attached document or image together with the user message.

        Supports any MIME type that the underlying provider can handle:
        - Gemini: all image types + application/pdf (native support).
        - Ollama: image/* via base64 in the images field; any other file is
          turned into text before the call (RuntimeError when it has none).

        Raises ``RuntimeError`` on provider error.
        """
        if self._impl is not None:
            return self._impl.ask_with_attachment(self.model_name, self.role_prompt, file_bytes, mime_type,
                                                  user_message, self._level())
        if self.provider == "gemini":
            return self._ask_with_attachment_gemini(file_bytes, mime_type, user_message)
        elif self.provider == "ollama":
            return self._ask_with_attachment_ollama(file_bytes, mime_type, user_message)
        return self.ask(user_message)

    # ─────────────────────────────────────────────────────────────────
    #  Attachment helpers
    # ─────────────────────────────────────────────────────────────────

    def _ask_with_attachment_gemini(
        self, file_bytes: bytes, mime_type: str, user_message: str
    ) -> str:
        try:
            file_part = types.Part.from_bytes(
                data=file_bytes, mime_type=mime_type)
            contents = [file_part, user_message]
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=self._gemini_config(),
            )
            return (response.text or "").strip()  # None when Gemini blocks/empty
        except Exception as exc:
            raise RuntimeError(
                f"Gemini attachment error ({self.model_name}): {exc}") from exc

    def _ask_with_attachment_ollama(
        self, file_bytes: bytes, mime_type: str, user_message: str
    ) -> str:
        if mime_type.startswith("image/"):
            import base64
            image_b64 = base64.b64encode(file_bytes).decode("utf-8")
            payload = {
                "model": self.model_name,
                "prompt": f"{self.role_prompt}\n\nUser: {user_message}\nAnswer:",
                "images": [image_b64],
                "stream": False,
                **self._ollama_options(),
            }
            payload["think"] = self._ollama_think()
            try:
                return str(ollama_post(self.ollama_url, payload, self.ollama_timeout_sec).get("response", "")).strip()
            except Exception as exc:
                raise RuntimeError(f"Ollama vision error: {exc}") from exc

        from agents.providers.base import with_file_text
        return self.ask(with_file_text(file_bytes, mime_type, user_message))

    def embed(self, text: str) -> list[float]:
        return _fit_embedding(self._embed_raw(text))

    def _embed_raw(self, text: str) -> list[float]:
        if self._impl is not None:
            return self._impl.embed(self.model_name, text)
        if self.provider == "gemini":
            try:
                response = self.client.models.embed_content(
                    model=self.model_name,
                    contents=text,
                    config=types.EmbedContentConfig(
                        task_type="RETRIEVAL_QUERY",
                        output_dimensionality=_EMBED_DIM,
                    )
                )
                return response.embeddings[0].values
            except Exception as e:
                raise RuntimeError(f"Gemini Embedding Error: {e}")

        elif self.provider == "ollama":
            embed_url = self.ollama_url.replace(
                "/api/generate", "/api/embeddings").replace("/api/chat", "/api/embeddings")
            try:
                response = requests.post(embed_url, json={
                    "model": self.model_name,
                    "prompt": text,
                    "keep_alive": self._ollama_options()["keep_alive"],
                }, timeout=self.ollama_embed_timeout_sec)
                if response.status_code >= 400 and "context length" in response.text:
                    # a model that reads little text (all-minilm: 256 words): Ollama cuts it on this path
                    response = requests.post(embed_url.replace("/api/embeddings", "/api/embed"), json={
                        "model": self.model_name, "input": text, "truncate": True,
                        "keep_alive": self._ollama_options()["keep_alive"]}, timeout=self.ollama_embed_timeout_sec)
                    response.raise_for_status()
                    return (response.json().get("embeddings") or [[]])[0]
                response.raise_for_status()
                return response.json().get("embedding", [])
            except Exception as e:
                raise RuntimeError(f"Ollama Embedding Error: {e}")
        return []


# ─────────────────────────────────────────────────────────────────────
#  Module-level helpers
# ─────────────────────────────────────────────────────────────────────

# Archive stores Vector(768). qwen3-embedding (1024) and gemini-embedding-001
# (3072) are Matryoshka models: truncating + L2-renormalizing to 768 keeps them
# usable; before, every vector was dropped and semantic search was silently off.
_EMBED_DIM = int(os.getenv("ORACLE_EMBED_DIM", "768"))


def _fit_embedding(vec) -> list[float]:
    vec = [float(x) for x in (vec or [])]
    if not vec or len(vec) == _EMBED_DIM:
        return vec
    vec = vec[:_EMBED_DIM]
    norm = sum(x * x for x in vec) ** 0.5 or 1.0
    # a shorter vector (all-minilm: 384) is completed with zeros: distances between two of them do not change
    return [x / norm for x in vec] + [0.0] * (_EMBED_DIM - len(vec))
