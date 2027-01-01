"""Aphrodite (Aspetto): holidays, seasons, today's moment, per-client choice, characters and pictures. Markers: unit, api"""
import sys
from datetime import date
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, NotFound, Store

from app.core.characters import ANIMATIONS
from app.core.service import BUILTIN, EFFECTS, Appearance, decor, easter, holiday, season

pytestmark = pytest.mark.unit


class ApolloHub(FakeArchive):
    def ok(self, service, method, path, **kw):
        if service == "apollo":
            self.calls.append((service, method, path, kw["body"]["ref"]))
            return {"id": f"job{len(self.calls)}", "status": "queued"}
        return super().ok(service, method, path, **kw)


@pytest.fixture
def ap():
    hub = ApolloHub()
    return Appearance(Store(hub, "appearance-store", min_refresh_seconds=0), hub), hub


def test_calendar_rules():
    assert easter(2027) == date(2027, 3, 28) and easter(2026) == date(2026, 4, 5)
    assert holiday(date(2026, 12, 31)) == "new_year" and holiday(date(2026, 12, 20)) == "christmas"
    assert holiday(date(2027, 1, 7)) is None and holiday(date(2026, 10, 31)) == "halloween"
    assert holiday(date(2026, 4, 6)) == "easter" and season(date(2026, 7, 1)) == "summer"
    assert season(date(2026, 12, 25)) == "winter"


def test_new_year_has_fireworks_and_a_birthday_confetti():
    assert BUILTIN["new_year"]["effect"] == "fireworks" and BUILTIN["birthday"]["effect"] == "confetti"
    assert all(p["effect"] in EFFECTS for p in BUILTIN.values())
    assert decor("mine", "fireworks") == decor("new_year")


def test_moment_wins_and_choice_off_is_standard(ap):
    look, _ = ap
    today = look.today()
    assert look.moment({"kind": "birthday", "person_id": "p1", "date": today.isoformat()})["handled"] is False
    look.moment({"key": "special.birthday.owner", "kind": "birthday", "title": "Il tuo compleanno",
                 "date": today.isoformat()})
    n = look.now("webui")
    assert n["profile"]["key"] == "birthday" and n["profile"]["effect"] == "confetti"
    look.set_choice("webui", auto=False)
    assert look.now("webui")["profile"]["key"] == "standard"


def test_custom_dated_profile_and_validation(ap):
    look, _ = ap
    p = look.save_profile({"name": "Vacanze", "effect": "sun", "when": {"from": "08-01", "to": "08-31"}})
    assert look.active(date(2026, 8, 15))[0] == p["id"]
    with pytest.raises(Invalid):
        look.save_profile({"name": "X", "effect": "fuochi"})


def test_background_by_push(ap):
    look, hub = ap
    look.generate("christmas")
    look.image_done({"ref": "profile:christmas:background", "status": "done", "blob_ids": ["b10"]})
    assert look.profile("christmas")["background"] == "b10" and look.profile("christmas")["builtin"] is True


SHEET = {"sheet": "b1", "frame": {"w": 32, "h": 32}, "animations": {"idle": {"row": 0, "frames": 2, "fps": 4},
                                                                      "dance": {"row": 1, "frames": 2}}}


def test_two_characters_by_default_each_can_be_nobody(ap):
    """The assistant's figure and a pet, together (dossier 2026-12-22-mascot-game)."""
    look, _ = ap
    n = look.now()
    assert n["assistant"]["id"] == "builtin:woman" and n["pet"]["id"] == "builtin:moss"
    assert "idle" in n["pet"]["animations"] and n["pet"]["scale"] < 1
    look.set_choice("webui", pet="none")
    assert look.now()["pet"] is None and look.now()["assistant"]
    with pytest.raises(NotFound):
        look.set_choice("webui", assistant="builtin:mochi")            # a pet is not the assistant
    look.set_choice("webui", pet="Mochi")
    assert look.now()["pet"]["id"] == "builtin:mochi"


def test_assistant_figure_follows_the_chosen_gender(ap, monkeypatch):
    look, _ = ap
    monkeypatch.setattr("app.core.characters.identity_now", lambda: {"gender": "he"})
    assert look.now()["assistant"]["id"] == "builtin:spirit_he"


def test_own_character_checked_and_deleted_brings_the_ready_one_back(ap):
    look, _ = ap
    with pytest.raises(Invalid):
        look.characters.save({"name": "Miele"})                           # no pictures
    with pytest.raises(Invalid):
        look.characters.save({"name": "Miele", **SHEET, "animations": {"walk": {"row": 0, "frames": 2}}})
    c = look.characters.save({"name": "Miele", "role": "pet", **SHEET})
    assert list(c["animations"]) == ["idle"]                              # unknown animations are dropped
    look.set_choice("webui", pet=c["id"])
    assert look.now()["pet"]["name"] == "Miele"
    look.characters.delete(c["id"])
    assert look.now()["pet"]["id"] == "builtin:moss"
    for act in (lambda: look.characters.delete("builtin:moss"), lambda: look.characters.save({"name": "x"}, "builtin:moss")):
        with pytest.raises(Invalid):
            act()


def test_ready_made_sheets_match_their_description(ap):
    """The picture in the repo is as large as characters.json says (rebuild with tools/mascot_art/build.py)."""
    import base64
    import io
    from PIL import Image
    from app.core.characters import builtin, builtin_sheet
    for c in builtin():
        w, h = Image.open(io.BytesIO(base64.b64decode(builtin_sheet(c["id"])["data_b64"]))).size
        assert w == c["frame"]["w"] * max(a["frames"] for a in c["animations"].values())
        assert h == c["frame"]["h"] * len(c["animations"])
        assert set(c["animations"]) == set(ANIMATIONS[c["role"]])


@pytest.mark.api
def test_endpoints_and_tools(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    hub = ApolloHub()
    monkeypatch.setattr(main, "look", Appearance(Store(hub, "appearance-store", min_refresh_seconds=0), hub))
    c = TestClient(main.app)
    assert c.get("/api/appearance/now").json()["profile"]["key"]
    assert c.post("/api/appearance/tools/choice", json={"auto": "false"}).json()["auto"] is False
    assert c.get("/api/appearance/now?client=webui").json()["profile"]["key"] == "standard"
    assert len(c.get("/api/appearance/characters?role=pet").json()["items"]) == 8
    assert c.get("/api/appearance/image/builtin:moss").json()["mime"] == "image/webp"
    monkeypatch.setattr(main.kit, "hub", hub)
    own = c.post("/api/appearance/characters", json={"name": "Pip", "role": "pet", "sheet_b64": "iVBORw0KGgo=", "frame": {"w": 16, "h": 16},
                                                     "animations": {"idle": {"row": 0, "frames": 1}}}).json()
    assert c.get(f"/api/appearance/image/{own['sheet']}").json()["data_b64"] == "iVBORw0KGgo="
    assert c.delete(f"/api/appearance/characters/{own['id']}").json() == {"deleted": True} and not hub.blobs
    assert c.get("/api/appearance/tools/characters").json()["display"]
    assert main.kit.registration()["capabilities"]["special_moment_endpoint"] == "/api/appearance/moment"


def test_director_few_orders_a_day_only_known_ones(ap, monkeypatch):
    from datetime import datetime, timedelta
    from app.core.director import DAILY, GAP, Director
    look, hub = ap
    asked, limits = [], {DAILY: 2, GAP: 20}

    def ok(service, method, path, **kw):
        if service == "oracle":
            asked.append(kw["body"])
            return {"response": "- pet go nav:Expenses\n[[m:assistant judge pet]]\npet explode\nassistant wave\npet go nav:Expenses"}
        return ApolloHub.ok(hub, service, method, path, **kw)
    monkeypatch.setattr(hub, "ok", ok)
    d = Director(look, hub, lambda k, default=None: limits.get(k, default))
    clock = [datetime(2026, 12, 22, 10, 0, tzinfo=look.tz)]
    monkeypatch.setattr(d, "now", lambda: clock[0])
    scene = {"client": "webui", "why": "back", "away_minutes": 40, "stage": {"who": ["pet"], "places": ["Expenses"]}}
    assert d.direct(scene)["orders"] == [{"who": "pet", "act": "go", "where": "nav:Expenses"}]      # nobody else is on screen
    assert asked[0]["use_case"] == "aphrodite.director" and "assistant =" not in asked[0]["prompt"] and "Expenses" in asked[0]["prompt"]
    clock[0] += timedelta(minutes=5)
    assert d.direct(scene) == {"orders": [], "skipped": "too_soon"}
    clock[0] += timedelta(minutes=20)
    assert len(d.direct({**scene, "stage": {"who": ["pet", "assistant"]}})["orders"]) == 3
    clock[0] += timedelta(hours=2)
    assert d.direct(scene)["skipped"] == "daily_limit" and len(asked) == 2
    clock[0] += timedelta(days=1)
    assert d.direct(scene)["orders"] and d.direct({**scene, "stage": None})["skipped"] == "nobody_on_screen"


# ── what a theme hangs on the home (docs/work/2026-12-24-day-in-one-tap) ──────────────────────────────────
def test_every_theme_has_its_decorations_and_a_made_one_follows_its_effect():
    from app.core.service import BUILTIN, DECOR, decor
    assert set(DECOR) <= set(BUILTIN)
    assert decor("christmas") == {"garland": "lights", "topping": "snow"}
    assert decor("my-look", "hearts")["garland"] == "hearts" and decor("my-look", "") == {"garland": "", "topping": ""}


def test_the_greeting_of_a_day_that_is_one():
    from datetime import date
    from app.core.service import greeting
    assert greeting("christmas", date(2026, 12, 25)) and greeting("christmas", date(2026, 12, 25)) != greeting("christmas", date(2026, 12, 24))
    assert greeting("christmas", date(2026, 12, 10)) == "" and greeting("spring", date(2026, 4, 2)) == ""
