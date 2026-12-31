"""Running an action (docs/work/2026-10-23-telegram-from-scratch §5.5): ask what the tool needs, in words and with buttons,
confirm when it writes, run it, show the result in the same message.

One flow per chat, persisted in ``store`` (survives a restart). Callback data:
``t:<tool id>[:<values id>]`` start an action (values preset by a result button) · ``f:v:<n>`` pick button n ·
``f:p:<page>`` other choices · ``f:done`` the ticked choices are all · ``f:skip`` · ``f:back`` · ``f:cancel`` · ``f:ok`` confirm · ``f:more`` optional details · ``f:edit`` change the
options of the last result · ``f:retry`` · ``f:quit`` / ``f:stay`` (a sentence written in the middle of a flow).
"""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from typing import Any

from telegram_bot import catalog, core, inputs, store, ui, usage
from telegram_bot.menu import model, pickers
from telegram_bot.render import Rendered, render
from hestia_common import failures
from hestia_common import i18n
from hestia_common.display import localized
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.i18n import word_set

logger = logging.getLogger("hestia_telegram.actions")

_DELETE = re.compile(r"(delete|remove)", re.I)   # tool names (English)
_ENGLISH = re.compile(r"\b(the|is|are|must|not|needs?|required|invalid|with|unknown|missing|cannot)\b", re.I)
_TECH = re.compile(r"(error|exception|traceback|http|\{|\[|=|_id\b|errno|refused|timeout)", re.I)


# ── helpers ──────────────────────────────────────────────────────────────────

def _menu() -> model.Menu:
    return model.current()


def _title(menu: model.Menu, tool: catalog.Tool) -> str:
    return menu.labels.get(tool.name) or ui.label(tool.title, 40)


def _area(menu: model.Menu, tool: catalog.Tool):
    return menu.area_of(tool.name)


CHOICES_PAGE = 12     # choices per page of a question


def _fields(tool: catalog.Tool, values: dict | None = None) -> dict[str, inputs.Field]:
    return {f.name: f for f in inputs.fields(tool, values)}


def _nested(values: dict) -> dict:
    """The pieces of an object (``updates.title``) back inside it, as the tool wants them."""
    out: dict = {}
    for name, value in values.items():
        head, dot, piece = name.partition(".")
        if dot:
            out.setdefault(head, {})[piece] = value
        else:
            out[name] = value
    return out


NOW = "_now"      # preset of a button that runs at once: «same» = its answer takes the place of the card, «new» = a new message


def values_id(args: dict) -> str:
    """Short id of preset values (result buttons carry them)."""
    return store.sid("args:" + json.dumps(args, sort_keys=True, ensure_ascii=False))


def _values_of(short: str) -> dict:
    raw = store.resolve(short) or ""
    if raw.startswith("args:"):
        try:
            value = json.loads(raw[5:])
            return value if isinstance(value, dict) else {}
        except ValueError:
            return {}
    return {}


def tool_button(menu: model.Menu, name: str, *, args: dict | None = None, text: str = "", style: str = "",
                limit: int = ui.LABEL_MAX):
    data = f"t:{store.sid(name)}" + (f":{values_id(args)}" if args else "")
    return ui.button(text or menu.label(name), data, style=style, limit=limit)


def _answer(call, text: str = "") -> None:
    try:
        core.bot.answer_callback_query(call.id, text[:190] if text else None)
    except Exception:  # noqa: BLE001
        pass


def _human_problem(payload: Any) -> str:
    """A module's error detail only when it is already a sentence for a person."""
    detail = payload.get("detail") or payload.get("message") or payload.get("error") \
        if isinstance(payload, dict) else payload
    if isinstance(detail, dict):
        detail = detail.get("error") or detail.get("message") or detail.get("detail")
    raw = str(detail or "").strip()
    text = tr(raw)
    if text == raw and i18n.current() != i18n.SOURCE and _ENGLISH.search(raw):   # written for the model
        logger.info("event=telegram_problem_not_for_people detail=%s", raw[:200])
        return failures.say("broken")
    if 6 <= len(text) <= 140 and not _TECH.search(text):
        return text if text.endswith(".") else text + "."
    return ui.reason(payload) if isinstance(payload, dict) and payload.get("problem") else failures.say("broken")


# ── start ────────────────────────────────────────────────────────────────────

def start(chat_id, name: str, message_id: int | None = None, preset: dict | None = None,
          extra: bool = False) -> None:
    """Begin an action: preset values are kept, missing required ones are asked one at a time."""
    tool = catalog.get(name)
    if not tool:
        from telegram_bot import nav
        nav.place(chat_id, ui.card(tr("Action not available"), [ui.note(tr("This action is gone. Here are the areas."))]),
                  None, message_id)
        nav.show_areas(chat_id)
        return
    fields = _fields(tool)
    values = {k: v for k, v in (preset or {}).items() if v not in (None, "")}
    now = values.pop(NOW, "")            # a button that already says all: no second question
    if now == "new":
        message_id = None
    asked = pickers.ASK.get(tool.name, ())
    skip = {*values, *pickers.filled_by_choice(tool, fields)}
    queue = [f.name for f in fields.values() if (f.required or f.name in asked) and f.name not in skip]
    if extra:
        queue += [f.name for f in fields.values() if not f.required and f.name not in skip and f.name not in queue]
    flow = {"kind": "action", "id": uuid.uuid4().hex[:12], "tool": tool.name, "values": values, "queue": queue, "pos": 0,
            "mode": "ask", "message_id": message_id, "extra": extra, "asked": [],
            "now": bool(now)}
    store.count_use(tool.name)
    usage.tap(tool.name)
    _advance(chat_id, flow)


def _advance(chat_id, flow: dict) -> None:
    tool = catalog.get(flow["tool"])
    if not tool:
        store.clear_flow(chat_id)
        return
    fields = _fields(tool, flow["values"])
    # a choice can open new questions (the fields of the chosen template, the scores of an area)
    asked = pickers.ASK.get(tool.name, ())
    flow["queue"] += [n for n, f in fields.items() if n not in flow["queue"] and n not in flow["values"] and "." in n
                      and (f.required or n.split(".")[0] in asked or n.startswith("values."))]
    while flow["pos"] < len(flow["queue"]) and flow["queue"][flow["pos"]] in flow["values"]:
        flow["pos"] += 1
    if flow["pos"] < len(flow["queue"]):
        name = flow["queue"][flow["pos"]]
        if name in fields:
            flow["mode"] = "ask"
            _ask(chat_id, flow, tool, fields[name])
            return
        flow["pos"] += 1
        return _advance(chat_id, flow)
    if tool.writes and not (flow.get("now") and not tool.destructive):
        flow["mode"] = "confirm"
        _confirm(chat_id, flow, tool, fields)
        return
    _run(chat_id, flow, tool)


# ── asking ───────────────────────────────────────────────────────────────────

def _human_part(value: Any) -> str:
    """One piece of a choice's label: dates in words, amounts with the comma."""
    if isinstance(value, dict):
        return ", ".join(str(x) for x in value.values() if str(x).strip())
    text = str(value if value is not None else "").strip()
    if re.match(r"\d{4}-\d{2}-\d{2}", text):
        return inputs.human_datetime(text)
    if isinstance(value, float):
        return localized(f"{value:.2f}")
    return tr(text) if text else ""


def _live_choices(chat_id, tool: catalog.Tool, f: inputs.Field, words: str = "",
                  chosen: dict | None = None) -> tuple[pickers.Source | None, bool, list[tuple[str, str, dict]]]:
    """The owner's real things for this value: ``(source, reachable, [(label, value, other arguments it fills)])``."""
    src = pickers.source(tool, f.name)
    picker = tool.arg_picker or {}
    declared = picker.get("source") if isinstance(picker.get("source"), dict) else {}
    if str(picker.get("arg") or "") == f.name and declared.get("service"):
        src = pickers.Source(service=str(declared["service"]), path=str(declared.get("path") or ""), at="",
                             value=(str(picker.get("value_field") or f.name),),
                             label=tuple(str(x) for x in picker.get("label_fields") or []))
    if not src:
        return None, True, []
    ok, rows = pickers.load(src, chat_id, words)
    out: list[tuple[str, str, dict]] = []
    seen: set[str] = {str((chosen or {}).get(src.other_than) or "")} - {""}
    for row in rows:
        value = pickers.first(row, src.value)
        if not value or value in seen:
            continue
        seen.add(value)
        parts = [p for name in src.label if (p := _human_part(row.get(name)))]
        out.append((" · ".join(parts[:2]) or tr("Item {0}", len(out) + 1), value,
                    {arg: row[key] for arg, key in src.fill.items() if row.get(key)}))
    return src, ok, out


def _ask(chat_id, flow: dict, tool: catalog.Tool, f: inputs.Field, problem: str = "") -> None:
    menu = _menu()
    area = _area(menu, tool)
    total = len(flow["queue"])
    time_step = f.kind == "datetime" and bool(flow.get("date_part"))
    lines: list[str] = []
    src, reachable, live = (None, True, []) if time_step else _live_choices(chat_id, tool, f, str(flow.get("find") or ""),
                                                                                   flow["values"])
    if src and not live and not flow.get("find") and not problem and (reachable or not src.typed):
        # Nothing of theirs to name yet (no workout plan, no deadline): writing a name could only end in «not found».
        if f.required:
            return _nothing_to_choose(chat_id, flow, tool, reachable)
        if reachable and not src.search:
            flow["empty"] = [*flow.get("empty", []), f.name]       # «Back» goes past it too
            flow["pos"] += 1
            return _advance(chat_id, flow)
    question = f.label + ("?" if f.kind in ("bool",) else "")
    if time_step:
        question = tr("{0}: at what time?", f.label)
    lines.append(f"<b>{ui.esc(question)}</b>")
    if f.help and not time_step:
        lines.append(ui.esc(f.help))
    if f.kind == "file":
        lines.append(ui.note(tr("Send me a voice message here in the chat.") if f.media.startswith("audio")
                             else tr("Send me the photo or the file here in the chat.")))
    elif src and src.search:
        lines.append(ui.note(tr("Write a word to search, or choose one.") if live else tr("Nothing with these words: write others.")))
    elif live and not problem:
        lines.append(ui.note(tr("Tick the ones you want, then «Done».") if f.kind == "list"
                             else tr("Choose one or write its name.") if src and src.typed else tr("Choose one.")))
    elif f.placeholder and not time_step:
        lines.append(ui.note(tr("E.g. {0}", f.placeholder)))
    elif f.kind == "datetime" and not time_step:
        lines.append(ui.note(tr("Choose the day or write «tomorrow 18:30».")))
    if problem:
        lines.append(f"{ui.tone_dot('warning')} {ui.esc(problem)}")
    subtitle = tr("Step {0} of {1}", flow['pos'] + 1, total) if total > 1 else ""

    if time_step:
        choices = inputs.time_values()
    else:
        choices = [(label, value) for label, value, _ in live] or inputs.quick_values(f)
    picked = [str(v) for v in flow.get("picked") or []]
    current = flow["values"].get(f.name)
    pages = max(1, -(-len(choices) // CHOICES_PAGE))
    page = min(max(int(flow.get("page") or 0), 0), pages - 1)
    first = page * CHOICES_PAGE
    buttons = []
    for i, (label, value) in enumerate(choices[first:first + CHOICES_PAGE], start=first):
        on = str(value) in picked or current is not None and str(current) == str(value)
        buttons.append(ui.button(f"• {label}" if on else label, f"f:v:{i}", limit=32))
    flow["choices"] = [v for _, v in choices]
    flow["names"] = {str(v): label for label, v in choices} if live else {}
    flow["fills"] = {v: fill for _, v, fill in live if fill}
    shown_labels = [lbl for lbl, _ in choices[first:first + CHOICES_PAGE]]
    per_row = 3 if all(len(lbl) <= 10 for lbl in shown_labels) else 1 if any(len(lbl) > 22 for lbl in shown_labels) else 2
    rows = ui.grid(buttons, per_row=per_row)
    if pages > 1:
        rows.append([ui.button("‹", f"f:p:{(page - 1) % pages}"), ui.button(f"{page + 1}/{pages}", f"f:p:{page}"),
                     ui.button("›", f"f:p:{(page + 1) % pages}")])
    if f.kind == "list" and picked:
        rows.append([ui.button(tr("Done"), "f:done", style="success")])
    nav_row = [ui.button(tr(ui.BACK), "f:back")]
    if not f.required:
        nav_row.append(ui.button(ui.SKIP, "f:skip"))
    nav_row.append(ui.button(ui.CANCEL, "f:cancel"))
    rows.append(nav_row)
    html = ui.card(_title(menu, tool), lines, subtitle=subtitle, marker=area.emoji if area else "",
                   crumbs=[area.label] if area else [])
    from telegram_bot import nav
    flow["message_id"] = nav.place(chat_id, html, ui.keyboard(rows), flow.get("message_id"))
    store.set_flow(chat_id, flow)


def _nothing_to_choose(chat_id, flow: dict, tool: catalog.Tool, reachable: bool) -> None:
    """The value can only be one of the owner's things and there is none (or the list doesn't answer)."""
    from telegram_bot import nav
    menu = _menu()
    area = _area(menu, tool)
    store.clear_flow(chat_id)
    text = tr("There is nothing to choose from yet.") if reachable else tr("I cannot read the list. {0}", ui.reason())
    rows = [[ui.button(f"‹ {area.title}", f"n:a:{area.key}")]] if area else []
    nav.place(chat_id, ui.card(_title(menu, tool), [ui.note(text)], marker=area.emoji if area else "",
                               crumbs=[area.label] if area else []), ui.keyboard(rows), flow.get("message_id"), live=False)


def _start_of(values: dict, f: inputs.Field) -> str:
    """The start already chosen, when ``f`` is the end of the same period («end_at» of «start_at»)."""
    if f.kind != "datetime" or "end" not in f.name:
        return ""
    other = values.get(f.name.replace("end", "start"))
    return str(other) if other and f.name.replace("end", "start") != f.name else ""


def _set_value(chat_id, flow: dict, f: inputs.Field, value: Any, problem: str = "") -> None:
    tool = catalog.get(flow["tool"])
    if f.kind == "datetime":
        if flow.get("date_part"):
            value = f"{flow.pop('date_part')}T{value}:00"
        elif problem == "time":
            flow["date_part"] = str(value)[:10]
            _ask(chat_id, flow, tool, f)
            return
    start = _start_of(flow["values"], f)
    if start and str(value) <= start:
        _ask(chat_id, flow, tool, f, tr("The end must be after the start ({0}).", inputs.human_datetime(start)))
        return
    flow["values"][f.name] = value
    flow.pop("find", None)
    names, fills = flow.pop("names", None) or {}, flow.pop("fills", None) or {}
    chosen = [str(v) for v in value] if isinstance(value, list) else [str(value)]
    if any(v in names for v in chosen):
        flow.setdefault("shown", {})[f.name] = ", ".join(names.get(v, v) for v in chosen)
    if not isinstance(value, list):
        flow["values"].update(fills.get(value) or {})
    flow.pop("picked", None)
    flow.pop("page", None)
    flow["asked"] = [*flow.get("asked", []), f.name]
    flow["pos"] += 1
    _advance(chat_id, flow)


def _current_field(flow: dict) -> tuple[catalog.Tool | None, inputs.Field | None]:
    tool = catalog.get(flow.get("tool", ""))
    if not tool or flow.get("mode") != "ask" or flow["pos"] >= len(flow["queue"]):
        return tool, None
    return tool, _fields(tool, flow["values"]).get(flow["queue"][flow["pos"]])


# ── confirm, run, result ─────────────────────────────────────────────────────

def _summary(fields: dict[str, inputs.Field], values: dict, names: dict | None = None) -> list[str]:
    lines = []
    for name, value in values.items():
        f = fields.get(name)
        if not f:        # filled by a choice or by a button for the module only: nothing to read
            continue
        label = f.label
        shown = (names or {}).get(name) or inputs.shown_value(f, value)
        lines.append(f"{ui.esc(label)}: {ui.esc(shown[:200])}")
    return lines


def _confirm(chat_id, flow: dict, tool: catalog.Tool, fields: dict[str, inputs.Field]) -> None:
    menu = _menu()
    area = _area(menu, tool)
    title = _title(menu, tool)
    lines = _summary(fields, flow["values"], flow.get("shown")) or [ui.note(tr("Nothing to add."))]
    if tool.destructive:
        ok_label = tr("Delete") if _DELETE.search(tool.name + " " + tool.title) else title
        ok_button = ui.button(ok_label, "f:ok", style="danger")
        lines.append(ui.note(tr("It can't be undone.")))
    else:
        ok_button = ui.button(ui.CONFIRM, "f:ok", style="success")
    rows = [[ok_button, ui.button(ui.CANCEL, "f:cancel")]]
    optional = [n for n, f in fields.items() if not f.required and n not in flow["values"]]
    if optional and not flow.get("extra"):
        rows.append([ui.button(tr("More details"), "f:more")])
    if flow["queue"]:
        rows.append([ui.button(tr(ui.BACK), "f:back")])
    html = ui.card(title, lines, subtitle=tr("Confirm?"), marker=area.emoji if area else "",
                   crumbs=[area.label] if area else [])
    from telegram_bot import nav
    flow["message_id"] = nav.place(chat_id, html, ui.keyboard(rows), flow.get("message_id"))
    store.set_flow(chat_id, flow)


def _run(chat_id, flow: dict, tool: catalog.Tool) -> None:
    from telegram_bot import nav
    menu = _menu()
    area = _area(menu, tool)
    title = _title(menu, tool)
    marker = area.emoji if area else ""
    # From here the action is no longer waiting: a second tap on «Confirm» (or a second «yes») finds nothing to run.
    if not store.take_flow(chat_id, flow):
        logger.info("event=telegram_action_already_running action=%s", tool.name)
        return
    if flow.get("message_id"):
        nav.place(chat_id, ui.card(title, [ui.note(tr("One moment…"))], marker=marker), None, flow["message_id"])
    try:
        core.bot.send_chat_action(chat_id, "typing")
    except Exception:  # noqa: BLE001
        pass
    ok, payload = catalog.run(tool, chat_id, _nested(flow["values"]), timeout=45)
    logger.info("event=telegram_action_run action=%s ok=%s values=%d", tool.name, ok, len(flow["values"]))
    rows: list = []
    if not ok:
        html = ui.error(tr("I couldn't do it: {0}", title), _human_problem(payload))
        rows.append([ui.button(tr("Try again"), "f:retry")])
    else:
        try:
            result = payload if isinstance(payload, Rendered) else render(payload, title, marker, tool.name, tool.writes)
        except Exception as exc:  # noqa: BLE001 — it was done: a card that can't be drawn must not hide that
            logger.warning("[🔄] event=telegram_result_not_drawn action=%s error=%s", tool.name, exc)
            result = render("", title, marker, wrote=tool.writes)
        refused = isinstance(payload, dict) and isinstance(payload.get("error"), str) and not payload.get("display")
        html = result.html
        acts = [a for a in result.actions if catalog.get(a.tool)]
        rows += ui.grid([tool_button(menu, a.tool, args=a.args, text=a.label, style=a.style) for a in acts])
        rows += [list(r) for r in result.rows]
        if not tool.writes and any(not f.required for f in inputs.fields(tool)):
            rows.append([ui.button(tr("Change"), "f:edit")])
        if result.image or result.images or result.document or result.files:
            _media(chat_id, result)
    back = []
    if area:
        back.append(ui.button(f"‹ {area.title}", f"n:a:{area.key}"))
    if ok and tool.writes:
        back.append(ui.button(tr("Try again") if refused else tr("Again"), f"t:{store.sid(tool.name)}"))
    rows.append(back)
    flow["message_id"] = nav.place(chat_id, html, ui.keyboard(rows), flow.get("message_id"), live=False,
                                   preview=ok and html.count("<a href") == 1)
    if (store.get_flow(chat_id) or {}).get("id") == flow.get("id"):      # else another action was opened meanwhile: it stays
        store.set_flow(chat_id, {**flow, "mode": "done"})


def _media(chat_id, result: Rendered) -> None:
    """Images of a result as photo / album, a file as a document (under the card)."""
    try:
        photos = [result.image] if result.image else []
        photos += [i for i in result.images if i not in photos]
        if len(photos) == 1:
            core.bot.send_photo(chat_id, photos[0])
        elif photos:
            from telebot.types import InputMediaPhoto
            core.bot.send_media_group(chat_id, [InputMediaPhoto(p) for p in photos[:10]])
        if result.document:
            name, data = result.document
            core.bot.send_document(chat_id, (name, data))
    except Exception as exc:  # noqa: BLE001 — the card is already there
        logger.info("event=telegram_result_media_failed error=%s", exc)
    send_files(chat_id, result.files)


def send_files(chat_id, files: list) -> None:
    """Archive blobs ``{blob_id, name, mime}`` as photos or documents under the message already sent."""
    for f in [f for f in files if isinstance(f, dict) and f.get("blob_id")][:10]:
        try:
            ok, blob = catalog.route("archive", f"api/blobs/{f['blob_id']}/base64", timeout=30)
            if not ok or not isinstance(blob, dict) or not blob.get("data_b64"):
                logger.info("[🔄] event=telegram_result_file_missing fallback=card_only")
                continue
            data = base64.b64decode(blob["data_b64"])
            if str(f.get("mime") or blob.get("mime") or "").startswith("image/"):
                core.bot.send_photo(chat_id, data)
            else:
                core.bot.send_document(chat_id, (str(f.get("name") or "file"), data))
        except Exception as exc:  # noqa: BLE001 — the message is already there
            logger.info("event=telegram_result_media_failed error=%s", exc)


# ── typed input ──────────────────────────────────────────────────────────────

def pending(chat_id) -> dict | None:
    flow = store.get_flow(chat_id)
    return flow if flow and flow.get("kind") == "action" and flow.get("mode") in ("ask", "confirm") else None


def on_text(chat_id, text: str) -> bool:
    """A message while an action waits: it fills the current value. True when consumed."""
    flow = pending(chat_id)
    if not flow:
        return False
    tool, f = _current_field(flow)
    if not tool:
        store.clear_flow(chat_id)
        return False
    if flow["mode"] == "confirm":
        low = text.strip().casefold()
        if low in word_set("common.yes_word") | {tr("yes").casefold()}:
            _run(chat_id, flow, tool)
            return True
        if low in word_set("common.no") | {tr("no").casefold()}:
            cancel(chat_id)
            return True
        return _offer_quit(chat_id, flow, tool, text)
    if f is None:
        return False
    if flow.get("date_part") and f.kind == "datetime":
        t = inputs.parse_time(text)
        if not t:
            if _looks_like_chat(text):
                return _offer_quit(chat_id, flow, tool, text)
            _ask(chat_id, flow, tool, f, tr("I don't understand the time: try «18:30»."))
            return True
        _set_value(chat_id, flow, f, t)
        return True
    if f.kind == "file":
        if _looks_like_chat(text):
            return _offer_quit(chat_id, flow, tool, text)
        _ask(chat_id, flow, tool, f, tr("Waiting for a voice message.") if f.media.startswith("audio") else tr("Waiting for a photo or a file."))
        return True
    src = pickers.source(tool, f.name)
    if src and src.search:          # words to search with: the list is drawn again with what matches
        flow["find"], flow["page"] = text.strip()[:60], 0
        _ask(chat_id, flow, tool, f)
        return True
    ok, value, problem = inputs.parse(f, text)
    if not ok:
        if _looks_like_chat(text):
            return _offer_quit(chat_id, flow, tool, text)
        _ask(chat_id, flow, tool, f, problem)
        return True
    _set_value(chat_id, flow, f, value, problem)
    return True


def _looks_like_chat(text: str) -> bool:
    s = text.strip()
    return s.endswith("?") or len(s.split()) >= 5


def _offer_quit(chat_id, flow: dict, tool: catalog.Tool, text: str) -> bool:
    flow["pending_text"] = text[:3000]
    store.set_flow(chat_id, flow)
    title = _title(_menu(), tool)
    rows = [[ui.button(tr("Yes, leave"), "f:quit"), ui.button(tr("No, I go on"), "f:stay")]]
    core.bot.send_message(chat_id, ui.card(tr("Do you want to leave {0}?", title), [ui.note(tr("Your message goes to the chat."))]),
                          parse_mode="HTML", reply_markup=ui.keyboard(rows))
    return True


def on_file(chat_id, message) -> bool:
    """A photo or document while an action waits for a file."""
    flow = pending(chat_id)
    tool, f = _current_field(flow) if flow else (None, None)
    if not flow or not f or f.kind != "file":
        return False
    try:
        file_id, mime, name = _file_of(message)
        info = core.bot.get_file(file_id)
        data = core.bot.download_file(info.file_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("event=telegram_action_file_failed action=%s error=%s", flow["tool"], exc)
        _ask(chat_id, flow, tool, f, tr("I cannot read the file: send it to me again."))
        return True
    b64 = base64.b64encode(data).decode()
    if f.name == "blob_id":
        ok, saved = catalog.route("archive", "api/blobs", "POST", body={
            "owner_module": "chat", "content_type": mime, "data_base64": b64, "meta": {"filename": name}},
            timeout=60)
        if not ok or not isinstance(saved, dict) or not saved.get("blob_id"):
            _ask(chat_id, flow, tool, f, tr("The file was not saved. {0} Then send it to me again.", ui.reason(saved)))
            return True
        value: Any = saved["blob_id"]
    else:
        value = {"name": name, "mime": mime, "data_b64": b64}
    _set_value(chat_id, flow, f, value)
    return True


def _file_of(message) -> tuple[str, str, str]:
    if message.content_type == "photo":
        return message.photo[-1].file_id, "image/jpeg", "photo.jpg"
    if message.content_type == "voice":
        return message.voice.file_id, (message.voice.mime_type or "audio/ogg"), "voice_note.ogg"
    if message.content_type == "audio":
        return message.audio.file_id, (message.audio.mime_type or "audio/mpeg"), (message.audio.file_name or "audio")
    doc = message.document
    return doc.file_id, (doc.mime_type or "application/octet-stream"), (doc.file_name or "file")


# ── typed commands: /finance_add 12.50 lunch ────────────────────────────────

def from_command(chat_id, name: str, args_text: str) -> bool:
    tool = catalog.get(name)
    if not tool:
        return False
    fields = _fields(tool)
    preset: dict[str, Any] = {}
    rest = []
    for token in re.findall(r'(\w+)=("[^"]*"|\S+)|(\S+)', args_text or ""):
        key, raw, word = token
        if key:
            f = fields.get(key) or next((x for x in fields.values() if x.label.casefold() == key.casefold()), None)
            if f:
                ok, value, _ = inputs.parse(f, raw.strip('"'))
                if ok:
                    preset[f.name] = value
                    continue
        rest.append(word or f"{key}={raw}")
    free = " ".join(rest).strip()
    if free:
        first = next((f for f in fields.values() if f.required and f.name not in preset), None) or \
            next((f for f in fields.values() if f.kind == "text" and f.name not in preset), None)
        if first:
            ok, value, problem = inputs.parse(first, free)
            if ok and problem != "time":
                preset[first.name] = value
    start(chat_id, tool.name, preset=preset)
    return True


# ── buttons ──────────────────────────────────────────────────────────────────

def cancel(chat_id, message_id: int | None = None) -> None:
    flow = store.clear_flow(chat_id)
    tool = catalog.get(flow.get("tool", "")) if flow else None
    title = _title(_menu(), tool) if tool else tr("the action")
    mid = message_id or (flow or {}).get("message_id")
    from telegram_bot import nav
    area = _area(_menu(), tool) if tool else None
    rows = [[ui.button(f"‹ {area.title}", f"n:a:{area.key}")]] if area else []
    nav.place(chat_id, ui.note(tr("I let it go: {0}.", title)), ui.keyboard(rows), mid, live=False)


def handle_tool(call) -> None:
    """``t:<tool id>[:<values id>]``."""
    parts = str(call.data or "").split(":")
    name = store.resolve(parts[1]) if len(parts) > 1 else None
    _answer(call)
    chat_id, mid = call.message.chat.id, call.message.message_id
    if not name:
        from telegram_bot import nav
        nav.stale(chat_id, mid)
        return
    preset = _values_of(parts[2]) if len(parts) > 2 else {}
    start(chat_id, name, mid, preset)


def handle_flow(call) -> None:
    """``f:…`` buttons of the running action."""
    chat_id, mid = call.message.chat.id, call.message.message_id
    parts = str(call.data or "").split(":")
    op = parts[1] if len(parts) > 1 else ""
    flow = store.get_flow(chat_id)
    if not flow or flow.get("kind") != "action":
        _answer(call, tr("This action is already closed"))
        from telegram_bot import nav
        nav.stale(chat_id, mid)
        return
    tool = catalog.get(flow["tool"])
    if not tool:
        _answer(call)
        store.clear_flow(chat_id)
        return
    _answer(call)
    if op in ("quit", "stay"):
        try:
            core.bot.delete_message(chat_id, mid)
        except Exception:  # noqa: BLE001
            pass
        if op == "stay":
            return
        text = flow.get("pending_text") or ""
        cancel(chat_id)
        if text:
            from telegram_bot.services import chat_service
            chat_service.chat_from_text(chat_id, text)
        return
    if flow["mode"] == "running" or (op == "ok" and flow["mode"] == "done"):
        return                      # a second tap on «Confirm»: the first one is doing it, or has done it
    if flow.get("message_id") and int(flow["message_id"]) != int(mid):
        # The buttons of an older card: they must never confirm or change the action open now.
        logger.info("event=telegram_old_action_button op=%s", op)
        from telegram_bot import nav
        nav.drop_buttons(chat_id, mid)
        return
    flow["message_id"] = mid
    if op == "cancel":
        cancel(chat_id, mid)
    elif op == "v":
        _, f = _current_field(flow)
        choices = flow.get("choices") or []
        idx = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else -1
        if f is None or not 0 <= idx < len(choices):
            return _advance(chat_id, flow)
        value = choices[idx]
        if f.kind == "list":
            picked = [v for v in flow.get("picked") or []]
            flow["picked"] = [v for v in picked if v != value] if value in picked else [*picked, value]
            return _ask(chat_id, flow, tool, f)
        if f.kind == "bool":
            value = value == "true"
        elif f.kind in ("int", "number"):
            ok, value, _ = inputs.parse(f, str(value))
        elif f.kind == "datetime" and not flow.get("date_part"):
            flow["date_part"] = str(value)[:10]
            return _ask(chat_id, flow, tool, f)
        elif f.kind == "datetime":
            return _set_value(chat_id, flow, f, value)
        _set_value(chat_id, flow, f, value)
    elif op == "p" and flow["mode"] == "ask":
        _, f = _current_field(flow)
        flow["page"] = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        if f is None:
            return _advance(chat_id, flow)
        _ask(chat_id, flow, tool, f)
    elif op == "done" and flow.get("picked"):
        _, f = _current_field(flow)
        if f is None:
            return _advance(chat_id, flow)
        _set_value(chat_id, flow, f, flow["picked"])
    elif op == "skip":
        flow["pos"] += 1
        flow.pop("picked", None)
        flow.pop("page", None)
        flow.pop("find", None)
        flow.pop("date_part", None)
        _advance(chat_id, flow)
    elif op == "back":
        flow.pop("date_part", None)
        flow.pop("picked", None)
        flow.pop("page", None)
        flow.pop("find", None)
        before = len(flow["queue"]) if flow["mode"] == "confirm" else flow["pos"]
        asked = [i for i, n in enumerate(flow["queue"][:before]) if n not in flow.get("empty", [])]
        if asked:
            flow["pos"] = asked[-1]
            flow.pop("empty", None)
        else:
            store.clear_flow(chat_id)
            from telegram_bot import nav
            area = _area(_menu(), tool)
            return nav.area(chat_id, area.key, mid) if area else nav.show_areas(chat_id, mid)
        flow["values"].pop(flow["queue"][flow["pos"]], None)
        flow["mode"] = "ask"
        _advance(chat_id, flow)
    elif op == "ok" and flow["mode"] == "confirm":
        _run(chat_id, flow, tool)
    elif op == "more":
        fields = _fields(tool, flow["values"])
        flow["queue"] += [n for n, f in fields.items() if not f.required and n not in flow["values"]
                          and n not in flow["queue"]]
        flow["extra"] = True
        flow["mode"] = "ask"
        _advance(chat_id, flow)
    elif op == "edit":
        start(chat_id, tool.name, mid, {k: v for k, v in flow["values"].items()
                                        if k in {f.name for f in inputs.fields(tool) if f.required}}, extra=True)
    elif op == "retry":
        if tool.writes:
            flow["mode"] = "confirm"
            _confirm(chat_id, flow, tool, _fields(tool, flow["values"]))
        else:
            _run(chat_id, flow, tool)
    else:
        _advance(chat_id, flow)
