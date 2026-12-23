"""Chat with the assistant (docs/work/2026-10-23-telegram-from-scratch §7, §5.10).

A message (typed, voice note, file) is one chat turn: Oracle streams the answer into one message (``ReplyRenderer``),
notices go under it in italics, «Listen» and the vote share one row. A reply to a message — or a quote of part of
it — goes to the assistant as context (``quoted``). Confirm cards Oracle asks for (approvals, module questions,
the assistant's own questions) are buttons whose state is persisted (``store``), so they survive a restart.
"""
import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from html import escape
from typing import Any

import requests

from telegram_bot import catalog, core, store, ui
from telegram_bot.services import assistant_questions, chat_queue, chat_wait, reactions, stickers, voice_service
from telegram_bot.services.reply_renderer import ReplyRenderer
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.chat_service")

WORKING = "<i>Thinking…</i>"   # shown through tr


def consume_oracle_stream(res, renderer: "ReplyRenderer", signals: list, questions: list,
                          progress: dict | None = None) -> None:
    """Read Oracle NDJSON frames into the renderer. Standard frames: status, thinking,
    token, final, notice (system packets), question; legacy `signal` kept for flows.
    ``progress["lines"]`` counts the frames of the turn read so far (heartbeats are not frames of the turn): where to
    follow it again if the connection drops (docs/work/2026-11-27-chat-turn-survives)."""
    progress = progress if progress is not None else {}
    progress.setdefault("lines", 0)
    for line in res.iter_lines():
        if not line:
            continue
        try:
            data = json.loads(line)
        except ValueError:
            progress["lines"] += 1
            logger.warning("event=oracle_stream_bad_line len=%d", len(line))
            continue
        kind = data.get("type") if isinstance(data, dict) else None
        if kind == "heartbeat":            # Oracle is still working (e.g. a local model in line): keep waiting
            continue
        progress["lines"] += 1
        if kind == "final":
            progress["final"] = True
        if kind == "status":
            renderer.on_status(str(data.get("content") or ""))
        elif kind == "thinking":
            renderer.on_thinking(data)
        elif kind == "agent":
            renderer.on_agent(data)
        elif kind == "token":
            renderer.on_token(str(data.get("text") or ""))
        elif kind == "reaction":
            # Hestia reacts to the owner's message (living-hestia F4): applied by run_chat_turn on that message.
            renderer.reaction = str(data.get("emoji") or "")[:16]
        elif kind == "final":
            renderer.trace_id = str(data.get("trace_id") or "")[:40]
            if data.get("reaction_only"):
                # The reaction is the whole answer: no text bubble, the «Thinking…» message goes away.
                renderer.reaction = renderer.reaction or str(data.get("reaction") or "")[:16]
                renderer.finalized = True
                try:
                    core.bot.delete_message(renderer.chat_id, renderer.msg_id)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("event=reaction_only_status_delete_failed error=%s", exc)
                continue
            # Render the answer immediately; notices may still arrive (memory) and are added after.
            renderer.on_final(str(data.get("reply") or ""), data.get("origin"), str(data.get("model") or ""))
        elif kind == "changes":
            renderer.on_changes(data)
        elif kind == "notice":
            renderer.on_notice(data)
        elif kind == "signal":
            signals.append(data)
        elif kind == "question":
            questions.append(data)
        elif kind == "error":
            logger.warning("event=oracle_stream_error detail=%s", str(data.get("message") or data.get("content"))[:300])
            renderer.on_notice({"type": "notice", "kind": "error", "level": "error",
                                "title": tr("I couldn't finish the answer"), "detail": tr("try again shortly")})


class OracleUnavailable(Exception):
    """Oracle never accepted the request (down, unreachable, not registered): the message can be queued
    (SPEC docs/work/2026-10-19-oracle-offline §3). An error inside an answer is not this."""


@dataclass
class OracleResult:
    renderer: "ReplyRenderer"
    signals: list
    questions: list


_DOWN_STATUSES = {502, 503, 504}


# ── reply = context (§5.10) ──────────────────────────────────────────────────

def remember_notification_message(chat_id, message_id, notification_id: str) -> None:
    """A delivered notification: a reply to it carries its id."""
    store.put_pending(f"msg:{chat_id}:{message_id}", {"notification_id": str(notification_id)})


def quoted_of(message) -> dict | None:
    """``{text, from, at, ref}`` of the message this one replies to (only the quoted part when there is one)."""
    target = getattr(message, "reply_to_message", None)
    if target is None:
        return None
    quote = getattr(message, "quote", None)
    text = str(getattr(quote, "text", "") or "") or str(getattr(target, "text", "") or
                                                          getattr(target, "caption", "") or "")
    if not text.strip():
        return None
    sender = getattr(target, "from_user", None)
    kind = "assistant" if getattr(sender, "is_bot", False) else "user"
    chat_id = getattr(getattr(message, "chat", None), "id", "")
    ref = f"telegram:{chat_id}:{getattr(target, 'message_id', '')}"
    hit = store.get_pending(f"msg:{chat_id}:{getattr(target, 'message_id', '')}")
    if hit and hit.get("notification_id"):
        kind, ref = "notification", f"notification:{hit['notification_id']}"
    at = getattr(target, "date", None)
    return {"text": text.strip()[:2000], "from": kind, "ref": ref,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(at)) if at else None}


# ── one turn ─────────────────────────────────────────────────────────────────

def ask_oracle(chat_id, session_id: str, user_text: str, status_message_id: int,
               extra_instructions: str = "", queued: list[dict] | None = None,
               quoted: dict | None = None, spoken: bool = False) -> OracleResult:
    """Stream one chat turn from Oracle into a renderer on ``status_message_id``.
    ``spoken``: the answer is also said aloud, so Oracle keeps it short and speakable (living-hestia F1).
    ``queued``: messages written while the assistant could not answer ([{text, written_at}]), answered in one turn
    where the assistant decides how (oracle-offline v3 C). ``quoted``: the message replied to (context).
    Raises ``OracleUnavailable`` when Oracle did not accept the request."""
    session_settings = core.get_session_settings(str(chat_id))
    renderer = ReplyRenderer(chat_id, status_message_id, session_settings)
    signals: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    instructions = core.build_client_instructions_for_chat(str(chat_id))
    on_stage = stickers.stage(chat_id)
    if extra_instructions:
        instructions = f"{instructions}\n{extra_instructions}" if instructions else extra_instructions
    try:
        res_cm = requests.post(
            core.resolve_oracle_chat_url(),
            json={
                "message": user_text,
                "session_id": session_id,
                "notify_target": str(chat_id),
                "force_notification_compiler": False,
                "client_instructions": instructions,
                "client": "telegram",
                **({"queued": queued} if queued else {}),
                **({"quoted": quoted} if quoted else {}),
                **({"spoken": True} if spoken else {}),
                **({"stage": on_stage} if on_stage else {}),
            },
            stream=True,
            # (connect, max silence between chunks)
            timeout=(10, float(core.settings.get(core.tg_settings.ORACLE_STREAM_TIMEOUT))),
        )
    except (requests.ConnectionError, requests.Timeout) as error:
        raise OracleUnavailable(str(error)) from error
    with res_cm as res:
        if res.status_code in _DOWN_STATUSES:
            raise OracleUnavailable(tr("HTTP {0}", res.status_code))
        res.raise_for_status()
        turn_id = str((getattr(res, "headers", None) or {}).get("X-Hestia-Turn") or "")
        progress: dict = {"lines": 0}
        try:
            consume_oracle_stream(res, renderer, signals, questions, progress)
        except requests.RequestException as error:
            # The connection dropped but Oracle goes on with the turn: follow it again where we left it.
            follow_live_turn(session_id, turn_id, renderer, signals, questions, progress, error)
    renderer.finish()
    return OracleResult(renderer, signals, questions)


FOLLOW_FOR_S = 600.0         # how long a broken answer is followed again before giving up


def follow_live_turn(session_id: str, turn_id: str, renderer: "ReplyRenderer", signals: list, questions: list,
                     progress: dict, error: Exception) -> None:
    """The stream of a turn broke (timeout, network, Oracle or the Hub unreachable for a while): Oracle keeps running
    the turn on its own, so read it again from the last frame seen into the same message, retrying with a growing
    pause for up to ``FOLLOW_FOR_S``. When the turn is no longer live, its answer is taken from the conversation (it is
    saved there). Raises *error* only when no answer exists (docs/work/2026-11-27-chat-turn-survives)."""
    logger.warning("[🔄] event=oracle_stream_broken session_id=%s turn_id=%s lines=%d error=%s fallback=follow_again",
                   session_id, turn_id, progress.get("lines", 0), error)
    url = f"{core.resolve_oracle_chat_url()}/live/stream"
    until = time.time() + FOLLOW_FOR_S
    attempt = 0
    while True:
        attempt += 1
        try:
            with requests.get(url, params={"session_id": session_id, "offset": progress.get("lines", 0),
                                           "turn_id": turn_id},
                              stream=True,
                              timeout=(10, float(core.settings.get(core.tg_settings.ORACLE_STREAM_TIMEOUT)))) as res:
                if res.status_code == 404:
                    # Not live any more (ended a while ago, or Oracle restarted): the saved answer, if any.
                    if _deliver_saved_answer(session_id, renderer, progress):
                        return
                    break
                res.raise_for_status()
                consume_oracle_stream(res, renderer, signals, questions, progress)
            logger.info("event=oracle_stream_followed_again session_id=%s attempt=%d lines=%d",
                        session_id, attempt, progress.get("lines", 0))
            return
        except requests.RequestException as again:
            logger.warning("[🔄] event=oracle_stream_follow_failed session_id=%s attempt=%d error=%s",
                           session_id, attempt, again)
        if time.time() >= until:
            if _deliver_saved_answer(session_id, renderer, progress):
                return
            break
        time.sleep(min(5 * attempt, 60))
    raise error


def _deliver_saved_answer(session_id: str, renderer: "ReplyRenderer", progress: dict) -> bool:
    """The last message of the conversation is the assistant's answer to his message: show it in the same message."""
    if progress.get("final"):
        return True
    ok, data = catalog.route("oracle", f"api/ui/chats/{session_id}/messages", query={"limit": 4}, timeout=10)
    items = (data or {}).get("items") if ok and isinstance(data, dict) else None
    last = items[-1] if items else None
    if not isinstance(last, dict) or last.get("role") != "assistant" or not str(last.get("content") or "").strip():
        return False
    logger.info("[🔄] event=oracle_answer_from_history session_id=%s", session_id)
    renderer.on_final(str(last.get("content")), None, str(last.get("model") or ""))
    progress["final"] = True
    return True


def is_authorized(message) -> bool:
    user_id = str(message.from_user.id)
    if not core.is_allowed_user(user_id):
        from .setup_link import try_claim   # no owner yet: the one-time code of the guided setup
        if try_claim(message):
            return False
        logger.warning("event=unauthorized_access_attempt user_id=%s allowed_configured=%s",
                       user_id, bool(core.ALLOWED_USER_ID))
        core.bot.reply_to(message, tr("This is a private assistant."))
        return False
    return True


def _typing(chat_id) -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                core.bot.send_chat_action(chat_id, "typing")
            except Exception:  # noqa: BLE001
                pass
            stop.wait(4)

    threading.Thread(target=loop, daemon=True).start()
    return stop


def run_chat_turn(message, chat_id, user_text: str, *, status_msg=None, spoken: bool = False,
                  quoted: dict | None = None) -> None:
    """One chat turn: Oracle streams the reply into ``status_msg`` (queued while unavailable). ``spoken``: the
    text came from a voice note (live mode answers it by voice too).

    One answer at a time per chat (dossier real-test-problems B): a text written meanwhile waits with «Add now»
    (``chat_wait``) and goes as the next turn when the answer ends."""
    while not chat_wait.start(chat_id, core.get_session(chat_id)):
        if chat_wait.hold(message, chat_id, user_text, status_msg=status_msg):
            return                       # else the answer ended in between: this text goes now
    try:
        while True:
            signals = _one_turn(message, chat_id, user_text, status_msg=status_msg, spoken=spoken, quoted=quoted)
            held = chat_wait.finish(chat_id, signals)
            if not held:
                return
            logger.info("event=chat_held_messages_sent chat_id=%s count=%d", chat_id, len(held))
            message, user_text, status_msg, spoken, quoted = None, chat_wait.joined(held), None, False, None
    except BaseException:
        chat_wait.release(chat_id)
        raise


def _one_turn(message, chat_id, user_text: str, *, status_msg=None, spoken: bool = False,
              quoted: dict | None = None) -> list[dict]:
    """The turn itself; returns Oracle's signals (which «Add now» texts it took)."""
    session_id = core.get_session(chat_id)
    if status_msg is None:
        if message is not None:
            status_msg = core.bot.reply_to(message, tr(WORKING), parse_mode="HTML")
        else:
            status_msg = core.bot.send_message(chat_id, tr(WORKING), parse_mode="HTML")
    stop_typing = _typing(chat_id)
    try:
        # A voice note answered by voice too (spoken replies on): Oracle answers as speech.
        speak = bool(spoken and voice_service.is_live(chat_id))
        result = ask_oracle(chat_id, session_id, user_text, status_msg.message_id, quoted=quoted, spoken=speak)
        if getattr(result.renderer, "reaction", "") and message is not None:
            reactions.react(chat_id, getattr(message, "message_id", None), result.renderer.reaction)
        feedback = core.should_show_feedback_prompt(str(chat_id), str(user_text or "").strip())
        try:
            voice_service.after_reply(chat_id, result.renderer, spoken=spoken, feedback=feedback,
                                      reply_to=getattr(message, "message_id", None))
        except Exception as exc:              # the text reply is already there: voice is an addition
            logger.warning("[🔄] event=voice_after_reply_failed chat_id=%s error=%s", chat_id, exc)
        stickers.send(chat_id, result.signals)
        send_oracle_questions(chat_id, session_id, result.signals, result.questions)
        return result.signals
    except Exception as error:
        if isinstance(error, OracleUnavailable):
            queued = chat_queue.enqueue(chat_id, session_id, str(user_text or ""),
                                        getattr(message, "message_id", None), error)
            if queued is not None:
                core.bot.edit_message_text(chat_queue.queued_text(queued), chat_id=chat_id,
                                           message_id=status_msg.message_id, parse_mode="HTML")
                return []
        logger.warning("event=chat_turn_failed chat_id=%s error=%s", chat_id, error)
        core.bot.edit_message_text(ui.error(tr("I couldn't answer"), tr("Write to me again in a moment.")),
                                   chat_id=chat_id, message_id=status_msg.message_id, parse_mode="HTML")
        return []
    finally:
        stop_typing.set()


def chat_from_text(chat_id, text: str) -> None:
    """A text that was held (e.g. written in the middle of an action) goes to the chat now."""
    run_chat_turn(None, chat_id, text)


def handle_chat_message(message) -> None:
    """Plain text that no door, command or open flow took: a chat turn."""
    from telegram_bot.services.oauth_paste import complete_oauth_from_paste, match_oauth_callback
    text = str(message.text or "").strip()
    oauth_paste = match_oauth_callback(text)
    if oauth_paste:
        core.bot.reply_to(message, complete_oauth_from_paste(*oauth_paste), parse_mode="HTML")
        return
    run_chat_turn(message, message.chat.id, text, quoted=quoted_of(message))


# ── confirm cards Oracle asks for ────────────────────────────────────────────

def _confirm_keyboard(token: str, confirm_label: str = "Confirm", cancel_label: str = "Cancel",
                      danger: bool = False):
    return ui.keyboard([[ui.button(ui.strip_emoji(confirm_label) or tr("Confirm"), f"confirm:{token}",
                                   style="danger" if danger else "success"),
                         ui.button(ui.strip_emoji(cancel_label) or tr("Cancel"), f"cancel:{token}")]])


def send_oracle_questions(chat_id, session_id: str, streamed_signals: list, streamed_questions: list) -> None:
    """Confirm cards Oracle asked for during the turn."""
    for question in streamed_questions:
        if str(question.get("question_id") or "").startswith("ask_"):
            assistant_questions.send(chat_id, session_id, question)   # the assistant itself asks (v3 A)
            continue
        if not question.get("id") and question.get("question_id"):
            _send_module_question(chat_id, session_id, question)
            continue
        token = str(question.get("id") or "").strip()
        if not token:
            continue
        options = question.get("options") if isinstance(question.get("options"), list) else []
        confirm_label = str(options[0]).strip() if len(options) >= 1 and str(options[0]).strip() else tr("Confirm")
        cancel_label = str(options[1]).strip() if len(options) >= 2 and str(options[1]).strip() else tr("Cancel")
        signal_match = next((sig for sig in streamed_signals
                             if str(sig.get("event") or "") == "action.approval.required"
                             and str((sig.get("data") or {}).get("approval_token") or "") == token), {})
        trace_id = str(signal_match.get("trace_id") or question.get("trace_id") or "").strip()
        store.put_pending(token, {"action": "oracle_high_impact_approval", "chat_id": str(chat_id),
                                  "trace_id": trace_id or None})
        header = ui.strip_emoji(question.get("header") or tr("Confirm?"))
        prompt = str(question.get("prompt") or "").strip()
        core.bot.send_message(chat_id, ui.card(header, [escape(prompt)] if prompt else [], tone="warning"),
                              parse_mode="HTML", reply_markup=_confirm_keyboard(token, confirm_label, cancel_label))


def _send_module_question(chat_id, session_id: str, question: dict) -> None:
    """A confirm card a module asked for in this chat (e.g. a settings proposal): two buttons; the answer goes back
    to Oracle, which routes the module's action."""
    options = [o for o in (question.get("options") or []) if isinstance(o, dict) and o.get("value")]
    if len(options) < 2:
        options = [{"label": tr("Yes"), "value": "yes"}, {"label": tr("No"), "value": "no"}]
    token = uuid.uuid4().hex[:16]
    labels = [ui.strip_emoji(options[0].get("label") or tr("Yes")), ui.strip_emoji(options[1].get("label") or tr("No"))]
    store.put_pending(token, {"action": "oracle_question", "chat_id": str(chat_id), "session_id": session_id,
                              "question_id": str(question.get("question_id")), "confirm": str(options[0]["value"]),
                              "cancel": str(options[1]["value"]), "labels": labels})
    header = ui.strip_emoji(question.get("header") or tr("Confirm?"))
    lines = [escape(str(question["prompt"]))] if question.get("prompt") else []
    core.bot.send_message(chat_id, ui.card(header, lines), parse_mode="HTML",
                          reply_markup=_confirm_keyboard(token, labels[0], labels[1]))


def _done(call, line: str, note: str) -> None:
    original = call.message.html_text or escape(call.message.text or "")
    try:
        core.bot.edit_message_text(f"{original}\n{line}", chat_id=call.message.chat.id,
                                   message_id=call.message.message_id, parse_mode="HTML")
    except Exception:  # noqa: BLE001
        pass
    try:
        core.bot.answer_callback_query(call.id, note)
    except Exception:  # noqa: BLE001
        pass


def handle_confirmation(call) -> None:
    """``confirm:<token>`` / ``cancel:<token>`` (also ``confirm_cmd``/``cancel_cmd`` on older messages)."""
    action, _, token = str(call.data or "").partition(":")
    cancel = action in ("cancel", "cancel_cmd")
    payload = store.pop_pending(token)
    if not payload:
        try:
            core.bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
        core.bot.answer_callback_query(call.id, tr("This request is already closed"))
        return
    if payload.get("action") == "oracle_question":
        answer = payload["cancel"] if cancel else payload["confirm"]
        label = payload["labels"][1] if cancel else payload["labels"][0]
        status, result = core.oracle_post("api/chat/question-answer", {
            "session_id": payload["session_id"], "question_id": payload["question_id"], "answer": answer,
            "client": "telegram"}, timeout=20)
        ok = 0 < status < 400 and (result.get("action") or {}).get("ok", True)
        if not ok:
            logger.warning("[🔄] event=oracle_question_answer_failed question_id=%s status=%s",
                           payload["question_id"], status)
            store.put_pending(token, payload)
            core.bot.answer_callback_query(call.id, tr("Failed, try again"))
            return
        _done(call, f"<i>{escape(label)}</i>", label)
        return
    if payload.get("action") == "oracle_high_impact_approval":
        status, result = core.oracle_post("api/actions/approval/respond", {
            "approval_token": token, "approve": not cancel, "actor": str(call.from_user.id),
            "client_instructions": core.build_client_instructions_for_chat(str(call.message.chat.id))},
            timeout=35, trace_id=payload.get("trace_id"))
        if status == 404:
            _done(call, tr("<i>Expired</i>"), tr("Expired"))
            return
        if not 0 < status < 400:
            logger.warning("event=oracle_action_approval_failed status=%s", status)
            store.put_pending(token, payload)
            core.bot.answer_callback_query(call.id, tr("Failed, try again"))
            return
        if cancel or str(result.get("status") or "") == "canceled":
            _done(call, tr("<i>Cancelled</i>"), tr("Cancelled"))
            return
        text = str((result.get("result") or {}).get("text") or "").strip() if isinstance(result.get("result"),
                                                                                       dict) else ""
        _done(call, tr("🟢 <i>Done</i>"), tr("Done"))
        if text:
            core.send_user_message(call.message.chat.id, core.format_for_telegram(text))
        return
    core.bot.answer_callback_query(call.id, tr("Done"))


# ── files, voice notes ───────────────────────────────────────────────────────

_PHOTO_MIME = "image/jpeg"
ACCEPTED_MIMES = {
    "image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif", "image/bmp",
    "image/tiff", "application/pdf",
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/ogg", "audio/vorbis", "audio/flac", "audio/aac",
    "audio/x-aac", "audio/m4a", "audio/mp4",
    "video/mp4", "video/mpeg", "video/webm", "video/ogg", "video/quicktime", "video/x-msvideo",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/msword",
    "application/vnd.oasis.opendocument.text", "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/plain", "text/csv", "text/markdown", "text/html", "application/json", "application/xml", "text/xml",
    "application/x-yaml", "application/yaml",
}
# A file with no caption: hidden request for the model (English); the answer follows the owner's language.
_DEFAULT_MSG = {"audio": "Transcribe and summarise this audio.", "voice": "Transcribe this voice message.",
                "video": "Transcribe and summarise this video.", "video_note": "Transcribe this video message."}


def _default_request(content_type: str) -> str:
    from hestia_common import i18n, identity
    return (_DEFAULT_MSG.get(content_type, "Analyse this file.")
            + f" Answer in {identity.LANGUAGES.get(i18n.current(), 'English')}.")


def _download_telegram_file(file_id: str) -> bytes:
    info = core.bot.get_file(file_id)
    return core.bot.download_file(info.file_path)


def handle_file_message(message) -> None:
    if not is_authorized(message):
        return
    if message.content_type in ("voice", "video_note") and handle_voice_note(message):
        return
    handle_file_as_document(message)


def handle_voice_note(message) -> bool:
    """A voice note is a chat message (voice SPEC §7.1): transcribe, show what was understood, then the
    normal chat turn. False = could not listen: the caller falls back to the document path ``[🔄]``."""
    chat_id = message.chat.id
    if message.content_type == "voice":
        file_id = message.voice.file_id
        mime_type = (message.voice.mime_type or "audio/ogg").split(";")[0].strip().lower()
    else:
        file_id, mime_type = message.video_note.file_id, "video/mp4"
    status_msg = core.bot.reply_to(message, "<i>" + tr("Listening…") + "</i>", parse_mode="HTML")
    try:
        core.bot.send_chat_action(chat_id, "typing")
        audio = _download_telegram_file(file_id)
        text = voice_service.transcribe_note(message, audio, mime_type, core.get_session(chat_id))
    except Exception as exc:
        logger.warning("[🔄] event=voice_note_failed chat_id=%s error=%s fallback=document_path", chat_id, exc)
        text = None
    if not text:
        logger.warning("[🔄] event=voice_note_not_heard chat_id=%s fallback=document_path", chat_id)
        try:
            core.bot.delete_message(chat_id, status_msg.message_id)
        except Exception:  # noqa: BLE001
            pass
        return False
    core.bot.edit_message_text(voice_service.heard_html(text), chat_id=chat_id, message_id=status_msg.message_id,
                               parse_mode="HTML")
    from telegram_bot import actions
    if actions.on_text(chat_id, text):      # a spoken answer to an open action
        return True
    run_chat_turn(message, chat_id, text, spoken=True, quoted=quoted_of(message))
    return True


def _file_info(message) -> tuple[str, str, str | None] | None:
    ct = message.content_type
    if ct == "photo":
        return message.photo[-1].file_id, _PHOTO_MIME, "photo.jpg"
    obj = getattr(message, ct, None)
    if obj is None:
        return None
    default = {"audio": "audio/mpeg", "voice": "audio/ogg", "video": "video/mp4", "video_note": "video/mp4",
               "document": "application/octet-stream"}.get(ct, "application/octet-stream")
    mime = (getattr(obj, "mime_type", None) or default).split(";")[0].strip().lower()
    name = getattr(obj, "file_name", None) or (f"{ct}.{mime.split('/')[-1]}" if ct != "document" else None)
    return obj.file_id, mime, name


def handle_file_as_document(message) -> None:
    """A document or photo goes to the assistant with its caption as the instruction."""
    chat_id = message.chat.id
    session_id = core.get_session(chat_id)
    info = _file_info(message)
    if not info:
        core.bot.reply_to(message, ui.error(tr("I don't read this file type"), ""), parse_mode="HTML")
        return
    file_id, mime_type, filename = info
    is_text_like = mime_type.startswith("text/") or mime_type in (
        "application/json", "application/xml", "application/yaml", "application/x-yaml")
    if mime_type not in ACCEPTED_MIMES and not is_text_like:
        core.bot.reply_to(message, ui.error(tr("I don't read this format"),
                                            tr("Send me photos, PDFs, audio, video, Word or LibreOffice documents, Excel sheets, text, JSON or CSV.")), parse_mode="HTML")
        return
    user_text = (message.caption or "").strip() or _default_request(message.content_type)
    status_msg = core.bot.reply_to(message, tr("<i>Reading the file…</i>"), parse_mode="HTML")
    stop_typing = _typing(chat_id)
    accepted = False
    signals: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    try:
        file_bytes = _download_telegram_file(file_id)
        renderer = ReplyRenderer(chat_id, status_msg.message_id, core.get_session_settings(str(chat_id)))
        with requests.post(
            core.resolve_oracle_document_url(),
            data={"message": user_text, "session_id": session_id, "notify_target": str(chat_id),
                  "client_instructions": core.build_client_instructions_for_chat(str(chat_id)), "client": "telegram",
                  **({"filename": filename} if filename else {})},
            files={"file": (filename or f"attachment.{mime_type.split('/')[-1]}", file_bytes, mime_type)},
            stream=True,
            timeout=(10, float(core.settings.get(core.tg_settings.ORACLE_STREAM_TIMEOUT))),
        ) as res:
            res.raise_for_status()
            accepted = True
            consume_oracle_stream(res, renderer, signals, questions)
        renderer.finish()
        voice_service.after_reply(chat_id, renderer, spoken=False)
        send_oracle_questions(chat_id, session_id, signals, questions)
    except Exception as error:
        down = isinstance(error, (requests.ConnectionError, requests.Timeout)) or (
            isinstance(error, requests.HTTPError) and getattr(error.response, "status_code", 0) in _DOWN_STATUSES)
        if down and not accepted:
            # Files are not queued (large, read in the same turn): SPEC oracle-offline §3.
            core.bot.edit_message_text(tr(chat_queue.FILE_OFFLINE_TEXT), chat_id=chat_id,
                                       message_id=status_msg.message_id, parse_mode="HTML")
            return
        logger.warning("event=document_turn_failed chat_id=%s error=%s", chat_id, error)
        core.bot.edit_message_text(ui.error(tr("I couldn't read the file"), "Try again shortly."),
                                   chat_id=chat_id, message_id=status_msg.message_id, parse_mode="HTML")
    finally:
        stop_typing.set()


# ── vote ─────────────────────────────────────────────────────────────────────

def handle_feedback_callback(call) -> None:
    """👍/👎 on the answer row: saved, then the two vote buttons go away («Listen» stays)."""
    parts = str(call.data or "").split(":", 2)
    label = parts[1] if len(parts) > 1 else ""
    if label not in ("good", "bad"):
        core.bot.answer_callback_query(call.id)
        return
    session_id = core.get_session(str(call.message.chat.id))
    ok = core.submit_feedback_to_archive(session_id=session_id, interaction_id=parts[2] if len(parts) > 2 else "",
                                         quality_label="good" if label == "good" else "poor",
                                         quality_score=4 if label == "good" else 2, tags=["telegram_inline"])
    if not ok:
        logger.warning("event=feedback_submit_failed session_id=%s label=%s", session_id, label)
    try:
        core.bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id,
                                           reply_markup=voice_service.listen_keyboard(False))
    except Exception:  # noqa: BLE001
        pass
    core.bot.answer_callback_query(call.id, tr("Thanks") if ok else tr("Not saved, try again"))
