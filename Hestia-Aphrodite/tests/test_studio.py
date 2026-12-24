"""Own characters: cut-out, sheet with every animation, drawings asked to the image module one pose after the other
(dossier 2026-12-22-mascot-game). Markers: unit, api"""
import base64
import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, Store

from app.core import drawing
from app.core.characters import ANIMATIONS, MAX_SIDE, check_sheet
from app.core.service import Appearance
from app.core.studio import POSES

pytestmark = pytest.mark.unit
FUR, SHADOW = (230, 120, 40), (40, 70, 50)


def drawn(back=(90, 200, 110), size=(400, 400), shadow=True, tail=0, fmt="PNG", noise=0):
    """An orange animal on four legs with a white belly, on a flat background, with a shadow on the ground."""
    im = Image.new("RGB", size, back)
    d = ImageDraw.Draw(im)
    if shadow:
        d.ellipse((60, 300, 340, 326), SHADOW)
    d.rectangle((100, 170, 290, 270), FUR)
    d.rectangle((130, 240, 260, 268), (250, 250, 250))
    for x in (110, 150, 230, 270):
        d.rectangle((x, 260, x + 18, 312), FUR)
    d.ellipse((240, 90, 340, 190), FUR)
    d.ellipse((300, 125, 312, 137), (20, 20, 20))
    d.rectangle((80 - tail, 175, 104, 190), FUR)
    if noise:
        im = Image.blend(im, Image.effect_noise(size, 60).convert("RGB"), noise)
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def test_cut_out_leaves_only_the_character():
    for noise in (0, .04):
        [im] = drawing.cut_out(drawing.frames_of(drawn(noise=noise)))
        w, h = im.size
        assert abs(w - 260) < 14 and abs(h - 222) < 14                    # the shadow is wider: it is gone
        a = im.getchannel("A")
        assert a.getpixel((round(w * .46), h - 12)) == 0                          # empty between the legs
        assert a.getpixel((round(w * .45), round(h * .74))) > 200          # the white belly stays
    [im] = drawing.cut_out(drawing.frames_of(drawn(back=(255, 255, 255), shadow=False)))
    assert im.getchannel("A").getpixel((round(im.width * .45), round(im.height * .74))) > 200


def test_the_shadow_under_someone_lying_down_goes_too():
    im = Image.new("RGB", (400, 400), (82, 83, 88))
    d = ImageDraw.Draw(im)
    d.ellipse((40, 288, 370, 330), (26, 28, 38))
    d.ellipse((90, 220, 320, 318), FUR)
    [out] = drawing.cut_out([im])
    assert abs(out.width - 230) < 14 and abs(out.height - 98) < 14


def test_between_the_legs_and_under_who_floats_it_is_empty():
    im = Image.new("RGB", (400, 500), (78, 84, 90))
    d = ImageDraw.Draw(im)
    d.ellipse((120, 60, 280, 220), FUR)
    for x in (150, 220):
        d.rectangle((x, 200, x + 34, 380), (60, 90, 160))
    d.rectangle((150, 370, 254, 384), (240, 240, 240))                    # the shoes touch: the background is closed in
    d.ellipse((90, 430, 310, 446), (230, 230, 230))                       # a light disc on the ground
    [out] = drawing.cut_out([im])
    assert abs(out.width - 160) < 10 and abs(out.height - 325) < 10
    assert out.getpixel((out.width // 2, 230))[3] == 0 and out.getpixel((out.width // 2, 60))[3] > 200


def test_dark_shoes_stay_and_the_long_shadow_beside_them_goes():
    im = Image.new("RGB", (400, 500), (78, 84, 90))
    d = ImageDraw.Draw(im)
    d.rectangle((60, 444, 340, 454), (30, 32, 36))
    d.ellipse((120, 60, 280, 260), FUR)
    for x in (150, 220):
        d.rectangle((x, 240, x + 34, 440), (60, 90, 160))
        d.rectangle((x - 4, 434, x + 38, 456), (18, 18, 22))
    [out] = drawing.cut_out([im], shoes=True)
    assert abs(out.width - 160) < 14 and abs(out.height - 397) < 8
    assert drawing.cut_out([im])[0].height < 385                          # an animal has none: the dark patch goes


def test_own_transparency_is_kept_and_photos_are_refused():
    im = Image.new("RGBA", (200, 200))
    ImageDraw.Draw(im).ellipse((50, 50, 150, 170), (*FUR, 255))
    assert drawing.cut_out([im])[0].size == (101, 121)
    photo = Image.new("RGBA", (200, 200))
    for i in range(64):                                                   # something else at every point of the edge
        photo.paste(((i * 37) % 256, (i * 91) % 256, (i * 53) % 256, 255), (i % 8 * 25, i // 8 * 25, i % 8 * 25 + 25, i // 8 * 25 + 25))
    with pytest.raises(drawing.Unreadable):
        drawing.cut_out([photo])
    with pytest.raises(drawing.Unreadable):
        drawing.frames_of(b"not a picture")


@pytest.mark.parametrize("role", ["pet", "assistant"])
@pytest.mark.parametrize("style", drawing.STYLES)
def test_one_drawing_gives_every_animation(role, style):
    im, about = drawing.sheet(role, style, {"idle": drawing.cut_out(drawing.frames_of(drawn()))})
    assert set(about["animations"]) == set(ANIMATIONS[role])
    w, h = about["frame"]["w"], about["frame"]["h"]
    assert im.height == h * len(about["animations"]) and im.width == w * max(a["frames"] for a in about["animations"].values())
    assert max(w, h) <= MAX_SIDE and check_sheet(role, about)["frame"] == about["frame"]
    first = im.crop((0, 0, w, h)).getchannel("A").getbbox()
    assert about["feet"] - 2 <= first[3] <= about["feet"] + 1 or role == "assistant"     # the feet are on the ground
    if style == "pixel":
        assert len(im.getcolors(maxcolors=4096)) <= drawing.COLOURS + 3          # the outline, nothing twice


def test_several_pictures_are_the_frames_of_a_pose():
    frames = [Image.open(io.BytesIO(drawn(tail=t))) for t in (0, 20, 40)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=100)
    pictures = drawing.cut_out(drawing.frames_of(buf.getvalue()))
    assert len(pictures) == 3 and len({p.size for p in pictures}) == 1     # cropped together: the body stays still
    idle = drawing.cut_out(drawing.frames_of(drawn()))
    _, about = drawing.sheet("pet", "pixel", {"idle": idle, "walk": pictures})
    assert about["animations"]["walk"]["frames"] == 3


class Hub(FakeArchive):
    def __init__(self):
        super().__init__()
        self.jobs, self.off = [], False

    def ok(self, service, method, path, **kw):
        if service == "apollo":
            self.jobs.append(kw["body"])
            return {"id": f"job{len(self.jobs)}", **({"status": "failed", "error": "not_configured"} if self.off else {"status": "queued"})}
        if service == "oracle":
            return {"response": "chubby orange cat, red scarf."}
        return super().ok(service, method, path, **kw)

    def ready(self, look, job, data=None):
        bid = self.ok("archive", "POST", "api/blobs", body={"content_type": "image/png", "data_base64": base64.b64encode(data or drawn()).decode()})["blob_id"]
        return look.image_done({"ref": job["ref"], "status": "done", "blob_ids": [bid]})


@pytest.fixture
def ap(monkeypatch):
    hub = Hub()
    look = Appearance(Store(hub, "appearance-store", min_refresh_seconds=0), hub)
    monkeypatch.setattr(look.studio, "_later", lambda job, *a: job(*a))
    return look, hub


def test_a_character_from_a_sentence(ap):
    look, hub = ap
    c = look.studio.create("Miele", "pet", "un gatto arancione ciccione con la sciarpa rossa")
    assert [j["ref"] for j in hub.jobs] == [f"character:{c['id']}:idle"]
    job = hub.jobs[0]
    assert "chubby orange cat" in job["prompt"] and job["callback"]["service"] == "aphrodite" and "green" not in job["prompt"]
    start = Image.open(io.BytesIO(base64.b64decode(job["image_b64"])))
    assert start.size == (job["width"], job["height"]) and max(start.getpixel((5, 5))) - min(start.getpixel((5, 5))) < 30
    dark = Image.open(io.BytesIO(look.studio.guide("pet", "idle", "small black cat")))
    assert min(dark.getpixel((5, 5))) > 180                               # a dark one needs a light background
    with pytest.raises(Invalid):
        look.set_choice("webui", pet=c["id"])                             # still being drawn
    hub.ready(look, job)
    now = look.characters.get(c["id"])
    assert now["sheet"] and set(now["making"]) == set(POSES["pet"]) - {"idle"} and len(hub.jobs) == len(POSES["pet"])
    assert len({j["seed"] for j in hub.jobs}) == 1
    look.set_choice("webui", pet=c["id"])                                 # it lives already with one drawing
    assert look.now()["pet"]["name"] == "Miele"
    for j in hub.jobs[1:-1]:
        hub.ready(look, j)
    look.image_done({"ref": hub.jobs[-1]["ref"], "status": "failed", "error": "OOM"})
    now = look.characters.get(c["id"])
    assert not now["making"] and list(now["failed"].values()) == ["OOM"] and len(now["poses"]) == len(POSES["pet"]) - 1
    assert [x for x in hub.calls if x[0] == "hermes"] == [("hermes", "POST", f"aphrodite-{c['id']}")]
    look.studio.draw(c["id"], ["sleep"])
    assert hub.jobs[-1]["ref"].endswith(":sleep") and hub.jobs[-1]["seed"] != hub.jobs[0]["seed"]


def test_a_cartoon_never_a_doll(ap):
    look, hub = ap
    for role, face in (("pet", "cartoon animal"), ("assistant", "anime")):
        for style in drawing.STYLES:
            look.studio.create(f"{role} {style}", role, "x", style)
            job = hub.jobs[-1]
            assert face in job["prompt"] and "realistic" in job["negative"] and "doll" in job["negative"]
            assert "mascot" not in job["prompt"] and "sticker" not in job["prompt"]             # some models draw a second one


def _spot(png: bytes, x: float, y: float) -> tuple[int, int, int]:
    im = Image.open(io.BytesIO(png))
    return im.getpixel((round(im.width * x), round(im.height * y)))


def test_the_first_drawing_starts_from_the_colours_of_the_description(ap):
    guide = ap[0].studio.guide
    r, g, b = _spot(guide("pet", "sit", "orange tabby kitten, red scarf"), .5, .7)
    assert r > g > b and r - b > 60                                       # the first word of colour is the coat
    r, g, b = _spot(guide("pet", "sit", "white cat, red scarf"), .5, .7)
    assert max(r, g, b) - min(r, g, b) < 12
    png = guide("assistant", "idle", "young adult man, black hair, long red cloak, blue jeans")
    r, g, b = _spot(png, .5, .57)
    assert r > g + 40 and r > b + 40                                      # each colour on its own piece
    r, g, b = _spot(png, .47, .85)
    assert b > r + 20 and b > g
    png = guide("assistant", "idle", "young adult woman, white trousers")
    back, legs = _spot(png, .02, .02), [_spot(png, x / 100, .85) for x in range(100)]
    runs = [c for c in "".join("#" if max(abs(p - q) for p, q in zip(v, back)) > 40 else " " for v in legs).split() if c]
    assert len(runs) == 2                                                 # two legs: without, a model draws somebody in a sack


def test_the_other_poses_of_a_person_start_from_its_first_drawing(ap):
    look, hub = ap
    look.studio.create("Nina", "assistant", "una ragazza")
    first = hub.jobs[0]
    hub.ready(look, first, drawn(shadow=False))
    others = hub.jobs[1:]
    assert len(others) == len(POSES["assistant"]) - 1 and all(j["strength"] < first["strength"] for j in others)
    for j in others:
        r, g, b = _spot(base64.b64decode(j["image_b64"]), .6, .6)
        assert abs(r - FUR[0]) + abs(g - FUR[1]) + abs(b - FUR[2]) < 60   # its own drawing, not the ready-made one


def test_without_a_generator_the_reason_is_on_the_character(ap):
    look, hub = ap
    hub.off = True
    c = look.studio.create("Miele", "pet", "un gatto nero")
    assert look.characters.get(c["id"])["failed"] == {"idle": "not_configured"} and look.now()["pet"]["id"] == "builtin:moss"
    with pytest.raises(Invalid):
        look.studio.create("miele", "pet", "altro")                       # same name


def test_own_drawings_mirror_style_and_no_files_left_behind(ap):
    look, hub = ap
    with pytest.raises(Invalid):
        look.studio.create("Foto", "pet", files=[b"no"])
    assert len(look.characters.all("pet")) == 8                           # nothing saved with a bad file
    c = look.studio.create("Miele", "pet", files=[drawn()])
    assert c["sheet"] and not hub.jobs and c["frame"]["h"] < 80
    first = c["sheet"]
    c = look.studio.edit(c["id"], {"style": "drawn", "mirror": ["idle"], "name": "Miele II"})
    assert c["name"] == "Miele II" and c["scale"] < 1 and first not in hub.blobs
    c = look.studio.set_pose(c["id"], "sleep", [drawn(tail=30)])
    with pytest.raises(Invalid):
        look.studio.drop_pose(c["id"], "idle")
    c = look.studio.drop_pose(c["id"], "sleep")
    assert set(hub.blobs) == {c["sheet"], *c["pictures"]} and len(hub.blobs) == 2


@pytest.mark.api
def test_endpoints_and_tools(ap, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    look, hub = ap
    monkeypatch.setattr(main, "look", look)
    monkeypatch.setattr(main.kit, "hub", hub)
    c, png = TestClient(main.app), "data:image/png;base64," + base64.b64encode(drawn()).decode()
    own = c.post("/api/appearance/characters", json={"name": "Pip", "role": "pet", "pictures": [png]}).json()
    url = f"/api/appearance/characters/{own['id']}"
    assert c.get(f"/api/appearance/image/{own['poses']['idle'][0]}").json()["mime"] == "image/png"
    assert c.put(url + "/poses/run", json={"pictures": [png]}).json()["poses"]["run"]
    assert c.put(url + "/poses/dance", json={"pictures": [png]}).status_code == 422
    assert c.put(url, json={"style": "drawn"}).json()["style"] == "drawn"
    assert c.post(url + "/draw", json={"poses": ["sit"]}).json()["making"] == {"sit": "one"}
    assert c.delete(url + "/poses/run").status_code == 200
    made = c.post("/api/appearance/tools/create", json={"name": "Blu", "look": "a blue dragon"}).json()
    assert made["status"] == "drawing"
    rows = c.get("/api/appearance/tools/characters").json()["items"]
    assert {r["name"]: r["ready"] for r in rows if not r["builtin"]} == {"Pip": True, "Blu": False}
    assert c.post("/api/appearance/tools/delete", json={"character": "Pip"}).json()["asked"] and c.get(url.rsplit("/", 1)[0]).json()["drawable"]
    assert c.post("/api/appearance/tools/delete", json={"character": "Pip", "confirmed": True}).json()["deleted"]
    assert not hub.blobs


@pytest.mark.api
def test_stickers_for_the_chat(ap, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    look, hub = ap
    monkeypatch.setattr(main, "look", look)
    own = look.studio.create("Pip", "pet", files=[drawn()], style="drawn")
    c = TestClient(main.app)

    def ask(who, act):
        out = c.get(f"/api/appearance/sticker?who={who}&act={act}").json()
        raw = base64.b64decode(out["data_b64"])
        return Image.open(io.BytesIO(raw)), len(raw), out["mime"]
    for act in ("cheer", "facepalm", "sleep", "unknown"):
        im, size, mime = ask("assistant", act)
        assert im.format == "WEBP" and max(im.size) == 512 and size < 512_000 and mime == "image/webp"
    look.set_choice("webui", pet=own["id"])
    assert max(ask("pet", "sleep")[0].size) == 512
    look.set_choice("webui", pet="none")
    assert c.get("/api/appearance/sticker?who=pet&act=sleep").status_code == 404


# ── three review rounds (docs/work/2026-12-23-three-review-rounds) ────────────
def test_a_first_drawing_that_fails_is_told_and_a_deleted_one_is_not(ap):
    look, hub = ap
    c = look.studio.create("Miele", "pet", "gatto")
    look.image_done({"ref": hub.jobs[0]["ref"], "status": "failed", "error": "OOM"})
    assert [x for x in hub.calls if x[0] == "hermes"]
    look.characters.delete(c["id"])
    assert look.image_done({"ref": hub.jobs[0]["ref"], "status": "failed"}) == {"stored": False}
    look.studio._not_drawn(c["id"], "idle", "x")


def test_a_ready_sheet_can_be_drawn_and_takes_the_place_of_the_drawings(ap):
    look, hub = ap
    sheet = {"sheet": "b1", "frame": {"w": 32, "h": 32}, "animations": {"idle": {"row": 0, "frames": 1}}}
    c = look.characters.save({"name": "Foglio", "role": "pet", "look": "a fox", **sheet})
    with pytest.raises(Invalid):
        look.studio.draw(c["id"], ["run"])                                # the still one comes first
    look.studio.draw(c["id"])
    hub.ready(look, hub.jobs[-1])
    assert look.characters.get(c["id"])["poses"]["idle"]
    look.characters.save({**sheet, "sheet": "b2"}, c["id"])
    assert look.studio.edit(c["id"], {"name": "Altro"})["sheet"] == "b2"


def test_dates_and_colours_of_a_profile(ap):
    look, _ = ap
    p = look.save_profile({"name": "Mare", "when": {"from": "07-01", "to": "08-31"}, "palette": {"accent": "#112233"}})
    assert look.save_profile({"when": None}, p["id"])["when"] is None
    for bad in ({"when": {"from": "13-40", "to": "ab-cd"}}, {"when": {"from": "07-01", "to": ""}}, {"palette": {"accent": "red;x"}}):
        with pytest.raises(Invalid):
            look.save_profile(bad, p["id"])
