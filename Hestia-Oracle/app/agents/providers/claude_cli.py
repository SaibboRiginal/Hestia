"""Provider ``claude_cli`` — Claude through the user's subscription, via the official `claude` CLI.

Same login as Forge (``CLAUDE_CODE_OAUTH_TOKEN``), no extra cost, but one CLI start per call
(slower) and the subscription usage limits are shared with Forge.  Claude Code's own tools
are disabled and no MCP server is loaded: Oracle's agent loop stays in charge, and the
domain-filtered tools are described in the prompt and returned as ``<tool_call>{json}</tool_call>``
blocks (parsed here into native tool calls).  Pictures and PDFs travel inside the message
(``--input-format stream-json``).  Anthropic API keys are never passed to the CLI.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any

from agents.providers.base import LLMProvider, picked_level, think_level, tool_result

logger = logging.getLogger("hestia_oracle.providers.claude_cli")

_TOOL_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)

_TOOL_PROTOCOL = (
    "TOOLS. To call tools reply ONLY with one block per call:\n"
    '<tool_call>{"name": "<tool>", "params": {...}}</tool_call>\n'
    "No tool needed → answer the user normally, no blocks.\n"
)


def closing(out: str) -> dict:
    """The CLI's closing object: the whole output, its last item, or the last ``result`` line of a stream. {} when there
    is none. How much of the subscription is used comes with it (``service_rules``)."""
    from core.services import service_rules
    service_rules.note_claude(out)
    for text in (out, *reversed(out.splitlines())):
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, list):
            data = next((d for d in reversed(data) if isinstance(d, dict) and d.get("type") == "result"), {})
        if isinstance(data, dict) and ("result" in data or data.get("type") == "result"):
            return data
    return {}


def file_block(data: str, mime_type: str) -> dict:
    """A picture or a PDF (base64) as a content block of Claude's messages."""
    return {"type": "document" if mime_type == "application/pdf" else "image",
            "source": {"type": "base64", "media_type": mime_type, "data": data}}


class ClaudeCliProvider(LLMProvider):
    TYPE = "claude_cli"
    LABEL = "Claude (subscription)"
    CONTEXT_WINDOW = 200_000
    BILLING = "Claude subscription · limits shared with Forge"
    CONFIG_FIELDS = (
        {"key": "bin", "type": "string", "label": "claude command", "default": "claude"},
        {"key": "authed", "type": "bool", "label": "Subscription login present", "default": False},
        {"key": "env", "type": "object", "label": "Process environment", "default": None},
        {"key": "effort_by_mode", "type": "object", "label": "Reasoning per mode",
         "default": {"fast": "low", "normal": "medium", "deep": "high"}},
        {"key": "timeout_sec", "type": "int", "label": "Timeout (seconds)", "default": 300},
    )
    CAPABILITIES = frozenset({"chat", "tools", "vision", "thinking"})

    def available(self) -> tuple[bool, str]:
        if not shutil.which(str(self.config.get("bin") or "claude")):
            return False, "claude CLI not installed (ORACLE_INSTALL_CLAUDE_CODE=1)"
        if not self.config.get("authed"):
            return False, "no subscription login (CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`)"
        return True, "ok"

    def list_models(self) -> list[str]:
        """The models of the subscription, as the program itself tells them (``core.services.claude_program``)."""
        from core.services import claude_program
        return [row["value"] for row in claude_program.models()]

    def _run(self, model: str, system: str, prompt: str | list[dict], thinking: Any) -> str:
        """One call. *prompt* = the text, or content blocks (pictures, PDFs, text) sent as one JSON message."""
        ok, detail = self.available()
        if not ok:
            raise RuntimeError(f"claude_cli provider unavailable: {detail}")
        effort = picked_level() or (self.config.get("effort_by_mode") or {}).get(think_level(thinking), "low")
        blocks = isinstance(prompt, list)
        formats = (["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"] if blocks
                   else ["--output-format", "json", "--verbose"])
        if blocks:
            prompt = json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n"
        cmd = [str(self.config["bin"]), "-p", *formats, "--model", model,
               "--effort", effort, "--tools", "", "--strict-mcp-config", "--no-session-persistence"]
        if system:
            cmd += ["--system-prompt", system]
        t0 = time.perf_counter()
        # Empty working dir: no CLAUDE.md or project settings are picked up.
        with tempfile.TemporaryDirectory(prefix="oracle-claude-") as cwd:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", cwd=cwd, env=self.config.get("env"),
                                  timeout=int(self.config["timeout_sec"]))
        elapsed = int((time.perf_counter() - t0) * 1000)
        data = closing(proc.stdout or "")
        if proc.returncode != 0 or data.get("is_error") or "result" not in data:
            raise RuntimeError(f"claude CLI failed rc={proc.returncode}: "
                               f"{(data.get('result') or proc.stderr or proc.stdout or '')[:300]}")
        usage = data.get("usage") or {}
        logger.info("event=claude_cli_call model=%s effort=%s ms=%d input=%s output=%s cache_read=%s",
                    model, effort, elapsed, usage.get("input_tokens"), usage.get("output_tokens"),
                    usage.get("cache_read_input_tokens"))
        try:
            from core.services import llm_stats
            # Subscription: total_cost_usd is what the same call would cost on the API.
            llm_stats.record_anthropic(self.label, self.TYPE, model, usage,
                                       cost_usd=float(data.get("total_cost_usd") or 0))
        except Exception as exc:  # stats never break a call
            logger.debug("event=claude_cli_stats_failed error=%s", exc)
        return str(data.get("result") or "").strip()

    def ask(self, model: str, system: str, prompt: str, thinking: Any = None) -> str:
        return self._run(model, system, prompt, thinking)

    def ask_with_attachment(self, model: str, system: str, file_bytes: bytes, mime_type: str,
                            prompt: str, thinking: Any = None) -> str:
        if not mime_type.startswith("image/") and mime_type != "application/pdf":
            return super().ask_with_attachment(model, system, file_bytes, mime_type, prompt, thinking)
        data = base64.standard_b64encode(file_bytes).decode("ascii")
        return self._run(model, system, [file_block(data, mime_type), {"type": "text", "text": prompt}], thinking)

    def ask_messages(self, model: str, messages: list[dict], thinking: Any = None) -> str:
        """An OpenAI-shaped conversation without tools (``/api/llm/chat``) as one call, pictures included."""
        system, blocks = [], []
        turns = [m for m in messages if m.get("role") != "system"]
        for msg in messages:
            content = msg.get("content") or ""
            parts = content if isinstance(content, list) else [{"type": "text", "text": str(content)}]
            text = "\n".join(str(p.get("text") or "") for p in parts if p.get("type") == "text")
            if msg.get("role") == "system":
                system.append(text)
                continue
            for part in parts:
                url = str((part.get("image_url") or {}).get("url") or "") if part.get("type") == "image_url" else ""
                if url.startswith("data:") and "," in url:
                    head, data = url.split(",", 1)
                    blocks.append(file_block(data, head[5:].split(";")[0] or "image/jpeg"))
            if text:
                speaker = f"[{msg.get('role') or 'user'}]\n" if len(turns) > 1 else ""
                blocks.append({"type": "text", "text": speaker + text})
        only_text = all(b["type"] == "text" for b in blocks)
        prompt = "\n\n".join(b["text"] for b in blocks) if only_text else blocks
        return self._run(model, "\n\n".join(system), prompt, thinking)

    def ask_with_tools(self, model: str, system: str, prompt: str, tools: list[dict],
                       thinking: Any = None) -> dict:
        specs = "\n".join(
            f"- {t.get('name')}: {str(t.get('description') or '').strip()}\n"
            f"  params: {json.dumps((t.get('parameters') or {}).get('properties') or {}, ensure_ascii=False)}"
            for t in tools if t.get("name"))
        text = self._run(model, system, f"{_TOOL_PROTOCOL}{specs}\n\n{prompt}", thinking)
        calls = []
        for block in _TOOL_CALL.findall(text):
            try:
                item = json.loads(block)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("name"):
                params = item.get("params") if isinstance(item.get("params"), dict) else {}
                calls.append({"name": str(item["name"]).strip(), "params": params})
        logger.info("event=claude_cli_tool_decision model=%s tool_calls=%s text_len=%d",
                    model, [c["name"] for c in calls], len(text))
        return tool_result(calls, "" if calls else text)
