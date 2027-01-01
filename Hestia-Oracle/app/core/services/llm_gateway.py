"""LLM gateway — Oracle is the single owner of LLM provider access.

Other services (Hephaestus Forge, ...) never hold provider URLs or API keys: they send an
OpenAI-compatible chat body (messages + tools) with their ``use_case`` (default ``forge.code``) and
Oracle walks that use case's chain (``llm_chains``): each step is forwarded to its provider in the
OpenAI chat-completions shape (Ollama through its native ``/api/chat`` so ``num_ctx`` is honoured;
Gemini and Anthropic through their OpenAI-compatible endpoints). A step out of quota is skipped until its
reset, any other failure moves to the next step. The Claude subscription CLI answers the chats without ``tools``
(modules reading a photo or a text) and is skipped for the ones with tools (Forge has its own way to Claude Code).
"""
from __future__ import annotations

import json
import logging
from typing import Any

import requests

from core.services import llm_bus, llm_chains, llm_providers, llm_stats, llm_usage

logger = logging.getLogger("hestia_oracle.llm_gateway")

DEFAULT_USECASE = "forge.code"
_CLOUD_TYPES = {"gemini", "anthropic", "claude_cli"}


def _chat_timeout() -> float:
    from core.services import oracle_settings
    return float(oracle_settings.get_int(oracle_settings.GATEWAY_CHAT_TIMEOUT, 1))


def _openai_base(provider: str) -> str:
    """OpenAI-compatible base (…/v1) of a named provider, or "" when its standard has none."""
    ptype = llm_providers.type_of(provider)
    if ptype in ("openai", "llamacpp"):
        return llm_providers.url(provider).rstrip("/")
    if ptype == "gemini":
        return f"{llm_providers.url(provider).rstrip('/')}/v1beta/openai"
    if ptype == "anthropic":
        return f"{llm_providers.url(provider).rstrip('/')}/v1"
    return ""


def billed(provider: str) -> bool:
    """Whether calls to *provider* cost money / subscription quota (Forge permission group «cloud»)."""
    ptype = llm_providers.type_of(provider)
    return ptype in _CLOUD_TYPES or (ptype == "openai" and bool(llm_providers.api_key(provider)))


def _chat_steps(use_case: str, tools: bool = True) -> list[tuple[int, dict]]:
    out = []
    for i, step in llm_chains.usable(use_case, with_model=False):
        ptype = llm_providers.type_of(step["provider"])
        if ptype != "ollama" and not _openai_base(step["provider"]) and (tools or ptype != "claude_cli"):
            continue
        out.append((i, step))
    return out


def usecase_status(use_case: str) -> dict[str, Any]:
    """What a chat on *use_case* would use now (Forge ``available()``): model, window, billing."""
    use_case = str(use_case or DEFAULT_USECASE).strip().lower()
    cfg = llm_chains.usecase_config(use_case)
    steps = _chat_steps(use_case)
    if not steps:
        return {"use_case": use_case, "chain": cfg["chain"], "available": False,
                "detail": f"no usable step in chain '{cfg['chain']}' (keys, addresses or quota)"}
    _, first = steps[0]
    from agents.providers import model_window
    window = model_window(first["provider"], first["model"])   # read from the provider, local or cloud
    return {"use_case": use_case, "chain": cfg["chain"], "available": True, "detail": "ok",
            "provider": first["provider"], "model": first["model"], "context_window": window,
            "billed": any(billed(step["provider"]) for _, step in steps),
            "steps": [{"provider": s["provider"], "model": s["model"]} for _, s in steps]}


class LLMGatewayError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class _StepError(Exception):
    def __init__(self, message: str, status_code: int = 502, response=None):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


def chat(body: dict[str, Any]) -> dict[str, Any]:
    """Forward an OpenAI-compatible chat completion along a use case's chain.

    body: {use_case?, messages, tools?, temperature?, max_tokens?, tool_choice?}
    Returns the provider's JSON (``choices[0].message`` ...) + ``hestia_step`` (which step answered).
    """
    if not isinstance(body.get("messages"), list) or not body["messages"]:
        raise LLMGatewayError("messages required")
    use_case = str(body.get("use_case") or DEFAULT_USECASE).strip().lower()
    from core.services import background_jobs
    with background_jobs.begin(use_case, _last_words(body["messages"])) as job:
        return _along(job, use_case, body)


def _last_words(messages: list) -> str:
    """What the model is told now: the last message (the ones before were told in the calls before)."""
    last = messages[-1] if isinstance(messages[-1], dict) else {}
    content = last.get("content")
    if isinstance(content, list):       # parts: the texts, never a picture
        content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content or "")


def _told(data: dict[str, Any]) -> dict[str, Any]:
    """The answer of a provider as ``background_jobs`` reads it."""
    message = ((data.get("choices") or [{}])[0] or {}).get("message") or {}
    return {"text": message.get("content") or "", "reasoning_content": message.get("reasoning_content") or "",
            "tool_calls": [{"name": (c.get("function") or {}).get("name"), "params": (c.get("function") or {}).get("arguments")}
                           for c in message.get("tool_calls") or [] if isinstance(c, dict)]}


def _along(job, use_case: str, body: dict[str, Any]) -> dict[str, Any]:
    from core.services import background_jobs
    chain_name = llm_chains.usecase_config(use_case)["chain"]
    errors: list[str] = []
    llm_chains.wait_card(use_case)
    for index, step in _chat_steps(use_case, tools=bool(body.get("tools"))):
        provider, model = step["provider"], step["model"]
        job.trying(provider, model)
        with llm_usage.step(use_case, chain_name, index, provider, model) as usage, background_jobs.writing(job):
            try:
                call = {"ollama": _chat_ollama, "claude_cli": _chat_claude}.get(
                    llm_providers.type_of(provider), _chat_openai)
                # A local model serves one call at a time: in line with the chat and everything else (llm_bus).
                data = llm_chains._in_line(provider, use_case, lambda: call(provider, model, body))
                if call is not _chat_claude:      # the CLI provider counts its own calls
                    llm_stats.record_openai(use_case, model, data)
            except llm_bus.Expired as exc:      # the caller gave up while in line: no other step either
                raise LLMGatewayError(str(exc), 504)
            except Exception as exc:      # a page instead of JSON, a broken answer…: the next step goes on
                quota = llm_chains.is_quota_error(exc)
                llm_usage.finish(usage, "quota" if quota else "error", str(exc)[:300])
                if quota:
                    llm_chains.mark_exhausted(provider, model, exc)
                else:
                    logger.warning("[🔄] event=llm_gateway_step_failed use_case=%s provider=%s model=%s error=%s",
                                   use_case, provider, model, str(exc)[:200])
                errors.append(f"{provider}/{model}: {str(exc)[:160]}")
                job.failed(provider, model, exc)
                continue
        llm_usage.finish(usage)
        job.answered(_told(data))
        llm_chains.note_outcome(use_case, index)
        data["hestia_step"] = {"use_case": use_case, "chain": llm_chains.usecase_config(use_case)["chain"],
                               "step": index, "provider": provider, "model": model}
        return data
    chain = llm_chains.usecase_config(use_case)["chain"]
    llm_chains.note_outcome(use_case, None)
    logger.error("event=llm_chain_exhausted use_case=%s chain=%s errors=%s", use_case, chain,
                 " | ".join(errors) or "no usable step")
    raise LLMGatewayError(f"chain '{chain}' ({use_case}): " + (" | ".join(errors) or "no usable step"), 502)


def _chat_openai(provider: str, model: str, body: dict[str, Any]) -> dict[str, Any]:
    payload = {k: body[k] for k in ("messages", "tools", "temperature", "max_tokens", "tool_choice") if k in body}
    payload["model"] = model
    headers = {"Content-Type": "application/json"}
    key = llm_providers.api_key(provider)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        resp = requests.post(f"{_openai_base(provider)}/chat/completions", headers=headers, json=payload,
                             timeout=_chat_timeout())
    except requests.RequestException as exc:
        raise _StepError(f"unreachable: {exc}")
    if resp.status_code >= 400:
        raise _StepError(f"error {resp.status_code}: {resp.text[:300]}", resp.status_code, resp)
    data = resp.json()
    if not isinstance(data, dict) or not data.get("choices"):
        raise _StepError(f"unreadable answer: {str(data)[:200]}")
    usage = data.get("usage") or {}
    logger.info("event=llm_gateway_chat provider=%s model=%s prompt_tokens=%s completion_tokens=%s",
                provider, model, usage.get("prompt_tokens"), usage.get("completion_tokens"))
    return data


def _chat_claude(provider: str, model: str, body: dict[str, Any]) -> dict[str, Any]:
    """A chat without tools on the Claude subscription: one CLI call, answered in the OpenAI shape."""
    from agents.providers import get_provider
    claude = get_provider(provider)
    claude.label = str(body.get("use_case") or DEFAULT_USECASE)
    text = claude.ask_messages(model, body["messages"], thinking=False)
    return {"object": "chat.completion", "model": model, "usage": {},
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}


# ── Ollama native ───────────────────────────────────────────────────────────
# Ollama's OpenAI endpoint (/v1) ignores num_ctx: the model is reloaded with Ollama's
# default window (a few k tokens), long agent prompts get cut silently and the answer
# stops mid-sentence. /api/chat takes the same num_ctx + keep_alive as every other
# Oracle call (no reload). Request and response are translated to the OpenAI shape.


def _ollama_content(content: Any) -> tuple[str, list[str]]:
    """OpenAI content (a text, or parts with pictures) → Ollama's: one text + the pictures in base64."""
    if not isinstance(content, list):
        return content or "", []
    texts, images = [], []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            texts.append(str(part.get("text") or ""))
        elif part.get("type") == "image_url":
            url = str((part.get("image_url") or {}).get("url") or "")
            if url.startswith("data:") and "," in url:
                images.append(url.split(",", 1)[1])
    return "\n".join(texts), images


def _ollama_messages(messages: list[dict]) -> list[dict]:
    out = []
    for msg in messages:
        text, images = _ollama_content(msg.get("content"))
        row = {"role": msg.get("role") or "user", "content": text, **({"images": images} if images else {})}
        calls = []
        for call in msg.get("tool_calls") or []:
            fn = dict(call.get("function") or {})
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except ValueError:
                    args = {"raw": args}
            calls.append({"function": {"name": fn.get("name", ""), "arguments": args or {}}})
        if calls:
            row["tool_calls"] = calls
        if msg.get("name"):
            row["tool_name"] = msg["name"]
        out.append(row)
    return out


def _openai_response(data: dict, model: str) -> dict[str, Any]:
    message = data.get("message") if isinstance(data.get("message"), dict) else {}
    calls = []
    for i, call in enumerate(message.get("tool_calls") or []):
        fn = call.get("function") or {}
        args = fn.get("arguments")
        calls.append({"id": f"call_{i}_{fn.get('name', '')}", "type": "function",
                      "function": {"name": fn.get("name", ""),
                                   "arguments": args if isinstance(args, str)
                                   else json.dumps(args or {}, ensure_ascii=False)}})
    out_msg: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
    if message.get("thinking"):
        out_msg["reasoning_content"] = message["thinking"]
    if calls:
        out_msg["tool_calls"] = calls
    finish = "tool_calls" if calls else ("length" if data.get("done_reason") == "length" else "stop")
    return {"object": "chat.completion", "model": data.get("model") or model,
            "choices": [{"index": 0, "message": out_msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": data.get("prompt_eval_count"),
                      "completion_tokens": data.get("eval_count")}}


def _chat_ollama(provider: str, model: str, body: dict[str, Any]) -> dict[str, Any]:
    from core.services import oracle_settings
    request = {"model": model, "messages": _ollama_messages(body["messages"]), "stream": False,
               **oracle_settings.ollama_request_options(model)}
    request["options"] = dict(request.get("options") or {})
    if body.get("tools"):
        request["tools"] = body["tools"]
    if body.get("temperature") is not None:
        request["options"]["temperature"] = body["temperature"]
    if body.get("max_tokens"):
        request["options"]["num_predict"] = body["max_tokens"]
    try:
        resp = requests.post(f"{llm_providers.url(provider)}/api/chat", json=request,
                             timeout=_chat_timeout())
    except requests.RequestException as exc:
        raise _StepError(f"unreachable: {exc}")
    if resp.status_code >= 400:
        raise _StepError(f"error {resp.status_code}: {resp.text[:300]}", resp.status_code, resp)
    data = resp.json() or {}
    from core.services import local_window
    local_window.note_call(model, int(request["options"].get("num_ctx") or 0), llm_providers.url(provider))
    num_ctx = request["options"].get("num_ctx") or local_window.ollama_window(model)
    prompt_tokens = int(data.get("prompt_eval_count") or 0)
    logger.info("event=llm_gateway_chat provider=%s model=%s backend=ollama_native num_ctx=%s "
                "prompt_tokens=%s completion_tokens=%s done_reason=%s",
                provider, model, num_ctx, prompt_tokens, data.get("eval_count"), data.get("done_reason"))
    if num_ctx and prompt_tokens >= int(num_ctx) * 0.95:
        logger.warning("[🔄] event=llm_gateway_context_full provider=%s num_ctx=%s prompt_tokens=%s "
                       "hint=raise the window in Ollama or send a shorter prompt", provider, num_ctx, prompt_tokens)
    return _openai_response(data, model)
