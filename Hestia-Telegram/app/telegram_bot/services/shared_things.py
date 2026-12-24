"""What the owner sends that is neither text nor a file: a position, a place, a contact, a sticker, a poll, a dice
(docs/work/2026-12-24-nothing-lost). Each one becomes a sentence of the owner and goes to the chat like a typed
message, so it always gets an answer; what cannot be read gets a line that says so."""
from hestia_common.i18n import t as tr  # the owner's language: the sentence is the owner's message

from telegram_bot import core

# Said in words and given to the assistant.
TOLD = ("location", "venue", "contact", "sticker", "poll", "dice")
# Sent by a person, with nothing inside that a bot can read.
UNREADABLE = ("story", "game", "paid_media", "invoice", "giveaway", "checklist")


def _field(thing, name: str) -> str:
    value = getattr(thing, name, None)
    return str(value).strip() if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""


def _point(location) -> str:
    return f"{float(location.latitude):.6f}, {float(location.longitude):.6f}"


def in_words(message) -> str:
    """The owner's sentence for the thing sent; empty when there is nothing to say about it."""
    kind = message.content_type
    thing = getattr(message, kind, None)
    if thing is None:
        return ""
    if kind == "location":
        return tr("This is a position on the map: {0} (latitude, longitude).", _point(thing))
    if kind == "venue":
        place = ", ".join(filter(None, (_field(thing, "title"), _field(thing, "address"))))
        return tr("This is a place: {0}. Position: {1} (latitude, longitude).", place, _point(thing.location))
    if kind == "contact":
        name = " ".join(filter(None, (_field(thing, "first_name"), _field(thing, "last_name"))))
        return tr("This is a contact: {0}, phone {1}.", name, _field(thing, "phone_number"))
    if kind == "sticker":
        return tr("I send you a sticker: {0}", _field(thing, "emoji") or _field(thing, "set_name") or tr("without a name"))
    if kind == "poll":
        options = "; ".join(filter(None, (_field(o, "text") for o in thing.options or [])))
        return tr("This is a poll: «{0}». Answers: {1}.", _field(thing, "question"), options)
    if kind == "dice":
        return tr("I threw {0} and {1} came out.", _field(thing, "emoji") or tr("a dice"), _field(thing, "value"))
    return ""


def handle(message) -> None:
    from telegram_bot.services import chat_service
    text = in_words(message)
    if not text:
        core.bot.reply_to(message, tr(core.UNREADABLE_TEXT))
        return
    chat_service.run_chat_turn(message, message.chat.id, text, quoted=chat_service.quoted_of(message))
