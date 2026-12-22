"""Hestia-Aphrodite — how the clients look («Look», port 19023, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A2).

Profiles, characters (the assistant's figure, the pet) and per-client choices in Archive (``/api/appearance-store``); today's special moments pushed by the
calendar (capability ``special_moment_endpoint``); pictures asked to the image module with a callback; clients read
``GET /api/appearance/now?client=``; tools for the assistant and Telegram over MCP.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import Body
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common.display import action, display, file, item
from hestia_common.mcp_helpers import MCPTool, undo
from hestia_common.module_kit import Invalid, ModuleKit, NotFound
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase
from hestia_common.plugin_client import page
from hestia_common.settings_client import setting
from hestia_common.transfer import StoreSection, Transfer

from .core.characters import ANIMATIONS, MAX_SHEET, NONE, ROLES, builtin_sheet
from .core.director import DAILY, GAP, USE_CASE, Director
from .core.service import CLIENTS, EFFECTS, Appearance

API = "/api/appearance"
kit = ModuleKit("aphrodite", port=19023, api=API, domain="appearance", title="Look", store="appearance-store",
                when_to_use="site look: holiday and season themes, effects, the assistant's figure and the pet on the site",
                manual="The look changes by itself (birthday, holidays, seasons): look_now says what is shown and why. look_choice turns themes off (back to standard) or picks who lives on the site: the assistant's figure and the pet. look_characters lists them; look_generate asks for a theme's background.")
app = kit.app
logger = logging.getLogger("hestia_aphrodite")
kit.settings.declare([
    setting(DAILY, "Orders to the characters in a day", "int", 12, group="Characters", order=0, min=1, max=60,
            help="How many times a day the assistant decides by itself what the characters on the site do. The rest of the time they move on their own, without using the model."),
    setting(GAP, "Minutes between two of these orders", "int", 20, group="Characters", order=1, min=1, max=240, unit="min",
            help="At least this much time passes between one and the next."),
])
look = Appearance(kit.store, kit.hub, tz_name=kit.tz)
director = Director(look, kit.hub, kit.settings.get)


@app.get(f"{API}/now")
def now(client: str = "webui"):
    """What a client shows now: the only call clients make."""
    return look.now(client)


@app.post(f"{API}/direct")
def direct(body: dict = Body(...)):
    """A scene from a client: ``{client, why: back|wrote_first, stage: {who, places}, page?, away_minutes?, text?}`` →
    ``{orders}`` for the characters (few a day, limits in the settings)."""
    return director.direct(body)


@app.get(f"{API}/profiles")
def profiles():
    return {"items": look.profiles(), "effects": list(EFFECTS)}


@app.post(f"{API}/profiles")
def add_profile(body: dict = Body(...)):
    return look.save_profile(body)


@app.put(f"{API}/profiles/{{key}}")
def update_profile(key: str, body: dict = Body(...)):
    return look.save_profile(body, key)


@app.get(f"{API}/characters")
def characters(role: str = ""):
    return {"items": look.characters.all(role or None), "animations": ANIMATIONS}


@app.post(f"{API}/characters")
def add_character(body: dict = Body(...)):
    """``{name, role, look?, sheet_b64, frame: {w, h}, scale, feet, animations}``: a character with its sprite sheet."""
    return look.characters.save(_with_sheet(body))


@app.put(f"{API}/characters/{{cid}}")
def update_character(cid: str, body: dict = Body(...)):
    before = look.characters.get(cid).get("sheet")
    out = look.characters.save(_with_sheet(body), cid)
    if out["sheet"] != before:
        _drop_sheet(before)
    return out


@app.delete(f"{API}/characters/{{cid}}")
def delete_character(cid: str):
    out = look.characters.delete(cid)
    _drop_sheet(out.pop("sheet"))
    return out


def _with_sheet(body: dict) -> dict:
    """The sheet of a body goes to Archive blobs; the row keeps its id."""
    raw = str(body.get("sheet_b64") or "").split(",", 1)[-1]
    clean = {k: v for k, v in body.items() if k not in ("sheet", "sheet_b64")}
    if not raw:
        return clean
    if len(raw) * 3 // 4 > MAX_SHEET or not raw.startswith("iVBOR"):         # base64 of the PNG signature
        raise Invalid(tr("the pictures of the character are not readable"))
    out = kit.hub.ok("archive", "POST", "api/blobs", body={"owner_module": "aphrodite", "content_type": "image/png",
                                                           "data_base64": raw, "meta": {"kind": "character"}}, timeout=30) or {}
    return {**clean, "sheet": out.get("blob_id")}


def _drop_sheet(blob_id: str | None) -> None:
    if not blob_id or any(c["sheet"] == blob_id for c in look.characters.all()):
        return
    try:
        kit.hub.ok("archive", "DELETE", f"api/blobs/{blob_id}", timeout=15)
    except Exception as exc:                              # noqa: BLE001 — a leftover file harms nobody
        logger.warning("[🔄] event=aphrodite_sheet_not_deleted blob=%s err=%s", blob_id, exc)


@app.get(f"{API}/image/{{bid}}")
def image(bid: str):
    """A background or a character's sheet as ``{mime, data_b64}`` (WebUI ``host.image``); only pictures of this module."""
    ready = builtin_sheet(bid)
    if ready:
        return ready
    if not bid or bid not in {p.get("background") for p in look.profiles()} | {c["sheet"] for c in look.characters.all()}:
        raise NotFound(tr("image not found"))
    blob = kit.hub.ok("archive", "GET", f"api/blobs/{bid}/base64", timeout=30) or {}
    return {"mime": blob.get("mime") or "image/png", "data_b64": blob.get("data_b64") or ""}


@app.get(f"{API}/choice/{{client}}")
def get_choice(client: str):
    return look.choice(client)


@app.put(f"{API}/choice/{{client}}")
def put_choice(client: str, body: dict = Body(...)):
    return look.set_choice(client, auto=body.get("auto"), assistant=body.get("assistant"), pet=body.get("pet"))


@app.get(f"{API}/upcoming")
def upcoming(days: int = 60):
    return {"items": look.upcoming(days)}


@app.post(f"{API}/moment")
def special_moment(body: dict = Body(...)):
    """Calendar ``special_moment`` (capability ``special_moment_endpoint``)."""
    return look.moment(body)


@app.post(f"{API}/images/done")
def image_done(body: dict = Body(...)):
    """Push from the image module when a picture asked by ``generate`` is ready."""
    return look.image_done(body)


# ── tools ────────────────────────────────────────────────────────────────────
def _now(client: str = "webui") -> dict:
    n = look.now(client)
    p = n["profile"]
    lines = [tr("Theme: {0}", tr(p['name'])) + ("" if n["auto"] else tr(" (themes off)")), tr("Why: {0}", tr(n['why']))]
    who = [tr(n[r]["name"]) for r in ROLES if n[r]]
    if who:
        lines.append(tr("On the site: {0}", ", ".join(who)))
    files = [file(p["background"], "background.png", "image/png")] if p.get("background") else []
    return {**n, "display": display(tr("Look now"), lines=lines, files=files, actions=[
        action(tr("Turn themes off") if n["auto"] else tr("Turn themes back on"), "look_choice",
               {"client": client, "auto": not n["auto"]}),
        action(tr("Upcoming themes"), "look_next")])}


def _choice(client: str = "webui", auto: bool | None = None, assistant: str | None = None, pet: str | None = None) -> dict:
    before = look.choice(client)
    out = look.set_choice(client, auto=auto, assistant=assistant, pet=pet)
    return {"saved": True, **out, "undo": undo("look_choice", client=client, auto=before["auto"], assistant=before["assistant"],
                                               pet=before["pet"])}


def _characters() -> dict:
    now_ = look.now("webui")
    on = {now_[r]["id"] for r in ROLES if now_[r]}
    rows = [{k: c[k] for k in ("id", "name", "role", "builtin")} | {"on_site": c["id"] in on} for c in look.characters.all()]
    kind = {"assistant": tr("{assistant}'s figure"), "pet": tr("Pet")}
    acts = [action(tr("Use «{0}»", tr(r["name"])), "look_choice", {"client": "webui", r["role"]: r["id"]})
            for r in rows if not r["on_site"]][:8]
    if now_["pet"]:
        acts.append(action(tr("No pet"), "look_choice", {"client": "webui", "pet": NONE}))
    return {"items": rows, "display": display(tr("Characters"), actions=acts, items=[
        item(tr(r["name"]), [kind[r["role"]], tr("on the site") if r["on_site"] else ""]) for r in rows])}


S, B = {"type": "string"}, {"type": "boolean"}
CL = {"type": "string", "enum": list(CLIENTS), "description": "where (default webui)"}
G = "look"
kit.tools([
    MCPTool(name="look_now", description="How the site looks now and why (holiday, season, birthday).",
            parameters={"type": "object", "properties": {"client": CL}}, handler=_now, title="Look now",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Look", "primary": 3}),
    MCPTool(name="look_choice", description=("For a client: auto=false turns the themes off (standard look), true turns them back on; "
                                                "assistant / pet = id or name of the character that lives there, none = nobody."),
            parameters={"type": "object", "properties": {"client": CL, "auto": B, "assistant": S, "pet": S}},
            handler=_choice, title="Choose look", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Look", "primary": 4}),
    MCPTool(name="look_next", description="The themes of the next days (days, default 60).",
            parameters={"type": "object", "properties": {"days": {"type": "integer"}}},
            handler=lambda days=60: (lambda rows: {"items": rows, "display": display(tr("Upcoming themes"), items=[
                item(tr(r["why"]), [r["date"][8:10] + "/" + r["date"][5:7]]) for r in rows[:15]])})(look.upcoming(days)),
            title="Upcoming themes", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Look"}),
    MCPTool(name="look_characters", description="Who can live on the site: the assistant's figures and the pets, and who is there now.",
            parameters={"type": "object", "properties": {}}, handler=_characters, title="Characters",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Look"}),
    MCPTool(name="look_generate", description="Ask the image module for a theme's background again (profile = its key).",
            parameters={"type": "object", "properties": {"profile": S}, "required": ["profile"]},
            handler=lambda profile: look.generate(profile),
            title="Regenerate images", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Look"}),
], prefix="look_")

transfer = Transfer("aphrodite", kit.hub, sections=[
    StoreSection("look", "Look", kit.store, ["profile", "character", "choice"], icon="palette",
                 title=lambda r: r["data"].get("name", r["id"]), file_fields=["background", "sheet"]),
])
app.include_router(transfer.router())
kit.caps.update({"special_moment_endpoint": f"{API}/moment"})
kit.capabilities(transfer.capabilities)
kit.caps.update(llm_capabilities([usecase(USE_CASE, "Characters · little orders", chain="fast",
                                          help="A few times a day it decides what the characters on the site do.")]))
kit.webui(icon="palette", color="pink", description="Holiday, season and special-day themes, who lives on the site.",
          pages=[page("look", "Look", element="aphrodite-look", icon="palette", order=220, place="system",
                      help="The site changes by itself with holidays, seasons and your special days: here you see what is on now and why, turn themes off, choose who lives on the site, edit the profiles.")])
kit.finish()
