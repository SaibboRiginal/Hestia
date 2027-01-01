"""AgentLoop — ReAct-style multi-turn tool execution loop.

Implements the structured agentic loop with visible thinking emission.

Pattern:
  User message + tool manifest
    → LLM: reason + optionally emit tool_call JSON
    → [emit thinking: reasoning]
    → [emit thinking: tool_call]
    → Tool execution (via Hub/module-tools)
    → [emit thinking: tool_result]
    → LLM: continue reasoning with tool result
    → … (up to max_turns, with early exit)
    → LLM: final answer

Each iteration is a separate LLM call. Tool results are injected as ephemeral
scratchpad messages — they are NOT persisted to Archive chat history.

A compact tool-call log is returned so the caller can emit a post-answer
summary card for the user.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

import requests

from core.services import prompt_config
from core.services import stream_emitter as _stream_emitter
from core.services.model_names import tool_label
from core.services import llm_bus as _llm_bus
from core.services import llm_stats as _llm_stats
from core.services import prefix_watch as _prefix_watch
from core.services import steering as _steering
from hestia_common import failures
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.compact_output import Shaped, shape as shape_output

logger = logging.getLogger(f"hestia_oracle.{__name__}")

# Turn cap, token budget, tool-result size, early exit and parallelism are central settings
# (oracle.agent.*), read at every run (live): see _settings().

# ── Token counting ───────────────────────────────────────────────────────────────
# The window is read from the provider of the model that answers (local program or cloud service, never set in
# Hestia); the compaction threshold is a Themis setting (oracle.context.compact_threshold).


def _settings():
    from core.services import oracle_settings  # lazy: settings import the provider registry
    return oracle_settings



# Cached chars-per-token ratio per model name.  Populated lazily via
# Ollama /api/tokenize on first use; falls back to 3.0 if unreachable.
_token_ratio_cache: dict[str, float] = {}
_BENCHMARK_TEXT = (
    "The quick brown fox jumps over the lazy dog. "
    "Pack my box with five dozen liquor jugs. "
    "1234567890 " * 10
)


class TokenCounter:
    """Accurate token estimator backed by Ollama /api/tokenize with fallback."""

    def __init__(self, model: str = "", window: int = 0):
        self._model = model
        self._window = max(0, int(window or 0))
        self._ratio = self._resolve_ratio(model)

    @staticmethod
    def _resolve_ratio(model: str) -> float:
        if model in _token_ratio_cache:
            return _token_ratio_cache[model]
        ollama_url = (os.getenv("OLLAMA_API_URL") or os.getenv("OLLAMA_URL", "http://localhost:11434")
                      ).split("/api/")[0].rstrip("/")
        try:
            resp = requests.post(
                f"{ollama_url}/api/tokenize",
                json={"model": model, "prompt": _BENCHMARK_TEXT},
                timeout=5,
            )
            resp.raise_for_status()
            tokens = len((resp.json() or {}).get("tokens") or [])
            if tokens > 0:
                ratio = len(_BENCHMARK_TEXT) / tokens
                _token_ratio_cache[model] = ratio
                logger.debug(
                    "event=token_counter_calibrated model=%s chars=%d tokens=%d ratio=%.2f",
                    model, len(_BENCHMARK_TEXT), tokens, ratio,
                )
                return ratio
        except Exception as exc:
            logger.debug(
                "event=token_counter_calibration_failed model=%s error=%s — using heuristic",
                model, exc,
            )
        _token_ratio_cache[model] = 3.0
        return 3.0

    def estimate(self, text: str | None) -> int:
        if not text:
            return 0
        return max(1, int(len(text) / self._ratio))

    @property
    def chars_per_token(self) -> float:
        return self._ratio

    def from_chars(self, chars: int) -> int:
        """Tokens of *chars* characters (same ratio as ``estimate``, without building a string)."""
        return int(max(0, int(chars or 0)) / self._ratio)

    @property
    def context_window(self) -> int:
        """Window of the model that answers: the one given by the caller (a cloud model has its own), else the
        local model's (forced by the setting or read from its program)."""
        return self._window or _settings().context_window(self._model)

    @property
    def compact_threshold(self) -> float:
        return _settings().compact_threshold()

    def context_pct(self, token_count: int) -> float:
        window = self.context_window
        if window <= 0:
            return 0.0
        return (token_count / window) * 100

    @property
    def model(self) -> str:
        return self._model


# ── Tool definition ────────────────────────────────────────────────────────────


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict        # JSON Schema for LLM to fill
    # async-friendly: called with **params, returns (ok, result)
    handler: Callable
    # Mutating tool (POST/PUT/PATCH/DELETE, memory.save…): clients get an action notice.
    writes: bool = False
    title: str = ""         # human label for notices (e.g. "📅 Create event")
    method: str = ""        # HTTP method of a module tool (origin gate: DELETE is destructive)
    service: str = ""       # owner module of a module tool (operating mode «agents» groups tools by it)
    # The tool's dict result ``answer`` IS the reply when it is the only call of a step (a module agent that
    # answered in the assistant's voice): no extra model call to restate it.
    direct: bool = False
    asks_owner: bool = False  # the owner confirms it on a card before it happens (confirmations.gate, turn_guards)


# ── Scratchpad message ─────────────────────────────────────────────────────────

@dataclass
class ScratchMessage:
    role: str   # "assistant" | "tool"
    content: str
    turn: int = -1        # loop turn that produced it
    stubbed: bool = False
    ref: str = ""         # tool result kept whole for result_more ("r3"), "" = not kept


# Context editing (Anthropic-style): once the prompt fills this share of the window, tool results
# older than N turns (setting oracle.context.tool_result_stub_after_turns) become a one-line stub.
_STUB_PRESSURE = 0.5


def _stub_old_tool_results(scratchpad: list[ScratchMessage], turn: int, after_turns: int,
                           context_pct: float) -> int:
    """Shorten old tool results in place; returns how many were stubbed. No LLM call."""
    if after_turns <= 0 or context_pct < _STUB_PRESSURE * 100:
        return 0
    count = 0
    for i, msg in enumerate(scratchpad):
        if msg.role != "tool" or msg.stubbed or msg.turn < 0 or turn - msg.turn <= after_turns:
            continue
        head = msg.content.split("\n", 1)[0][:160]
        again = (f'the whole result: {RESULT_MORE_TOOL}(ref="{msg.ref}")' if msg.ref
                 else "call the tool again if you need it")
        scratchpad[i] = ScratchMessage("tool", f"{head} […older result shortened; {again}]", msg.turn, True, msg.ref)
        count += 1
    return count


# ── Agent loop ─────────────────────────────────────────────────────────────────

_TOOL_CALL_PATTERN = re.compile(
    r'<tool_call>\s*(\{.*?\})\s*</tool_call>', re.DOTALL
)
_JSON_BLOCK_PATTERN = re.compile(r'```(?:json)?\s*(\{.*?\})\s*```', re.DOTALL)


def _extract_tool_call(text: str) -> dict | None:
    """Parse the first <tool_call>...</tool_call> block from the LLM output.

    Returns a dict with 'name' and 'params', or None if no tool call found.
    """
    if not text:
        return None

    def _normalize_tool_call(candidate: dict) -> dict | None:
        if not isinstance(candidate, dict):
            return None

        # Native shape already normalized
        if isinstance(candidate.get("name"), str):
            return {
                "name": str(candidate.get("name") or "").strip(),
                "params": candidate.get("params") if isinstance(candidate.get("params"), dict) else {},
            }

        # OpenAI/Ollama-like function wrapper
        fn = candidate.get("function")
        if isinstance(fn, dict) and isinstance(fn.get("name"), str):
            raw_args = fn.get("arguments")
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            return {
                "name": str(fn["name"]).strip(),
                "params": raw_args if isinstance(raw_args, dict) else {},
            }

        return None

    # 1. Try XML wrapping
    for match in _TOOL_CALL_PATTERN.finditer(text):
        block = match.group(1).strip()
        try:
            candidate = json.loads(block)
            normalized = _normalize_tool_call(candidate)
            if normalized:
                logger.trace("event=agent_loop_parsed_tool_call format=xml tool=%s", normalized["name"])
                return normalized
        except Exception:
            continue

    # 2. Try fenced JSON block
    for match in _JSON_BLOCK_PATTERN.finditer(text):
        block = match.group(1).strip()
        try:
            candidate = json.loads(block)
            normalized = _normalize_tool_call(candidate)
            if normalized:
                logger.trace("event=agent_loop_parsed_tool_call format=fenced_json tool=%s", normalized["name"])
                return normalized
        except Exception:
            continue

    # 3. Try plain JSON (first JSON object in text)
    plain_pattern = re.compile(r'\{[^{}]*"name"\s*:\s*"[^"]+"[^{}]*\}', re.DOTALL)
    for match in plain_pattern.finditer(text):
        try:
            candidate = json.loads(match.group())
            normalized = _normalize_tool_call(candidate)
            if normalized:
                logger.trace("event=agent_loop_parsed_tool_call format=plain_json tool=%s", normalized["name"])
                return normalized
        except Exception:
            continue

    # 4. The whole answer is a Python-style call: memory.search(query="coffee") (Gemini Flash-Lite writes this as
    #    text instead of a native call; it reached the user as the answer, bench 2026-10-30).
    py_call = _python_style_call(text)
    if py_call:
        logger.trace("event=agent_loop_parsed_tool_call format=python_call tool=%s", py_call["name"])
        return py_call

    # 5. The whole answer is «<call:food_today>{…}</call:food_today>» (Gemini, bench 2026-10-30: it was the answer).
    tag = _CALL_TAG.fullmatch(text.strip())
    if tag:
        try:
            args = json.loads(tag.group(2)) if tag.group(2).strip() else {}
        except ValueError:
            args = None
        if isinstance(args, dict):
            logger.trace("event=agent_loop_parsed_tool_call format=call_tag tool=%s", tag.group(1))
            return {"name": tag.group(1), "params": args}

    return None


_CALL_TAG = re.compile(r"<call:([\w.\-]+)>(.*?)</call:\1>", re.DOTALL)


def _python_style_call(text: str) -> dict | None:
    import ast
    body = text.strip().strip("`").strip()
    if body.startswith(("python\n", "tool_code\n")):
        body = body.split("\n", 1)[1].strip()
    if "\n" in body or not body.endswith(")"):
        return None
    try:
        node = ast.parse(body, mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(node, ast.Call) or node.args:
        return None
    parts, func = [], node.func
    while isinstance(func, ast.Attribute):
        parts.insert(0, func.attr)
        func = func.value
    if not isinstance(func, ast.Name):
        return None
    params = {}
    for kw in node.keywords:
        if kw.arg is None:
            return None
        try:
            params[kw.arg] = ast.literal_eval(kw.value)
        except ValueError:
            return None
    return {"name": ".".join([func.id, *parts]), "params": params}


ALREADY_DONE = "ALREADY DONE this turn (same thing, same details): don't repeat it, answer the user."
_WRITE_KEY_PARAMS = ("title", "name", "text", "fact")
_PROSE_PARAMS = frozenset({"description", "notes", "note", "details", "reason", "comment", "summary", "why", "html",
                           "content"})


def _value_marks(value: Any) -> frozenset[str]:
    """A value whatever its wording: «mon 9» and «Monday 09:00» give the same marks, two dates or prices do not."""
    words = re.findall(r"[^\W\d_]+|\d+", str(value).lower())
    return frozenset(w[:3] if not w.isdigit() else w.lstrip("0") for w in words) - {""}


def _write_id(tool: "ToolDefinition | None", call: dict) -> tuple[str, str, dict] | None:
    """(tool, title, other params) of a write call that names what it creates; None = no dedup. Prose (notes,
    descriptions) is left out: a model words it differently each time."""
    params = call.get("params")
    if tool is None or not getattr(tool, "writes", False) or not isinstance(params, dict):
        return None
    for key in _WRITE_KEY_PARAMS:
        value = params.get(key)
        if isinstance(value, str) and value.strip():
            rest = {k: _value_marks(v) for k, v in params.items()
                    if k != key and k not in _PROSE_PARAMS and v not in (None, "", [], {})}
            return tool.name, " ".join(value.lower().split()), rest
    return None


def _same_write(a: tuple[str, str, dict] | None, b: tuple[str, str, dict] | None) -> bool:
    """The same thing written twice: same tool and title, and no value (date, amount, id…) that differs. «Gym» on
    Monday and «Gym» on Friday, or two coffees with two prices, are two things."""
    if a is None or b is None or a[:2] != b[:2]:
        return False
    return all(b[2][k] == v for k, v in a[2].items() if k in b[2])


def _tool_alias_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


def _resolve_tool_name(name: str, tool_map: dict) -> str:
    """The manifest's own name for a near miss (``memory:save`` / ``memory_save`` → ``memory.save``); bench
    with a real model, 2026-10-30: every first memory call was «Unknown tool»."""
    if not name or name in tool_map:
        return name
    key = _tool_alias_key(name)
    matches = [n for n in tool_map if _tool_alias_key(n) == key]
    return matches[0] if len(matches) == 1 else name


ALREADY_FAILED = "ALREADY FAILED with the same data: don't retry it unchanged, change the data or tell the user what is wrong."


def _call_key(call: dict) -> tuple[str, str]:
    return str(call.get("name") or ""), json.dumps(call.get("params") or {}, sort_keys=True, default=str)


# A write that failed and was never redone: the model must not tell the user it is done (bench with a real
# model, 2026-10-30: five failed create_event calls, answer «Dentist booked for Thursday»).
_FAILED_WRITES_NOTE = ("FAILED ACTIONS: {titles}. Don't say they are done: tell the user in one line that it "
                       "failed and why, and what they can do.")


def _failed_writes(tool_log: list[dict]) -> list[str]:
    """Titles of write tools whose every call in this loop failed."""
    ok = {e["tool"] for e in tool_log if e.get("writes") and e.get("ok")}
    out: list[str] = []
    for e in tool_log:
        title = str(e.get("title") or e.get("tool") or "")
        if (e.get("writes") and not e.get("ok") and not e.get("refused") and e["tool"] not in ok
                and title not in out):
            out.append(title)
    return out


# A tool result may take this share of the window of the model that answers (read from its provider, never set in
# Hestia): 16k → ~2,000 chars (five results in a step = a fifth of the window), 32k → ~3,900, 256k → the ceiling.
_RESULT_WINDOW_SHARE = 0.04
_RESULT_MIN_CHARS, _RESULT_CEILING_CHARS = 800, 24000
_FALLBACK_WINDOW = 8192
RESULT_MORE_TOOL = "result_more"
_STUB_KEEP_MIN_CHARS = 200   # shorter results are never stubbed to less, so they need no kept copy


def tool_result_budget(window_tokens: int, chars_per_token: float = 3.0) -> int:
    """Characters one tool result may take in the prompt: a share of the window (the same window that drives budget
    and compaction)."""
    window = window_tokens if window_tokens > 0 else _FALLBACK_WINDOW
    return max(_RESULT_MIN_CHARS, min(_RESULT_CEILING_CHARS, int(window * _RESULT_WINDOW_SHARE * chars_per_token)))


def _shape_tool_result(result: Any, max_chars: int, ref: str = "") -> tuple[str, Shaped]:
    """The tool result as the model reads it (``hestia_common.compact_output``: empty fields out, same-shaped
    lists as tables, compact JSON; over *max_chars* fewer items with «showing N of M», logs head+errors+tail).
    When something was left out, the note says how to get the rest (*ref*) and never to present it as complete."""
    shaped = shape_output(result if result is not None else "", max_chars)
    if not shaped.cut:
        return shaped.text, shaped
    rest = (f'The rest: {RESULT_MORE_TOOL}(ref="{ref}", part=2).' if ref else "The rest is missing.")
    return (shaped.text + f"\n[…shortened to fit, {len(shaped.text)} of {len(shaped.full)} chars: not the whole "
            f"result, never present it as complete. {rest}]"), shaped


# Tools whose arguments are not filters over the owner's things: no note about them.
_NO_FILTER_TOOLS = frozenset({RESULT_MORE_TOOL, "module_manual", "ask_user", "oracle.logs_query"})
_NOT_FILTERS = frozenset({"limit", "page", "offset", "sort_by", "sort_order", "part", "ref"})


def _rows_of(result: Any) -> list | None:
    """The list a reading tool answered with (the longest when there are more), None when it has none."""
    if isinstance(result, list):
        return result
    if not isinstance(result, dict):
        return None
    lists = [v for v in result.values() if isinstance(v, list)]
    return max(lists, key=len) if lists else None


def result_limits(name: str, writes: bool, params: dict | None, result: Any) -> str:
    """What a reading call left out, next to its result, for every tool of every module: the filters it was called
    with, and that finding nothing here proves nothing (real chats 2026-12-28 and 29: «the list» answered three times
    with the filter of the question before, six empty searches told as «no tunnel is configured»)."""
    if writes or name in _NO_FILTER_TOOLS:
        return ""
    rows = _rows_of(result)
    count = result.get("count") if isinstance(result, dict) else None
    count = count if isinstance(count, int) and not isinstance(count, bool) else None
    if rows is None and count is None:
        return ""
    used = {k: v for k, v in (params or {}).items() if k not in _NOT_FILTERS and v not in (None, "", [], {}, False)}
    shown = json.dumps(used, ensure_ascii=False, default=str)[:200] if used else ""
    if count == 0 or (count is None and not rows):
        return (f"\n[nothing matches{' ' + shown if shown else ''} in this tool only: it does not prove that the thing does "
                "not exist. Try without filters, other words or another module (module_manual) before you say so.]")
    return f"\n[only what matches {shown}, not everything: to see them all call it again without these.]" if shown else ""


def _result_more_tool(store: dict[str, str], part_chars: int) -> ToolDefinition:
    """Turn tool: a piece of a tool result that was shortened, from the copy kept for this turn (no new call to
    the module, no extra side effect)."""
    def _handler(ref: str = "", part: int = 1, **_ignored) -> tuple[bool, str]:
        full = store.get(str(ref or "").strip())
        if full is None:
            return False, f"unknown ref {ref!r}: known {', '.join(sorted(store)) or 'none'}"
        size = max(200, part_chars)
        parts = max(1, -(-len(full) // size))
        p = min(max(1, int(part or 1)), parts)
        tail = f"\n[part {p} of {parts}" + (f'; next: {RESULT_MORE_TOOL}(ref="{ref}", part={p + 1})]'
                                              if p < parts else "; last]")
        return True, full[(p - 1) * size:p * size] + tail

    return ToolDefinition(
        name=RESULT_MORE_TOOL,
        description="Read more of a tool result that was shortened in this turn. Use the ref and part the note gives.",
        parameters={"type": "object", "properties": {
            "ref": {"type": "string", "description": "ref of the shortened result, e.g. r2"},
            "part": {"type": "integer", "description": "part to read, from 1"}},
            "required": ["ref"]},
        handler=_handler,
        title="Read more of a result",
    )


def run_agent_loop(*args, **kwargs) -> tuple[str, list[str], list[dict]]:
    """The ReAct agent loop (``_run_agent_loop``); the chat loop also takes the user's «Add now» texts
    (``core.services.steering``) while it runs."""
    if kwargs.get("loop_label", "chat") != "chat":
        return _run_agent_loop(*args, **kwargs)
    session = _llm_stats.current_session()
    _steering.begin(session)
    try:
        return _run_agent_loop(*args, **kwargs)
    finally:
        _steering.end(session)


def _run_agent_loop(
    user_message: str,
    history_text: str,
    preference_facts: list[str],
    tools: list[ToolDefinition],
    ask_fn: Callable[[str], str],
    ask_tools_fn: Callable[[str, list[dict]], dict] | None = None,
    stream_fn: Callable[[str], Iterator[str]] | None = None,
    client_instructions: str | None = None,
    conversation_style: str = "",
    max_turns: int | None = None,
    on_thinking: Callable[[str], None] | None = None,
    action_intent: bool = False,
    compact_fn: Callable[[], str | None] | None = None,
    guard_checker: Callable[[list[str]], str] | None = None,
    prior_actions: list[dict] | None = None,
    trace_out: dict | None = None,
    context_window: int = 0,
    live_notes: Callable[[], str] | None = None,
    loop_label: str = "chat",
    turn_notes: str = "",
    tool_inbox: list[ToolDefinition] | None = None,
    open_tool: Callable[[str], None] | None = None,
) -> tuple[str, list[str], list[dict]]:
    """Run the ReAct agent loop.

    *tool_inbox*: tools that arrive while the loop runs (``module_manual`` opens a module: its tools join the turn);
    read after every step. *open_tool*: called with the name of a tool the turn does not have (the model remembers it from
    the conversation): it opens that tool's module, and the call goes on instead of failing.

    *turn_notes*: what changes at every message (time, hints, this message's intent): placed after the history, so
    the fixed part and the history stay byte-identical between messages and the model server reuses its cache.
    *loop_label*: which loop of the conversation this is (``chat``, ``agent.<module>``): the prefix watch
    (``core.services.prefix_watch``) compares each turn's fixed part with the previous turn of the same loop.
    *live_notes*: read again at every step and added after the scratchpad (module agents' turn board: what the
    other agents of this turn found meanwhile).

    *context_window*: window of the model that answers (0 = the local model's). Budget and compaction follow
    it: a cloud model with a million tokens must not be compacted at the size of the local one.

    OpenClaw pattern: *compact_fn* is called before each turn when the
    estimated token count exceeds the compaction threshold.  It should
    return the new compacted history text, or None if no change.

    *guard_checker*: light model check of the loop guard (``core.services.loop_guard``); None = a suspected loop
    stops at once. *prior_actions*: tool log entries already executed for this same user message by an earlier
    attempt (external agent that failed midway, Cindy 2): they go in the scratchpad as «already done» so the model
    continues from there instead of redoing them. *trace_out*: filled with the system prompt and the tool schemas
    of this loop (training dataset, ``core.services.turn_trace``).
    """
    _cfg = _settings()
    resolved_max_turns = max_turns if max_turns is not None else _cfg.get_int(_cfg.MAX_TURNS, 1)
    max_agent_tokens = _cfg.get_int(_cfg.MAX_TOKENS, 0)
    early_exit_no_tool_turns = _cfg.get_int(_cfg.EARLY_EXIT_NO_TOOL_TURNS, 1)
    max_parallel_tools = _cfg.get_int(_cfg.MAX_PARALLEL_TOOLS, 1)
    # ── Token counter (model-aware, Ollama-calibrated) ───────────────────────
    _counter = TokenCounter(window=context_window)
    # Whole tool results of this turn, for result_more (the prompt gets them shaped to the window).
    _full_results: dict[str, str] = {}
    _result_chars = tool_result_budget(_counter.context_window, _counter.chars_per_token)
    if tools and not any(t.name == RESULT_MORE_TOOL for t in tools):
        tools = [*tools, _result_more_tool(_full_results, _result_chars)]
    # When native tool calling is available, the full JSON schemas are sent via the `tools` parameter. Including them
    # again in the text prompt bloats it to 40KB+ and buries the user's message: a compact name-only list goes there.
    _has_native = ask_tools_fn is not None

    def _compile_tools(items: list[ToolDefinition]) -> tuple:
        """The tools as the model gets them: list, map, names, manifest, its JSON and the prompt's part about them."""
        # Deterministic order: the tool list is part of the cached prompt prefix.
        items = sorted(items, key=lambda t: t.name)
        by_name = {t.name: t for t in items}
        manifest = [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in items]
        as_json = json.dumps(manifest, ensure_ascii=False, indent=2)
        if _has_native:
            preamble = prompt_config.prompt("agent_loop_system_preamble_compact",
                                            tools_list="\n".join(f"- {t.name}: {t.description[:120]}" for t in items))
        else:
            preamble = prompt_config.prompt("agent_loop_system_preamble", tools_json=as_json)
        return (items, by_name, sorted(by_name), manifest, as_json,
                len(json.dumps(manifest, ensure_ascii=False)), preamble)

    tools, tool_map, tool_names, tools_manifest, tools_json, _tools_native_chars, _preamble = _compile_tools(tools)

    # ── TRACE: entry ──────────────────────────────────────────────────────────
    _est_tokens = _counter.estimate
    logger.trace("event=agent_loop_entry user_msg_len=%d history_len=%d pref_count=%d "
                 "tool_count=%d tools=%s action_intent=%s max_turns=%d has_stream=%s "
                 "has_native_tools=%s context_window=%d",
                 len(user_message or ""), len(history_text or ""), len(preference_facts),
                 len(tools), tool_names, action_intent, resolved_max_turns,
                 stream_fn is not None, ask_tools_fn is not None,
                 _counter.context_window)

    logger.trace("event=agent_loop_system_preamble_len=%d native_tools=%s tools_json=%d",
                 len(_preamble), _has_native, len(tools_json))
    # The rest of the fixed part: the same whatever tools join later.
    _fixed = ""

    if preference_facts:
        # Only the ones that count in every answer; those about this message come with it (memory_relevance).
        pref_block = "\n".join(f"- {fact}" for fact in preference_facts)
        _fixed += prompt_config.optional_section(
            "OWNER PREFERENCES", pref_block)
        logger.trace("event=agent_loop_preferences_injected count=%d", len(preference_facts))

    # *conversation_style* is no longer added here: persona, style and language are the model's system prompt on
    # every path (``prompt_config.system_identity``); adding the style again paid it twice per turn.

    # Per-request hint: kept out of the static prefix so the cached part does not change with it.
    action_hint = ""
    if action_intent:
        action_hint = prompt_config.optional_section(
            "ACTION INTENT",
            "The owner appears to want a state-changing action. Prioritise calling the "
            "appropriate tool over giving a text-only answer. If no tool does it, follow TOOL RULES 3 "
            "(propose developing it), never claim it was done.",
        )
        logger.trace("event=agent_loop_action_intent_injected")

    if client_instructions:
        _fixed += prompt_config.optional_section(
            "CLIENT INSTRUCTIONS", client_instructions)
        logger.trace("event=agent_loop_client_instructions_injected len=%d", len(client_instructions or ""))

    system_prompt = _preamble + _fixed
    if trace_out is not None:
        trace_out.update(system=system_prompt, tools=tools_manifest)

    def _join_new_tools(turn: int) -> None:
        nonlocal tools, tool_map, tool_names, tools_manifest, tools_json, _tools_native_chars, _preamble, system_prompt
        joined = [t for t in tool_inbox or [] if t.name not in tool_map]
        if not joined:
            return
        (tools, tool_map, tool_names, tools_manifest, tools_json, _tools_native_chars,
         _preamble) = _compile_tools([*tools, *joined])
        system_prompt = _preamble + _fixed
        if trace_out is not None:
            trace_out.update(system=system_prompt, tools=tools_manifest)
        logger.info("event=agent_loop_tools_joined turn=%d count=%d total=%d", turn, len(joined), len(tools))

    # Scratchpad: ephemeral tool-call/result messages for this session turn only
    scratchpad: list[ScratchMessage] = []
    for _done in prior_actions or []:
        scratchpad.append(ScratchMessage(
            "tool", f"[{_done.get('tool')}] → {'✅' if _done.get('ok') else '❌'} ALREADY DONE this turn by an "
                    f"earlier attempt, don't repeat it: {str(_done.get('result_preview') or '')[:300]}", -1))
    if prior_actions:
        logger.info("[🔄] event=agent_loop_resumed_after_fallback done=%d", len(prior_actions))
    from core.services.loop_guard import STOP_MESSAGE, LoopGuard
    _guard = LoopGuard.from_settings(guard_checker)
    _force_final = False
    _failed_calls: set[tuple[str, str]] = set()   # (tool, params) of calls that failed in this loop
    _done_writes: list[tuple[str, str, dict]] = []   # writes that succeeded in this loop
    # Tool-call log for post-answer summary
    tool_log: list[dict] = []
    # Track consecutive turns without tool calls for early exit
    _consecutive_no_tool: int = 0

    def _build_prompt(is_final: bool = False) -> str:
        dynamic_parts: list[str] = []
        if history_text:
            dynamic_parts.append(f"CONVERSATION HISTORY:\n{history_text}")
        if turn_notes:
            dynamic_parts.append(turn_notes.strip())
        dynamic_parts.append(f"USER: {user_message}")
        if action_hint:
            dynamic_parts.append(action_hint.strip())
        for msg in scratchpad:
            dynamic_parts.append(f"[{msg.role.upper()}]: {msg.content}")
        if live_notes is not None:
            try:
                _notes = str(live_notes() or "").strip()
            except Exception:
                _notes = ""
            if _notes:
                dynamic_parts.append(_notes)
        _failed = _failed_writes(tool_log)
        if _failed:
            dynamic_parts.append(_FAILED_WRITES_NOTE.format(titles=", ".join(_failed)))
        if is_final:
            dynamic_parts.append(prompt_config.prompt("final_answer_instruction"))
        result = prompt_config.compose_with_dynamic_boundary(
            static_sections=[system_prompt],
            dynamic_sections=dynamic_parts,
        )
        return result

    def _title_of(name: str) -> str:
        """The tool as people call it, for the trace the clients draw."""
        title = str(getattr(tool_map.get(name), "title", "") or "")
        return tr(title) if title and title != name else tool_label(name)

    final_answer = ""
    final_tokens: list[str] = []
    _cumulative_tokens: int = 0  # Claude Agent SDK pattern: budget tracking

    for turn in range(resolved_max_turns):
        is_last_turn = (turn == resolved_max_turns - 1) or _force_final

        # ── OpenClaw pattern: auto-trigger compaction when threshold exceeded
        if compact_fn is not None and turn > 0:
            _est_prompt = _counter.estimate(
                system_prompt + (history_text or "") + (user_message or ""))
            if _counter.context_pct(_est_prompt) >= (_counter.compact_threshold * 100):
                logger.debug(
                    "event=compaction_auto_trigger turn=%d est_tokens=%d threshold_pct=%.0f",
                    turn, _est_prompt, _counter.compact_threshold * 100,
                )
                _compacted = compact_fn()
                if _compacted is not None:
                    history_text = _compacted

        if loop_label == "chat":   # «Add now»: what the user wrote meanwhile goes in before this step
            _steers = _steering.take(_llm_stats.current_session())
            if _steers:
                scratchpad.append(ScratchMessage("user", _steering.note(_steers), turn))
                logger.info("event=chat_steer_taken turn=%d count=%d", turn, len(_steers))
                if on_thinking:
                    on_thinking(_stream_emitter.emit_signal(
                        "chat.steer_taken", "", {"ids": [s["id"] for s in _steers if s["id"]]}))
        prompt = _build_prompt(is_final=is_last_turn)
        if turn == 0:   # prefix watch: did the fixed part change since this conversation's previous turn?
            _sid = _llm_stats.current_session()
            if _sid:
                _prefix_watch.check(f"{_sid}|{loop_label}", system_prompt, tuple(tool_names))
        _stubbed = _stub_old_tool_results(scratchpad, turn, _settings().stub_after_turns(),
                                          _counter.context_pct(_est_tokens(prompt)))
        if _stubbed:
            logger.info("event=agent_loop_tool_results_stubbed turn=%d count=%d", turn, _stubbed)
            prompt = _build_prompt(is_final=is_last_turn)

        _prompt_chars = len(prompt)
        _prompt_tokens_est = _est_tokens(prompt)
        _cumulative_tokens += _prompt_tokens_est

        # ── Claude Agent SDK pattern: budget check ─────────────────────────
        if max_agent_tokens > 0 and _cumulative_tokens > max_agent_tokens:
            logger.warning(
                "event=agent_loop_budget_exceeded turn=%d cumulative_tokens=%d "
                "budget=%d — exiting loop",
                turn, _cumulative_tokens, max_agent_tokens,
            )
            final_answer = (
                tr("⚠️ I reached the context limit for this request. Try rephrasing the question more specifically.")
            )
            break
        _ctx_pct = _counter.context_pct(_prompt_tokens_est)
        _ctx_window = _counter.context_window

        # ── TRACE: prompt breakdown (Plan 4d) ──────────────────────────────
        _sys_chars = len(system_prompt)
        _hist_chars = len(history_text or "")
        _user_chars = len(user_message or "")
        _scratch_chars = sum(len(msg.content) for msg in scratchpad)
        _tools_chars = len(tools_json)
        logger.trace(
            "event=prompt_breakdown turn=%d "
            "system_preamble=%d history_chars=%d user_chars=%d "
            "scratchpad_chars=%d tools_chars=%d "
            "total_chars=%d total_tokens=%d context_pct=%.1f%%",
            turn,
            _sys_chars, _hist_chars, _user_chars,
            _scratch_chars, _tools_chars,
            _prompt_chars, _prompt_tokens_est, _ctx_pct,
        )
        # What this prompt is made of, for the context gauge (the schemas of native tools travel beside the
        # text; without native tools they are inside the system part, so they are taken out of it).
        try:
            from core.services import llm_stats
            _native_now = _has_native and not is_last_turn
            _tool_part = _tools_native_chars if _native_now else (0 if _has_native else _tools_chars)
            _sys_part = max(0, _sys_chars - (0 if _has_native else _tools_chars))
            _known = _sys_chars + _hist_chars + _user_chars + _scratch_chars
            llm_stats.note_breakdown({
                "system": _counter.from_chars(_sys_part), "tools": _counter.from_chars(_tool_part),
                "history": _counter.from_chars(_hist_chars), "message": _counter.from_chars(_user_chars),
                "results": _counter.from_chars(_scratch_chars),
                "other": _counter.from_chars(max(0, _prompt_chars - _known)),
            })
        except Exception as exc:  # the gauge is never worth failing a turn
            logger.debug("event=agent_loop_breakdown_failed error=%s", exc)
        logger.trace("event=agent_loop_turn_start turn=%d is_last=%s prompt_chars=%d "
                     "prompt_tokens_est=%d context_pct=%.1f%% ctx_remaining_est=%d "
                     "scratchpad_msgs=%d tools_avail=%d",
                     turn, is_last_turn, _prompt_chars, _prompt_tokens_est, _ctx_pct,
                     _ctx_window - _prompt_tokens_est, len(scratchpad), len(tools_manifest))

        t_turn_start = time.perf_counter()

        raw_response = ""
        tool_call = None
        tool_calls_list: list[dict] = []
        try:
            if ask_tools_fn is not None and not is_last_turn:
                logger.trace("event=agent_loop_calling_native_tools turn=%d tools_count=%d",
                            turn, len(tools_manifest))
                decision = ask_tools_fn(prompt, tools_manifest) or {}
                logger.trace("event=agent_loop_native_tools_response turn=%d "
                            "has_tool_call=%s text_len=%d reasoning_len=%d",
                            turn,
                            bool((decision or {}).get("tool_call")),
                            len(str((decision or {}).get("text") or "")),
                            len(str((decision or {}).get("reasoning_content") or "")))

                # ── Emit reasoning_content as thinking event ───────────────
                _reasoning = _stream_emitter.clean_reasoning(
                    (decision or {}).get("reasoning_content"))
                if _reasoning and on_thinking:
                    on_thinking(_stream_emitter.emit_thinking(
                        action="reasoning",
                        content=_reasoning,
                        turn=turn,
                    ))

                # ── Multi-tool support: check tool_calls list first ──────────
                tool_calls_list: list[dict] = []
                if isinstance(decision, dict):
                    _tcl = decision.get("tool_calls")
                    if isinstance(_tcl, list) and _tcl:
                        tool_calls_list = [
                            {"name": str(t.get("name", "")).strip(),
                             "params": t.get("params") or {}}
                            for t in _tcl
                            if isinstance(t, dict) and t.get("name")
                        ]
                        if tool_calls_list:
                            logger.trace(
                                "event=agent_loop_multi_tool_calls turn=%d count=%d tools=%s",
                                turn, len(tool_calls_list),
                                [t["name"] for t in tool_calls_list])

                # Single-tool fallback (backward compat)
                if not tool_calls_list:
                    maybe_tool = decision.get("tool_call") if isinstance(
                        decision, dict) else None
                    if isinstance(maybe_tool, dict) and maybe_tool.get("name"):
                        tool_calls_list = [{
                            "name": str(maybe_tool.get("name") or "").strip(),
                            "params": maybe_tool.get("params") or {},
                        }]

                if tool_calls_list:
                    tool_call = tool_calls_list[0]  # for logging compat
                    raw_response = ""
                    logger.trace("event=agent_loop_native_tool_call turn=%d tool=%s params=%s",
                                turn, tool_call["name"],
                                json.dumps(tool_call["params"], ensure_ascii=False)[:200])
                else:
                    raw_response = str(
                        (decision or {}).get("text") or "").strip()
                    logger.trace("event=agent_loop_native_text_response turn=%d text=%s",
                                turn, json.dumps(raw_response[:200], ensure_ascii=False))
                    # Some providers return tool intents as plain text blocks.
                    # Parse XML fallback here before falling through to final answer.
                    if raw_response:
                        _fallback_tc = _extract_tool_call(raw_response)
                        if _fallback_tc:
                            tool_calls_list = [_fallback_tc]
                            tool_call = _fallback_tc
                            logger.trace("event=agent_loop_fallback_parse_tool turn=%d tool=%s",
                                        turn, _fallback_tc["name"])

                if tool_call is None:
                    logger.info(
                        "event=agent_loop_tool_decision_none turn=%s tools=%s response_len=%s",
                        turn, len(tools_manifest), len(raw_response or ""),
                    )
                    logger.trace(
                        "event=agent_loop_raw_response turn=%s response=%s",
                        turn,
                        (raw_response if len(raw_response or "") <= 2000
                         else (raw_response or "")[:2000] + "..."),
                    )

            if not raw_response and tool_call is None:
                logger.trace("event=agent_loop_fallback_ask turn=%d (no native tool call, using plain ask)",
                            turn)
                raw_response = ask_fn(prompt)
                logger.trace("event=agent_loop_fallback_ask_response turn=%d len=%d",
                            turn, len(raw_response or ""))
                _fallback_tc = _extract_tool_call(
                    raw_response) if not is_last_turn else None
                if _fallback_tc:
                    tool_call = _fallback_tc
                    tool_calls_list = [_fallback_tc]
                    logger.trace("event=agent_loop_fallback_parse_tool turn=%d tool=%s",
                                turn, tool_call["name"])
                else:
                    logger.trace("event=agent_loop_fallback_no_tool turn=%d text_preview=%s",
                                turn, (raw_response or "")[:200])
        except Exception as exc:
            logger.error(
                "event=agent_loop_llm_call_failed Agent loop LLM call failed at turn %d: %s",
                turn, exc, exc_info=True)
            final_answer = f"⚠️ {failures.why(exc).text}"
            break

        _all_repeated = False
        for tc in tool_calls_list or []:
            tc["name"] = _resolve_tool_name(tc.get("name", ""), tool_map)
            if open_tool is not None and tc["name"] and tc["name"] not in tool_map:
                open_tool(tc["name"])
                _join_new_tools(turn)
                tc["name"] = _resolve_tool_name(tc["name"], tool_map)
        if tool_calls_list:
            # The very same call that already failed: not run again (bench 2026-10-30: four identical
            # weather_forecast calls on a dead geocoder).
            _failed_again = [tc for tc in tool_calls_list if _call_key(tc) in _failed_calls]
            if _failed_again:
                for tc in _failed_again:
                    scratchpad.append(ScratchMessage("tool", f"[{tc.get('name')}] → ❌ {ALREADY_FAILED}", turn))
                logger.info("[🔄] event=agent_loop_failed_call_not_repeated turn=%d tools=%s",
                            turn, [tc.get("name") for tc in _failed_again])
                tool_calls_list = [tc for tc in tool_calls_list if tc not in _failed_again]
                if not tool_calls_list:
                    _force_final = _all_repeated = True
            # The same write again (same tool, same title): already done, not run twice (bench with a real model,
            # 2026-10-30: «remind me every Monday to weigh myself» created three identical routines).
            _again = [tc for tc in tool_calls_list
                      if any(_same_write(_write_id(tool_map.get(tc.get("name", "")), tc), d) for d in _done_writes)]
            if _again:
                for tc in _again:
                    scratchpad.append(ScratchMessage("tool", f"[{tc.get('name')}] → ✅ {ALREADY_DONE}", turn))
                logger.info("[🔄] event=agent_loop_duplicate_write_skipped turn=%d tools=%s",
                            turn, [tc.get("name") for tc in _again])
                tool_calls_list = [tc for tc in tool_calls_list if tc not in _again]
                _force_final = True
            _seen: list[tuple[str, str, dict]] = []
            _unique: list[dict] = []
            for tc in tool_calls_list:
                _k = _write_id(tool_map.get(tc.get("name", "")), tc)
                if any(_same_write(_k, d) for d in _seen):
                    logger.info("[🔄] event=agent_loop_twin_write_dropped turn=%d tool=%s", turn, tc.get("name"))
                    continue
                _unique.append(tc)
                if _k is not None:
                    _seen.append(_k)
            tool_calls_list = _unique
            _all_repeated = _all_repeated or not tool_calls_list
        if _all_repeated:
            continue   # next turn is the final answer (_force_final)
        if tool_calls_list:
            # ── Parallel tool execution ─────────────────────────────────────
            # LangChain RunnableParallel pattern: each branch receives the same
            # input, errors are isolated per-branch, results collected in a
            # dict keyed by tool name for clear LLM association.
            import concurrent.futures

            def _exec_one(tc: dict) -> dict:
                _tn = tc.get("name", "")
                _tp = tc.get("params") or {}
                _td = tool_map.get(_tn)
                if _td is None:
                    return {"name": _tn, "ok": False,
                            "result": f"Unknown tool: {_tn}",
                            "duration_ms": 0, "error": True}
                _t0 = time.perf_counter()
                try:
                    _ok, _result = _td.handler(**_tp)
                except Exception as _exc:
                    _ok, _result = False, str(_exc)
                _dur = int((time.perf_counter() - _t0) * 1000)
                return {"name": _tn, "ok": _ok, "result": _result,
                        "duration_ms": _dur, "params": _tp}

            # Emit thinking: tool_call for each tool about to execute
            if on_thinking:
                for tc in tool_calls_list:
                    on_thinking(_stream_emitter.emit_thinking(
                        action="tool_call",
                        content=f"Calling {tc.get('name', '?')}...",
                        turn=turn,
                        tool_name=tc.get("name", ""),
                        title=_title_of(tc.get("name", "")),
                    ))

            # While the owner's turn waits for its tools, the model calls those modules make go ahead of
            # background work in the local-model queue (llm_bus.owner_waiting).
            with _llm_bus.owner_waiting():
                if len(tool_calls_list) == 1:
                    _results_list = [_exec_one(tool_calls_list[0])]
                else:
                    import contextvars
                    _ctx = contextvars.copy_context()   # tools in threads keep this turn's priority
                    with concurrent.futures.ThreadPoolExecutor(
                        max_workers=min(len(tool_calls_list), max_parallel_tools)
                    ) as executor:
                        # Results in the order the model asked for. Reads run together; writes one after the
                        # other, in that order: two likes of one person read the same card and the second
                        # wiped the first, both told as saved (real run, 2027-01-01).
                        _writes = [i for i, tc in enumerate(tool_calls_list)
                                   if getattr(tool_map.get(tc.get("name", "")), "writes", False)]
                        _queues = [[i] for i in range(len(tool_calls_list)) if i not in _writes]
                        _queues += [_writes] if _writes else []
                        _done = [r for rows in executor.map(
                            lambda q: _ctx.copy().run(lambda: [(i, _exec_one(tool_calls_list[i])) for i in q]), _queues)
                            for r in rows]
                        _results_list = [r for _, r in sorted(_done, key=lambda x: x[0])]

            # Emit thinking + scratchpad for each result
            for r in _results_list:
                tn = r["name"]
                ok = r["ok"]
                result_raw = r["result"]
                dur = r.get("duration_ms", 0)
                # Shaped for the scratchpad; the whole result stays for result_more when something was left out
                # (never for result_more itself: its pieces are already the kept copy, cut to the budget; with the
                # line that says which part it is they are a little longer, and shaping them again threw them away).
                _ref = "" if tn == RESULT_MORE_TOOL else f"r{len(_full_results) + 1}"
                result_trunc, _shaped = _shape_tool_result(result_raw, _result_chars if _ref else 0, _ref)
                _tdef = tool_map.get(tn)
                if ok:
                    result_trunc += result_limits(tn, bool(getattr(_tdef, "writes", False)), r.get("params"), result_raw)
                chars = len(_shaped.full)
                if _ref and (_shaped.cut or len(_shaped.full) > _STUB_KEEP_MIN_CHARS):
                    _full_results[_ref] = _shaped.full   # also uncut ones: a later stub points here
                else:
                    _ref = ""
                result_count = 1
                if isinstance(result_raw, list):
                    result_count = len(result_raw)

                logger.info(
                    "event=agent_loop_turn_tool_ok turn=%d tool=%s ok=%s "
                    "duration_ms=%d result_chars=%d result_count=%d",
                    turn, tn, ok, dur, chars, result_count,
                )

                # ── Emit thinking: tool result ────────────────────────────
                if on_thinking:
                    result_preview = result_trunc if len(
                        result_trunc) <= 300 else result_trunc[:300] + "..."
                    on_thinking(_stream_emitter.emit_thinking(
                        action="tool_result",
                        content=result_preview,
                        turn=turn,
                        tool_name=tn,
                        title=_title_of(tn),
                        metadata={
                            "ok": ok,
                            "duration_ms": dur,
                            "result_count": result_count,
                        },
                    ))

                if not ok:
                    _failed_calls.add(_call_key({"name": tn, "params": r.get("params") or {}}))
                if ok:
                    _k = _write_id(tool_map.get(tn), {"name": tn, "params": r.get("params") or {}})
                    if _k is not None:
                        _done_writes.append(_k)

                # Format scratchpad entry
                _tool_scratch = f"[{tn}] → {'✅' if ok else '❌'} {result_trunc}"
                scratchpad.append(ScratchMessage("tool", _tool_scratch, turn, ref=_ref))

                # Log for post-answer summary
                tool_log.append({
                    "tool": tn,
                    "ok": ok,
                    "result_preview": result_trunc[:300],
                    "result_text": result_trunc,      # what the model read (training dataset; not sent to clients)
                    "turn": turn,
                    "writes": bool(getattr(_tdef, "writes", False)),
                    "title": getattr(_tdef, "title", "") or tn,
                    # A module asking the user to confirm in this chat (Themis proposal): Oracle emits it
                    # as a question card after the answer.
                    "confirm": result_raw.get("confirm") if ok and isinstance(result_raw, dict)
                    and isinstance(result_raw.get("confirm"), dict) else None,
                    # The assistant asking the user (tool ask_user): the turn stops here, the answer starts
                    # the next turn (docs/work/2026-10-19-oracle-offline v3 A).
                    "ask": result_raw.get("ask") if ok and isinstance(result_raw, dict)
                    and isinstance(result_raw.get("ask"), dict) else None,
                    # «What I changed» with Undo (Cindy 13): the module says how to undo its own write.
                    "undo": result_raw.get("undo") if ok and isinstance(result_raw, dict)
                    and result_raw.get("undo") else None,
                    "params": r.get("params") or {},
                    # A write tool that changed nothing (a read call, a fact already known): no «Done».
                    "unchanged": bool(ok and isinstance(result_raw, dict)
                                      and (result_raw.get("unchanged") or result_raw.get("already_known"))),
                    "asked": bool(ok and isinstance(result_raw, dict) and result_raw.get("asked")),
                    # Refused by the turn guards (turn_guards.py): the model was told why; not a failure
                    # to show the user, nothing was tried.
                    "refused": bool(not ok and str(result_raw or "").startswith("BLOCKED")),
                })

            # (A RESULTS_DICT block used to repeat every result already in the
            # scratchpad — pure context waste, and same-name calls overwrote
            # each other. Removed.)

            # Tools that joined the turn (a module opened with module_manual): the next step has them.
            _join_new_tools(turn)

            # Loop guard (Cindy 1): same calls again and again → next turn is the final answer.
            for _tc in tool_calls_list:
                if _guard.add(str(_tc.get("name") or ""), _tc.get("params") or {}):
                    _force_final = True
            if _force_final:
                scratchpad.append(ScratchMessage("tool", STOP_MESSAGE, turn))

            # Direct answer (module agents): the turn's only call answered the owner itself.
            if len(_results_list) == 1 and len(tool_log) == 1 and _results_list[0]["ok"]:
                _only = _results_list[0]
                _odef = tool_map.get(_only["name"])
                _ores = _only["result"]
                if getattr(_odef, "direct", False) and isinstance(_ores, dict) \
                        and str(_ores.get("answer") or "").strip() and not _ores.get("ask"):
                    final_answer = str(_ores["answer"]).strip()
                    final_tokens = [final_answer]
                    logger.info("event=agent_loop_direct_answer turn=%d tool=%s", turn, _only["name"])
                    break

            _ask = next((e["ask"] for e in tool_log if e.get("turn") == turn and e.get("ask")), None)
            if _ask:
                final_answer = str(_ask.get("prompt") or "")
                final_tokens = [final_answer]
                logger.info("event=agent_loop_paused_for_question turn=%d kind=%s", turn, _ask.get("kind"))
                break

            _consecutive_no_tool = 0
            logger.trace("event=agent_loop_tool_done_continuing turn=%d "
                         "parallel_count=%d scratchpad_size=%d",
                         turn, len(_results_list), len(scratchpad))
            continue

        else:
            # ── Text response (no tool call) ─────────────────────────────
            _consecutive_no_tool += 1
            clean = _TOOL_CALL_PATTERN.sub("", raw_response).strip()

            logger.trace("event=agent_loop_text_response turn=%d consecutive_no_tool=%d "
                        "has_tool_log=%s raw_len=%d clean_len=%d content=%s",
                        turn, _consecutive_no_tool, bool(tool_log),
                        len(raw_response or ""), len(clean or ""),
                        json.dumps(clean[:120], ensure_ascii=False))

            # After tools have been called, the next text is the answer: it was written with the results, the persona and
            # the rules in front. Asked a second time it cost one more request at every turn and could say something
            # else (real chat 2026-12-29: «it has the balcony» became «it does not say»). Empty = the final prompt below.
            if tool_log:
                if clean:
                    final_answer, final_tokens = clean, [clean]
                logger.info(
                    "event=agent_loop_final_answer_after_tools turn=%s tool_calls=%s "
                    "text_preview=%s",
                    turn, len(tool_log), clean[:100],
                )
                if clean:
                    break

            # Early exit when NO tools called yet: require consecutive
            # no-tool turns before giving up.
            elif _consecutive_no_tool >= early_exit_no_tool_turns and turn > 0:
                logger.info(
                    "event=agent_loop_early_exit_no_tools turn=%s consecutive_no_tool=%s",
                    turn, _consecutive_no_tool,
                )
                final_answer = clean
                logger.trace("event=agent_loop_final_answer early_exit_no_tools=%s",
                            json.dumps(final_answer[:120], ensure_ascii=False))
                break

            if turn == 0 and tools_manifest:
                logger.info(
                    "event=agent_loop_no_tool_call_first_turn tools=%s response_preview=%s",
                    len(tools_manifest), clean[:200],
                )

            # ── Streaming final answer ────────────────────────────────────
            # Only regenerate via streaming when tools were called (the LLM
            # needs to format tool results) or when multiple turns happened.
            # On turn 0 with no tools, the text response IS the final answer.
            if stream_fn is not None and turn < resolved_max_turns - 1:
                if tool_log:
                    final_prompt = _build_prompt(is_final=True)
                    logger.trace("event=agent_loop_streaming_final turn=%d final_prompt_len=%d "
                                "scratchpad_msgs=%d tool_log_count=%d",
                                turn, len(final_prompt), len(scratchpad), len(tool_log))
                    try:
                        for token in stream_fn(final_prompt):
                            final_tokens.append(token)
                        final_answer = "".join(final_tokens)
                        if not final_answer.strip():
                            # A small model sometimes streams nothing after a refused call (bench 2026-10-30):
                            # one plain ask, then the turn's own text, never an empty reply.
                            logger.warning("[🔄] event=agent_loop_empty_final turn=%d retry=plain", turn)
                            try:
                                final_answer = _TOOL_CALL_PATTERN.sub("", str(ask_fn(final_prompt) or "")).strip()
                            except Exception as exc:
                                logger.warning("[🔄] event=agent_loop_empty_final_retry_failed error=%s", exc)
                                final_answer = ""
                            final_answer = final_answer or clean
                            final_tokens = [final_answer] if final_answer else []
                        logger.trace("event=agent_loop_streaming_done turn=%d token_count=%d "
                                    "final_len=%d answer_preview=%s",
                                    turn, len(final_tokens), len(final_answer),
                                    json.dumps(final_answer[:120], ensure_ascii=False))
                    except Exception as exc:
                        logger.error("event=agent_loop_streaming_failed turn=%d error=%s",
                                    turn, exc, exc_info=True)
                        # Broken half way: the text of this step, else one plain ask, else what was written so far.
                        final_answer = clean
                        if not final_answer:
                            try:
                                final_answer = _TOOL_CALL_PATTERN.sub("", str(ask_fn(final_prompt) or "")).strip()
                            except Exception as again:
                                logger.warning("[🔄] event=agent_loop_final_retry_failed error=%s", again)
                        final_answer = final_answer or "".join(final_tokens).strip() \
                            or f"⚠️ {failures.why(exc).text}"
                        final_tokens = [final_answer]
                else:
                    final_answer = clean
                    logger.trace("event=agent_loop_final_answer_no_stream turn=%d len=%d",
                                turn, len(final_answer or ""))
                break

            final_answer = clean
            logger.trace("event=agent_loop_final_answer no_stream=%s",
                        json.dumps(final_answer[:120], ensure_ascii=False))
            break

    # ── Per-tool call count summary ─────────────────────────────────────────
    _tool_counts = Counter(t["tool"] for t in tool_log)
    _tool_breakdown = ", ".join(
        f"{name}={count}" for name, count in _tool_counts.items()
    ) if _tool_counts else "(none)"

    logger.info(
        "event=agent_loop_completed_turns_final_len Agent loop completed | "
        "turns=%s final_len=%s tools_called=%s tool_breakdown=[%s]",
        len(tool_log) + (1 if final_answer else 0),
        len(final_answer),
        len(tool_log),
        _tool_breakdown,
    )
    logger.trace("event=agent_loop_exit final_answer=%s tool_log_count=%d token_count=%d",
                json.dumps(final_answer[:300], ensure_ascii=False),
                len(tool_log), len(final_tokens))
    return final_answer, final_tokens, tool_log
