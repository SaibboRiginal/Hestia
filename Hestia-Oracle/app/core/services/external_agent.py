"""External brain mode (dossier ``docs/work/2026-10-19-oracle-blocks`` §D): an agent CLI runs the loop.

Internal = Oracle's own machine (classifier, modes, agent loop, chains). External = an agent (Claude Code through the
subscription, Codex through `codex login`) runs the tool loop; Oracle keeps the door work: context, the domain-filtered
tools, saving messages to Archive, memory, usage rows.

- Tools: the agent gets Hestia's tools through ``core.services.mcp_bridge``, a stdio MCP server the CLI starts. The
  bridge only forwards ``tools/list`` / ``tools/call`` back to this Oracle (loopback, one random token per turn) where
  the same tool handlers run: same domain filter, same approval gate, same logs and Hub routing. The agent's own
  file/shell tools stay off.
- Sessions: Archive is the source of truth. The agent's session id is only a cache keyed by (Archive session, agent,
  model), kept in memory; missing, another agent/model, or older than the last turn answered in internal → a new agent
  session primed with the context Oracle builds for its own loop (summary + recent messages + memory).
- Fails (not installed, no login, error, limit) → ``AgentError``; the caller redoes the turn in internal when
  ``oracle.brain.fallback`` = internal.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("hestia_oracle.external_agent")

SELF_URL = "http://127.0.0.1:19004"          # this Oracle (Dockerfile CMD port): the bridge calls back here only
_RUN_TTL = 3600
_lock = threading.Lock()
_runs: dict[str, dict[str, Any]] = {}
_sessions: dict[tuple[str, str, str], tuple[str, float]] = {}
_internal_at: dict[str, float] = {}


class AgentError(RuntimeError):
    """The external agent failed. ``log`` = tool calls it already made in this turn (Cindy 2: the fallback must
    continue from them, never redo a write)."""

    def __init__(self, *args, log: list[dict] | None = None):
        super().__init__(*args)
        self.log = list(log or [])


# ── settings ─────────────────────────────────────────────────────────────────

def settings_now() -> dict[str, str]:
    from core.services import oracle_settings as s
    get = s.settings.get
    return {"mode": str(get(s.BRAIN_MODE, "internal") or "internal"), "agent": str(get(s.BRAIN_AGENT, "claude") or "claude"),
            "model": str(get(s.BRAIN_MODEL, "") or "").strip(), "fallback": str(get(s.BRAIN_FALLBACK, "internal") or "internal")}


def _claude_step(use_case: str) -> dict | None:
    """The first usable step of *use_case*'s list, when it is the Claude subscription: Claude itself runs the turn."""
    from core.services import llm_chains, llm_providers
    step = llm_chains.first_step(use_case)
    return step if step and llm_providers.type_of(step["provider"]) == "claude_cli" else None


def brain(use_case: str = "oracle.general") -> dict[str, str]:
    """The settings plus the model that answers *use_case*: the one of its list."""
    from core.services import thinking_levels
    cfg = settings_now()
    if cfg["agent"] == "claude" or _picked(use_case):
        step = _claude_step(use_case)
        if step:
            cfg.update(agent="claude", model=step["model"], provider=step["provider"],
                       effort=thinking_levels.level_for(use_case, step["provider"], step["model"])
                       or {"true": "high", "false": "low"}.get(str(step.get("thinking") or ""), ""))
    return cfg


def _picked(use_case: str) -> bool:
    """Whether a model was picked for this conversation: then it alone says who runs the turn."""
    from core.services import thinking_levels
    return bool(thinking_levels.pick().get("model")) and use_case in thinking_levels.USES


def mode_for(use_case: str) -> str:
    """internal | external for *use_case*: external when the first usable model of its list is the Claude subscription
    (a list written on the page Models, or the older brain mode), or when Codex is the external agent."""
    from core.services import llm_chains, service_rules
    conf = llm_chains.usecase_config(use_case)
    if conf["mode"] == "internal":
        return "internal"
    if _chosen(conf["chain"]) or _picked(use_case):
        return "external" if _claude_step(use_case) else "internal"
    cfg = settings_now()
    if conf["mode"] != "external" and cfg["mode"] != "external":
        return "internal"
    if cfg["agent"] == "claude" and cfg["fallback"] == "internal":      # out of quota: the next of the list, at once
        first = next(iter(llm_chains.chain_steps(use_case)), None)
        if first and (llm_chains.exhausted_until(first["provider"], first["model"])
                      or service_rules.block(first["provider"], first["model"])):
            return "internal"
    return "external"


def by_list(use_case: str) -> bool:
    """Whether *use_case* follows a list written on the page Models."""
    from core.services import llm_chains
    return _chosen(llm_chains.usecase_config(use_case)["chain"])


def _chosen(chain: str) -> bool:
    """Whether the owner wrote this list on the page Models: then it alone decides."""
    from core.services import llm_chains
    return bool((llm_chains.chains().get(chain) or {}).get("set"))


def falls_back(use_case: str) -> bool:
    """Whether another model answers when the external agent did not: always with a list of the page Models."""
    return by_list(use_case) or _picked(use_case) or settings_now()["fallback"] == "internal"


def available(agent: str = "") -> tuple[bool, str]:
    adapter = _ADAPTERS.get(agent or brain()["agent"])
    if adapter is None:
        return False, f"unknown agent {agent!r}"
    return adapter.available()


# ── tool runs (one per turn, read by the MCP bridge through /api/agent-bridge/<token>) ───────────────────────

def open_run(tools: list, inbox: list | None = None, on_step=None) -> str:
    """*inbox*: tools that join the turn while it runs (a module opened with ``module_manual``). *on_step*: gets the
    frames of every tool used (``tool_steps``), so the chat shows them while the agent works."""
    token = secrets.token_urlsafe(24)
    with _lock:
        now = time.time()
        for old in [k for k, r in _runs.items() if r["expires"] < now]:
            del _runs[old]
        _runs[token] = {"tools": {t.name: t for t in tools}, "inbox": inbox if inbox is not None else [], "log": [], "on_step": on_step,
                        "expires": now + _RUN_TTL}
    return token


def close_run(token: str) -> list[dict]:
    with _lock:
        run = _runs.pop(token, None)
    return run["log"] if run else []


def _run(token: str) -> dict:
    with _lock:
        run = _runs.get(token)
    if run is None or run["expires"] < time.time():
        raise KeyError("unknown or expired run")
    return run


def _take_joined(run: dict) -> bool:
    """Move the tools that joined the turn among the run's; True when there were some."""
    new = {t.name: t for t in run["inbox"] if t.name not in run["tools"]}
    run["tools"].update(new)
    return bool(new)


def list_tools(token: str) -> list[dict]:
    return [{"name": t.name, "description": t.description,
             "inputSchema": t.parameters if isinstance(t.parameters, dict) and t.parameters else {"type": "object"}}
            for t in sorted(_run(token)["tools"].values(), key=lambda t: t.name)]


def call_tool(token: str, name: str, params: dict) -> dict:
    """Run one of the turn's tools (same handler as the internal loop) and log it like the internal loop."""
    run = _run(token)
    tool = run["tools"].get(name)
    if tool is None:
        return {"ok": False, "result": f"Unknown tool: {name}"}
    from core.services import tool_steps
    title, on_step = getattr(tool, "title", "") or name, run.get("on_step")
    with _lock:
        run["used"] = turn = run.get("used", 0) + 1
    if on_step:
        on_step(tool_steps.started(name, title, turn, params))
    t0 = time.perf_counter()
    try:
        ok, result = tool.handler(**(params or {}))
    except Exception as exc:
        ok, result = False, str(exc)
    block, result = tool_steps.take(result)
    ms = int((time.perf_counter() - t0) * 1000)
    preview = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    if on_step:
        on_step(tool_steps.ended(name, title, turn, ok=ok, ms=ms, text=preview, params=params, block=block,
                                 count=len(result) if isinstance(result, list) else 1,
                                 service=getattr(tool, "service", ""), writes=bool(getattr(tool, "writes", False))))
    logger.info("event=external_agent_tool tool=%s ok=%s duration_ms=%d result_chars=%d", name, ok, ms, len(preview))
    with _lock:
        run["log"].append({"tool": name, "ok": bool(ok), "result_preview": preview[:300], "turn": len(run["log"]) + 1,
                           "writes": bool(getattr(tool, "writes", False)), "title": getattr(tool, "title", "") or name,
                           "confirm": result.get("confirm") if ok and isinstance(result, dict)
                           and isinstance(result.get("confirm"), dict) else None,
                           "ask": result.get("ask") if ok and isinstance(result, dict)
                           and isinstance(result.get("ask"), dict) else None,
                           "undo": result.get("undo") if ok and isinstance(result, dict) and result.get("undo")
                           else None, "asked": bool(ok and isinstance(result, dict) and result.get("asked")),
                           "params": dict(params or {})})
    if ok:        # the filters used, or that an empty answer proves nothing: same words as the internal loop
        from core.agent_loop import result_limits
        preview += result_limits(name, bool(getattr(tool, "writes", False)), params, result)
    return {"ok": bool(ok), "result": preview, "tools_changed": _take_joined(run)}


def _bridge_server(token: str) -> dict:
    """How the CLI starts the stdio MCP bridge (this interpreter, Oracle's code dir)."""
    code_dir = str(Path(__file__).resolve().parents[2])
    return {"command": sys.executable, "args": ["-m", "core.services.mcp_bridge"],
            "env": {"HESTIA_BRIDGE_URL": f"{SELF_URL}/api/agent-bridge/{token}", "PYTHONPATH": code_dir}}


# ── sessions cache ───────────────────────────────────────────────────────────

def note_internal_turn(session_id: str) -> None:
    """A turn of *session_id* was answered in internal: a cached agent session no longer has the full history."""
    if session_id:
        with _lock:
            _internal_at[session_id] = time.time()


def _cached(session_id: str, agent: str, model: str) -> str:
    with _lock:
        hit = _sessions.get((session_id, agent, model))
        if not hit or hit[1] < _internal_at.get(session_id, 0.0):
            return ""
        return hit[0]


def _remember(session_id: str, agent: str, model: str, agent_session: str) -> None:
    if session_id and agent_session:
        with _lock:
            _sessions[(session_id, agent, model)] = (agent_session, time.time())


def forget(session_id: str) -> None:
    with _lock:
        for key in [k for k in _sessions if k[0] == session_id]:
            del _sessions[key]


# ── turns ────────────────────────────────────────────────────────────────────

def run_turn(*, session_id: str, user_message: str, system_prompt: str, primer: str, tools: list,
             use_case: str = "oracle.general", turn_notes: str = "", inbox: list | None = None,
             on_step=None) -> tuple[str, list[dict]]:
    """One chat turn by the external agent with Hestia's tools. Returns (answer, tool log). *turn_notes*: what holds
    for this message only (time, presence, quoted message, voice…), so it goes with the message, resumed or not."""
    cfg = brain(use_case)
    adapter = _ADAPTERS.get(cfg["agent"])
    if adapter is None:
        raise AgentError(f"unknown agent {cfg['agent']!r}")
    ok, detail = adapter.available()
    if not ok:
        raise AgentError(detail)
    resume = _cached(session_id, cfg["agent"], cfg["model"])
    before = [p for p in ("" if resume else primer.strip(), turn_notes.strip()) if p]
    prompt = "\n\n".join([*before, f"USER: {user_message}"]) if before else user_message
    token = open_run(tools, inbox, on_step)
    try:
        result = _timed(adapter, use_case, cfg, system_prompt, prompt, resume, token)
    except AgentError as exc:
        exc.log = close_run(token)
        raise
    log = close_run(token)
    _remember(session_id, cfg["agent"], cfg["model"], result.get("session_id", ""))
    return result["text"], log


def ask(prompt: str, system: str = "", use_case: str = "oracle.general") -> str:
    """One shot without tools (``/api/llm/generate`` of a use case in external)."""
    cfg = brain(use_case)
    adapter = _ADAPTERS.get(cfg["agent"])
    if adapter is None:
        raise AgentError(f"unknown agent {cfg['agent']!r}")
    ok, detail = adapter.available()
    if not ok:
        raise AgentError(detail)
    return _timed(adapter, use_case, cfg, system, prompt, "", "")["text"]


def _step_failed(use_case: str, cfg: dict, exc: Exception) -> None:
    """The next model of the list takes over: no second try of the one that has just failed."""
    from core.services import llm_chains
    if not cfg.get("provider"):
        return
    if llm_chains.is_quota_error(exc):
        llm_chains.mark_exhausted(cfg["provider"], cfg["model"], exc)
    else:
        llm_chains.rest(use_case, {"provider": cfg["provider"], "model": cfg["model"]})


def _timed(adapter, use_case: str, cfg: dict, system: str, prompt: str, resume: str, token: str) -> dict:
    from core.services import background_jobs, llm_stats, llm_usage
    model = cfg["model"] or adapter.DEFAULT_MODEL
    with background_jobs.begin(use_case, prompt) as job, \
            llm_usage.step(use_case, f"agent:{cfg['agent']}", 0, cfg["agent"], model) as usage:
        job.trying(cfg["agent"], model)
        job.piece()
        t0 = time.perf_counter()
        try:
            result = adapter.run(model=cfg["model"], system=system, prompt=prompt, resume=resume,
                                 bridge=_bridge_server(token) if token else None,
                                 **({"effort": cfg["effort"]} if cfg.get("effort") else {}))
        except Exception as exc:
            llm_usage.finish(usage, "error", str(exc)[:300])
            logger.warning("[🔄] event=external_agent_failed agent=%s model=%s error=%s", cfg["agent"], model,
                           str(exc)[:300])
            _step_failed(use_case, cfg, exc)
            raise AgentError(str(exc)) from exc
        u = result.get("usage") or {}
        llm_stats.record(f"agent:{cfg['agent']}", cfg["agent"], model, prompt_tokens=int(u.get("input", 0)),
                         cached_tokens=int(u.get("cached", 0)), output_tokens=int(u.get("output", 0)),
                         cost_usd=float(u.get("cost_usd", 0) or 0))
        llm_usage.finish(usage)
        job.answered(result.get("text"))
    logger.info("event=external_agent_turn agent=%s model=%s resumed=%s ms=%d tools=%s", cfg["agent"], model,
                bool(resume), int((time.perf_counter() - t0) * 1000), bool(token))
    return result


# ── adapters ─────────────────────────────────────────────────────────────────

def _subprocess(cmd: list[str], prompt: str, timeout: int) -> subprocess.CompletedProcess:
    from agents.llm_config import cli_env
    with tempfile.TemporaryDirectory(prefix="oracle-agent-") as cwd:   # empty dir: no project files picked up
        return subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              cwd=cwd, env=cli_env(), timeout=timeout)


def _timeout() -> int:
    from core.services import oracle_settings
    return max(30, oracle_settings.get_int(oracle_settings.GATEWAY_CHAT_TIMEOUT, 600))


class ClaudeCodeAgent:
    """`claude -p` with the subscription login; only Hestia's MCP tools (built-in tools off)."""
    DEFAULT_MODEL = "sonnet"

    @staticmethod
    def bin() -> str:
        from core.services import claude_program
        return claude_program.path()

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if not shutil.which(cls.bin()):
            return False, "claude CLI not installed (ORACLE_INSTALL_CLAUDE_CODE=1)"
        creds = Path.home() / ".claude" / ".credentials.json"
        from agents.llm_config import claude_token
        if not claude_token() and not creds.exists():
            return False, "no subscription login (CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`)"
        return True, "ok"

    @classmethod
    def command(cls, model: str, system: str, resume: str, mcp_file: str, effort: str = "") -> list[str]:
        cmd = [cls.bin(), "-p", "--output-format", "json", "--verbose", "--tools", ""]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        if system:
            cmd += ["--system-prompt", system]
        if mcp_file:
            cmd += ["--mcp-config", mcp_file, "--strict-mcp-config", "--allowedTools", "mcp__hestia"]
        else:
            cmd += ["--strict-mcp-config"]
        if resume:
            cmd += ["--resume", resume]
        return cmd

    @classmethod
    def run(cls, *, model: str, system: str, prompt: str, resume: str, bridge: dict | None,
            effort: str = "") -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".json", prefix="oracle-mcp-", delete=False) as fh:
            json.dump({"mcpServers": {"hestia": bridge}} if bridge else {"mcpServers": {}}, fh)
            mcp_file = fh.name
        try:
            proc = _subprocess(cls.command(model, system, resume, mcp_file if bridge else "", effort), prompt, _timeout())
        finally:
            os.unlink(mcp_file)
        from agents.providers.claude_cli import closing
        data = closing(proc.stdout or "")
        if proc.returncode != 0 or data.get("is_error") or "result" not in data:
            raise AgentError(f"claude rc={proc.returncode}: {(data.get('result') or proc.stderr or proc.stdout or '')[:300]}")
        usage = data.get("usage") or {}
        fresh, read = int(usage.get("input_tokens") or 0), int(usage.get("cache_read_input_tokens") or 0)
        write = int(usage.get("cache_creation_input_tokens") or 0)
        return {"text": str(data.get("result") or "").strip(), "session_id": str(data.get("session_id") or ""),
                "usage": {"input": fresh + read + write, "cached": read, "output": int(usage.get("output_tokens") or 0),
                          "cost_usd": float(data.get("total_cost_usd") or 0)}}


class CodexAgent:
    """`codex exec --json` with the ChatGPT login (`codex login`, mounted ~/.codex); Hestia's MCP tools only."""
    DEFAULT_MODEL = ""

    @staticmethod
    def bin() -> str:
        return os.getenv("ORACLE_CODEX_BIN", "codex")

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if not shutil.which(cls.bin()):
            return False, "codex CLI not installed (ORACLE_INSTALL_CODEX=1)"
        home = Path(os.getenv("CODEX_HOME", str(Path.home() / ".codex")))
        if not (home / "auth.json").exists():
            return False, f"no Codex login ({home}/auth.json from `codex login`)"
        return True, "ok"

    @staticmethod
    def _toml(value: Any) -> str:
        return json.dumps(value) if not isinstance(value, dict) else \
            "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in value.items()) + "}"

    @classmethod
    def command(cls, model: str, resume: str, bridge: dict | None) -> list[str]:
        cmd = [cls.bin(), "exec"] + (["resume", resume] if resume else []) + [
            "--json", "--skip-git-repo-check", "--sandbox", "read-only"]
        if model:
            cmd += ["-m", model]
        if bridge:
            cmd += ["-c", f"mcp_servers.hestia.command={cls._toml(bridge['command'])}",
                    "-c", f"mcp_servers.hestia.args={cls._toml(bridge['args'])}",
                    "-c", f"mcp_servers.hestia.env={cls._toml(bridge['env'])}"]
        return cmd + ["-"]

    @classmethod
    def run(cls, *, model: str, system: str, prompt: str, resume: str, bridge: dict | None) -> dict:
        # Codex has no system prompt flag: the contract goes first in a new session (the cache keeps it after).
        text = prompt if resume or not system else f"{system}\n\n{prompt}"
        proc = _subprocess(cls.command(model, resume, bridge), text, _timeout())
        session, answer, usage, error = resume, [], {}, ""
        for line in (proc.stdout or "").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("type", "")
            if kind == "thread.started":
                session = str(ev.get("thread_id") or session)
            elif kind == "item.completed" and (ev.get("item") or {}).get("type") == "agent_message":
                answer.append(str(ev["item"].get("text") or ""))
            elif kind == "turn.completed":
                usage = ev.get("usage") or {}
            elif kind in ("turn.failed", "error"):
                error = str((ev.get("error") or {}).get("message") if isinstance(ev.get("error"), dict)
                            else ev.get("message") or ev)
        if proc.returncode != 0 or error or not answer:
            raise AgentError(f"codex rc={proc.returncode}: {(error or proc.stderr or '')[:300]}")
        inp = int(usage.get("input_tokens") or 0)
        return {"text": answer[-1].strip(), "session_id": session,
                "usage": {"input": inp, "cached": int(usage.get("cached_input_tokens") or 0),
                          "output": int(usage.get("output_tokens") or 0)}}


_ADAPTERS = {"claude": ClaudeCodeAgent, "codex": CodexAgent}
