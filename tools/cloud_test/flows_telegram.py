"""Every Telegram button (area ``telegram`` of ``cloud_test.py flows``) against ``fake_telegram.py``.

Goes through the doors, the areas and all their actions like a thumb would, starts every action, answers its questions
with a plausible value, confirms (except the ones that would stop the bench) and reads the card that comes back. A step
fails when a message is refused by Telegram's rules, an action ends in an error card, a button leads nowhere or the
bot does not answer.
"""
from __future__ import annotations

import json
import os
import re
import time

TG = "http://localhost:18081/_test"
# On the bench no account is linked and the sample words name nothing real: these refusals are what the owner must read.
RIGHT_ANSWER = re.compile(r"Collegamenti|non (?:è )?collegat|non è ancora configurato|Collega Google|non è un branch|serve un numero|#tool ")
# Confirming these would restart, update or rewrite the bench itself, or start work outside it.
NOT_CONFIRMED = re.compile(r"restart|update_hestia|rollback|restore|forge|dev_|backup_(run|now)|webui_revoke|shutdown|adapter|train|reindex|"
                           # the bench never opens itself to the internet, never installs or imports anything
                           r"away_|fuori casa|installa|aggiorna hestia|importa|ripristin|versione precedente|scarica (un )?modell|collega un|scollega",
                           re.I)
ENGLISH = re.compile(r"\b(the|your|with|this|what|when|from|which|and|not found|error|failed|unknown|none|null|true|false|"
                     r"undefined)\b", re.I)
INTERNAL = re.compile(r"\b(alt\d?|pl)::|\{\"|\bNone\b|\bnull\b|Traceback|\bHTTP \d{3}|[a-z]+_[a-z]+_[a-z]+|\b[0-9a-f]{8}-[0-9a-f]{4}-")


class Phone:
    def __init__(self, http):
        self.http = http

    def _get(self, what: str):
        return self.http("GET", f"{TG}/{what}")[1]

    def messages(self) -> list[dict]:
        return self._get("chat")["messages"]

    def settle(self, since: int, timeout: float = 25) -> bool:
        """Wait until the bot did something after ``since`` and then stays quiet, without «one moment»."""
        end, last, quiet = time.time() + timeout, since, 0
        while time.time() < end:
            c = self._get("chat")
            busy = any("Un momento" in str(m.get("text")) for m in c["messages"][-2:])
            quiet = quiet + 1 if c["changes"] == last and last != since and not busy else 0
            if quiet >= 3:
                return True
            last = c["changes"]
            time.sleep(0.12)
        return False

    def changes(self) -> int:
        return self._get("chat")["changes"]

    def say(self, text: str, timeout: float = 25) -> dict:
        since = self.changes()
        self.http("POST", f"{TG}/text", {"text": text})
        self.settle(since, timeout)
        return self.last()

    def last(self) -> dict:
        mine = [m for m in self.messages() if not m.get("mine")]
        return mine[-1] if mine else {}

    def card(self) -> dict:
        """The last message with buttons (a result can send a photo after its card)."""
        return next((m for m in reversed(self.messages()) if not m.get("mine") and buttons(m)), {})

    def press(self, message: dict, data: str, timeout: float = 60) -> dict:
        since = self.changes()
        code, out = self.http("POST", f"{TG}/press", {"message_id": message["message_id"], "data": data})
        if out.get("error"):
            return {"error": out["error"]}
        if not self.settle(since, timeout):
            cb = self._get("callbacks").get(out["id"], {})
            return {"error": "" if cb.get("text") else "no answer", "toast": cb.get("text")}
        return self.card() or self.last()


def buttons(m: dict) -> list[tuple[str, str]]:
    return [(b["text"], b.get("callback_data") or "") for r in (m.get("reply_markup") or {}).get("inline_keyboard") or []
            for b in r]


def sample(card: dict) -> str:
    """What the owner would type to the question of the card."""
    text = str(card.get("text") or "").lower()
    eg = re.search(r"es\. (.+)", card.get("text") or "", re.I)
    if eg and "https" not in eg[1]:
        return eg[1].strip()
    for words, value in ((("indirizzo web", "url"), "https://example.org/ricetta"), (("numero", "quant", "importo", "prezzo"), "3"),
                         (("orario", "ora", "alle"), "18:30"), (("giorno", "data", "quando"), "domani"), (("e-mail", "email"), "prova@example.org")):
        if any(w in text for w in words):
            return value
    return "Prova banco"


def flow_telegram(ctx: dict) -> None:
    from flows import SHOTS, need, http, step
    A = "Telegram"
    phone = Phone(http)
    if http("GET", f"{TG}/profile")[0] != 200:
        step(A, "stand-in")(lambda: need(False, "start tools/cloud_test/fake_telegram.py and the bot first"))
        return
    problems: list[dict] = []
    seen: dict[str, dict] = {}
    log: list[dict] = []

    def look(where: str, m: dict) -> None:
        text = str(m.get("text") or m.get("caption") or "")
        log.append({"where": where, "text": text, "buttons": [t for t, _ in buttons(m)], "error": m.get("error"), "toast": m.get("toast")})
        if m.get("error"):
            problems.append({"where": where, "what": m["error"]})
        if "🔴 Non sono riuscit" in text and not RIGHT_ANSWER.search(text):
            problems.append({"where": where, "what": text[:300]})
        for line in [*text.splitlines(), *[t for t, _ in buttons(m)]]:
            if INTERNAL.search(line) and "#tool " not in line and not re.search(r"› (Registro|Log)", where) and not line.lstrip().startswith("/"):       # /help lists the typed commands
                problems.append({"where": where, "what": f"technical: {line[:200]}"})

    def save(**more) -> None:
        SHOTS.mkdir(parents=True, exist_ok=True)
        (SHOTS / "telegram.json").write_text(json.dumps({"problems": problems, "log": log, **more}, ensure_ascii=False, indent=1))

    def doors():
        look("/start", phone.say("/start"))
        for word in ("Oggi", "Aree", "Notifiche", "Impostazioni", "/today", "/areas", "/now", "/discover", "/notifications",
                     "/settings", "/voice", "/voice", "/status", "/help", "/new", "/nonesiste"):
            look(word, phone.say(word))
        return f"{len(log)} doors and commands"
    step(A, "Doors and commands")(doors)

    def crawl():
        areas = phone.say("Aree")
        keys = [d for _, d in buttons(areas) if d.startswith("n:a:")]
        need(len(keys) >= 8, f"areas: {buttons(areas)}")
        for key in keys:
            card = phone.press(phone.say("Aree"), key)
            look(key, card)
            todo = [(card, d) for _, d in buttons(card) if d.startswith("n:all:")]
            for t, d in buttons(card):
                if d.startswith("t:"):
                    seen.setdefault(d.split(":")[1], {"label": t, "area": key})
            while todo:
                _, d = todo.pop()
                card = phone.press({"message_id": card["message_id"]}, d)
                if card.get("error") == "that button is not there":
                    code = http("POST", f"{TG}/press", {"message_id": phone.card()["message_id"], "data": d, "old": True})
                    time.sleep(1)
                    card = phone.card()
                look(d, card)
                for t, b in buttons(card):
                    if b.startswith("t:"):
                        seen.setdefault(b.split(":")[1], {"label": t, "area": key})
                    elif b.startswith("n:s:") and b not in ctx.setdefault("tg_sections", set()):
                        ctx["tg_sections"].add(b)
                        todo.append((card, b))
        return f"{len(keys)} areas, {len(seen)} actions"
    step(A, "Every area and section")(crawl)

    def run(short: str, info: dict) -> None:
        where = f"{info['area']} › {info['label']}"
        base = phone.say("Aree")
        since = phone.changes()
        http("POST", f"{TG}/press", {"message_id": base["message_id"], "data": f"t:{short}", "old": True})
        answered = phone.settle(since, 60)
        card = phone.card()
        if not answered:
            problems.append({"where": where, "what": "no answer in 60 s"})
            return
        asked = ""
        for _ in range(12):
            data = dict((d, t) for t, d in buttons(card))
            if "f:ok" in data:
                look(where + " (confirm)", card)
                if NOT_CONFIRMED.search(info["label"] + " " + str(card.get("text"))) or ctx.get("tg_no_confirm"):
                    card = phone.press(card, "f:cancel")
                else:
                    card = phone.press(card, "f:ok")
                break
            if "f:cancel" not in data:
                break
            picks = [d for d in data if d.startswith("f:v:")]
            look(where + " (question)", card)
            if card.get("text") == asked and "f:done" in data:       # a list of ticks: one is on, close it
                card = phone.press(card, "f:done")
                continue
            if card.get("text") == asked:                       # the answer was not taken: say so once and go on
                problems.append({"where": where, "what": f"question stuck: {asked[:160]}"})
                card = phone.press(card, "f:cancel")
                break
            asked = str(card.get("text"))
            if "foto" in str(card.get("text")).lower() and not picks or "vocale" in str(card.get("text")).lower():
                card = phone.press(card, "f:cancel")
                break
            end = bool(re.search(r"^Fine\b", str(card.get("text")), re.M))          # after the start
            card = phone.press(card, picks[-1 if end else 0]) if picks else (phone.say(sample(card)) and phone.card())
        look(where, card)
        info["done"] = True
        save()

    def actions():
        only = ctx.get("tg_only") or os.getenv("TELEGRAM_ONLY")        # a few actions, after a fix
        for short, info in seen.items():
            if only and not re.search(only, info["label"], re.I):
                continue
            try:
                run(short, info)
            except Exception as exc:  # noqa: BLE001 — the next action goes on
                problems.append({"where": info["label"], "what": f"{exc.__class__.__name__}: {exc}"})
        return f"{sum(1 for i in seen.values() if i.get('done'))} of {len(seen)} actions run"
    step(A, "Every action")(actions)

    def verdict():
        refused = phone._get("refused")
        hidden = [c for c in phone._get("callbacks").values() if not c["answered"]]
        save(refused=refused)
        real = [r for r in refused if "not modified" not in r["why"] and "not found" not in r["why"]]     # presses on cards the bot had replaced
        need(not problems and not real and not hidden,
             f"{len(problems)} problems, {len(real)} refused messages, {len(hidden)} buttons left spinning (flows/telegram.json)")
        return "no error card, no refused message, no spinning button"
    step(A, "Nothing broken")(verdict)
