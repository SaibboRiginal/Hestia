"""Claude-like reply rendering for Telegram.

One Oracle stream → ONE answer message (split only when > 4096 chars):

    ┌ status message (reused) ──────────────────────────────┐
    │ live status / live steps / streaming tokens ▍          │  while working
    │ ▸ Reasoning · 3 steps      (expandable blockquote)     │  final («Tools used · N» with no reasoning)
    │ answer…                                                │
    │ Remembered: the user has two kids         (italic)     │  notices (inline)
    │ [ Listen ]  [ 👍 ] [ 👎 ]                               │  one row (voice_service)
    └────────────────────────────────────────────────────────┘

Settings: thinking_display and notice_mode (chat_settings). No emoji (docs/work/2026-10-23-telegram-from-scratch §7).
Notices are the standard Oracle `notice` packets.
"""
from __future__ import annotations

import logging
import re
import time
from html import escape

from telegram_bot import core
import message_format
from hestia_common import ui_blocks
from telegram_bot.services import chat_settings
from telegram_bot.services.chat_settings import NoticePolicy
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.reply")

TG_LIMIT = 4000
EDIT_INTERVAL = 1.2          # Telegram tolerates ~1 edit/s per chat
MAX_STEP_LINES = 14


_last_model: dict[int, str] = {}   # chat → model of its last answer (in memory: after a restart the first answer has no line)


def model_changed(chat_id, model: str) -> str:
    """The model's name when another one than last time answers in this chat ('' otherwise): one line above the
    answer says it, like the divider of the other clients."""
    model = str(model or "").strip()
    if not model:
        return ""
    before = _last_model.get(chat_id, "")
    _last_model[chat_id] = model
    if len(_last_model) > 500:
        _last_model.pop(next(iter(_last_model)))
    return model if before and before != model else ""


class ReplyRenderer:
    def __init__(self, chat_id: int, status_message_id: int, settings: dict):
        self.chat_id = chat_id
        self.msg_id = status_message_id
        self.settings = settings or {}
        self.thinking_mode = chat_settings.value(self.settings, "thinking_display")
        self.stream = True
        self.policy = NoticePolicy.from_settings(self.settings)
        self.status_text = ""
        self.steps: list[str] = []
        self.tokens: list[str] = []
        self.notices: list[dict] = []
        self.tool_calls = 0
        self.reasoning = 0
        self.answer_ids: list[int] = []      # message ids holding the final answer
        self.answer_last_html = ""
        self.answer_text = ""                # plain final answer (for «Listen»)
        self.trace_id = ""                   # Oracle's id of this turn: a 👍/👎 lands on it (training dataset)
        self._last_edit = 0.0
        self._last_sent = ""
        self.finalized = False
        self.reaction = ""                   # Hestia's emoji on the owner's message (living-hestia F4)
        self.origin_label = ""               # who started the turn when it is not the owner (Cindy 6)
        self.buttons: list[dict] = []        # hestia-ui buttons of the answer (Cindy 9)
        self.changes: dict | None = None     # `changes` frame: writes of this turn with undo (Cindy 13)

    # ── live phase ─────────────────────────────────────────────────────────
    def on_status(self, text: str) -> None:
        self.status_text = str(text or "").strip()
        if not self.tokens:
            self._live_edit()

    def on_thinking(self, evt: dict) -> None:
        action = str(evt.get("action") or "")
        tool = str(evt.get("tool") or "")
        meta = evt.get("metadata") if isinstance(evt.get("metadata"), dict) else {}
        if action == "reasoning" and str(evt.get("content") or "").strip():
            self.reasoning += 1
            self.steps.append("• " + str(evt["content"]).strip().split("\n")[0][:180])
        elif action == "tool_call" and tool:
            self.tool_calls += 1
            self.steps.append(tr("• Using: {0}", _tool_label(tool)))
        elif action == "tool_result" and tool:
            n = meta.get("result_count")
            self.steps.append((tr("  done") if meta.get("ok") else tr("  failed")) + (tr(" · {0} results", n) if n else ""))
        if self.thinking_mode == "live" and not self.tokens:
            self._live_edit()

    def on_agent(self, evt: dict) -> None:
        """Module agent at work (Oracle operating mode «agents»): one status line while it works, one step each."""
        label = tr(str(evt.get("label") or evt.get("module") or ""))
        event = str(evt.get("event") or "")
        if event == "start":
            self.steps.append(tr("• {0}: working…", label))
            self.status_text = tr("{0}: working…", label)
        elif event == "end":
            self.steps.append(tr("  {0}: done", label) if evt.get("ok") else tr("  {0}: failed", label))
        else:
            return
        if not self.tokens:
            self._live_edit()

    def on_token(self, text: str) -> None:
        if not text:
            return
        self.tokens.append(str(text))
        if self.stream:
            partial = "".join(self.tokens)
            # partial HTML may be unbalanced → show it escaped, final render replaces it
            self._edit(escape(_strip_tags(partial))[-TG_LIMIT + 10:] + " ▍", parse_mode="HTML", throttle=True)

    def on_notice(self, packet: dict) -> None:
        if isinstance(packet, dict) and self.policy.allows(packet):
            self.notices.append(packet)

    # ── final phase ────────────────────────────────────────────────────────
    def on_changes(self, frame: dict) -> None:
        if isinstance(frame, dict) and frame.get("items"):
            self.changes = frame

    def on_final(self, reply: str, origin: dict | None = None, model: str = "") -> None:
        answer = str(reply or "").strip() or "".join(self.tokens).strip()
        if ui_blocks.has_blocks(answer):
            self.buttons = ui_blocks.buttons(answer)
            answer = ui_blocks.to_text(answer)
        if isinstance(origin, dict) and origin.get("level") not in (None, "", "user"):
            self.origin_label = str(origin.get("label") or "")
        if not answer:
            answer = tr("The answer came back empty: ask me again, maybe in other words.")
        else:
            self.answer_text = answer
        html = message_format.render_answer_html(answer)
        if self.origin_label:
            html = f"<i>{escape(self.origin_label)}</i>\n{html}"
        changed = model_changed(self.chat_id, model)
        if changed:
            html = f"<i>〜 {escape(changed)} 〜</i>\n{html}"
        parts = self._split(html)
        head = self._reasoning_block()
        if head:
            if len(head) + len(parts[0]) + 2 <= TG_LIMIT:
                parts[0] = f"{head}\n{parts[0]}"
            else:
                parts.insert(0, head)
        first = self.msg_id
        if not self._edit(parts[0], parse_mode="HTML", throttle=False, force=True):
            # The «Thinking…» message is gone or Telegram refused the edit: the answer arrives as a new one.
            logger.warning("[🔄] event=answer_edit_failed chat_id=%s fallback=new_message", self.chat_id)
            first = self._send(parts[0]) or first
        self.answer_ids = [first]
        for part in parts[1:]:
            mid = self._send(part)
            if mid:
                self.answer_ids.append(mid)
        self.answer_last_html = parts[-1]
        self.finalized = True

    def finish(self) -> None:
        """After the stream ends: render collected notices per the user's mode."""
        if not self.finalized:
            self.on_final("".join(self.tokens))
        self._notices()
        from telegram_bot.services import answer_extras
        if self.changes:
            answer_extras.send_changes(self.chat_id, self.changes)
        if self.buttons:
            answer_extras.send_buttons(self.chat_id, self.buttons)

    def _notices(self) -> None:
        if not self.notices:
            return
        lines = [self._notice_line(n) for n in self.notices]
        # footer under the answer, same message (new message only if it would not fit)
        footer = "\n".join(lines)
        combined = f"{self.answer_last_html}\n\n{footer}"
        last_id = self.answer_ids[-1] if self.answer_ids else None
        if last_id and len(combined) <= TG_LIMIT:
            self._edit(combined, parse_mode="HTML", throttle=False, force=True, message_id=last_id)
            self.answer_last_html = combined
        else:
            self._send(footer)

    # ── helpers ────────────────────────────────────────────────────────────
    def _notice_line(self, n: dict) -> str:
        """One italic line, no emoji; 🔴 only on what did not work."""
        title = escape(_strip_emoji(n.get("title") or ""))
        detail = escape(_strip_emoji(n.get("detail") or ""))
        text = f"{title}: {detail}" if title and detail else (title or detail)
        dot = "🔴 " if str(n.get("level") or "") == "error" else ""
        return f"{dot}<i>{text}</i>"

    def _reasoning_block(self) -> str:
        if self.thinking_mode == "hidden" or not self.steps:
            return ""
        steps = self.steps[-MAX_STEP_LINES:]
        more = len(self.steps) - len(steps)
        # The title says what is inside: «Reasoning» only when the model really reasoned, otherwise the block
        # is the list of the tools used (same rule as the WebUI's chat-thinking).
        tools = tr("1 tool") if self.tool_calls == 1 else tr("{0} tools", self.tool_calls)
        if self.reasoning:
            title = tr("Reasoning")
            summary = (tr("1 step") if self.reasoning == 1 else tr("{0} steps", self.reasoning)) + (
                f" · {tools}" if self.tool_calls else "")
        else:
            title, summary = tr("Tools used"), str(self.tool_calls)
        body = "\n".join(escape(s) for s in steps)
        if more:
            body = f"… (+{more})\n" + body
        tag = "<blockquote>" if self.thinking_mode == "detailed" else "<blockquote expandable>"
        return f"{tag}<b>{title}</b> · {summary}\n{body}</blockquote>"

    def _live_edit(self) -> None:
        text = f"<i>{escape(_strip_emoji(self.status_text) or tr('Working on it…'))}</i>"
        if self.thinking_mode == "live" and self.steps:
            text += "\n" + "\n".join(escape(s) for s in self.steps[-4:])
        self._edit(text, parse_mode="HTML", throttle=True)

    def _split(self, html: str) -> list[str]:
        return message_format.split_long_message(html, TG_LIMIT) or [html]

    def _edit(self, text: str, parse_mode: str = "HTML", throttle: bool = True, force: bool = False,
              message_id: int | None = None) -> bool:
        """False only when the text is not on the screen (Telegram refused it, or the message is gone)."""
        now = time.monotonic()
        if throttle and not force and now - self._last_edit < EDIT_INTERVAL:
            return True
        target = message_id or self.msg_id
        if text == self._last_sent and target == self.msg_id:
            return True                  # Telegram rejects identical edits
        shown = True
        try:
            core.bot.edit_message_text(text, chat_id=self.chat_id, message_id=target,
                                       parse_mode=parse_mode, disable_web_page_preview=True)
        except Exception as exc:
            err = str(exc).lower()
            if "not modified" in err:
                pass
            elif "parse entities" in err or "can't parse" in err:
                try:
                    core.bot.edit_message_text(_strip_tags(text), chat_id=self.chat_id, message_id=target,
                                               disable_web_page_preview=True)
                except Exception as exc2:
                    shown = False
                    logger.debug("event=reply_edit_plain_failed error=%s", exc2)
            elif "too many requests" in err or "429" in err:
                logger.debug("event=reply_edit_rate_limited")
                shown = False
                if force:
                    wait = re.search(r"retry after (\d+)", err)       # Telegram says how long
                    time.sleep(min(int(wait.group(1)) + 0.5, 30) if wait else 1.5)
                    try:
                        core.bot.edit_message_text(text, chat_id=self.chat_id, message_id=target,
                                                   parse_mode=parse_mode, disable_web_page_preview=True)
                        shown = True
                    except Exception:
                        pass
            else:
                shown = False
                logger.debug("event=reply_edit_failed error=%s", exc)
        self._last_edit = time.monotonic()
        if target == self.msg_id and shown:
            self._last_sent = text
        return shown

    def _send(self, text: str) -> int | None:
        try:
            m = core.bot.send_message(self.chat_id, text, parse_mode="HTML", disable_web_page_preview=True)
            return getattr(m, "message_id", None)
        except Exception as exc:
            logger.debug("event=reply_send_html_failed error=%s", exc)
            try:
                m = core.bot.send_message(self.chat_id, _strip_tags(text), disable_web_page_preview=True)
                return getattr(m, "message_id", None)
            except Exception as exc2:
                logger.warning("event=reply_send_failed error=%s", exc2)
                return None


def _strip_emoji(text) -> str:
    from telegram_bot import ui
    return ui.strip_emoji(text)


def _tool_label(name: str) -> str:
    """A tool in words (its title), never its technical name when the catalog knows it."""
    try:
        from telegram_bot import catalog
        tool = catalog.get(name)
        if tool:
            return _strip_emoji(tool.title) or name
    except Exception:  # noqa: BLE001
        pass
    return name.replace("_", " ").replace(".", " ")


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", str(text or "")).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
