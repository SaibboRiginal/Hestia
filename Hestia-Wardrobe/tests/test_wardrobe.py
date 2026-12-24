"""Wardrobe: domain normalisers, suggestions, statistics, goal/reminder and the service over a fake Hub.

Markers: unit (engines + service), format (MCP tools, plugin manifest)
"""
import base64
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core import domain, stats, suggest  # noqa: E402
from hestia_common import photos  # noqa: E402
from app.core.domain import Invalid  # noqa: E402
from app.core.service import NotFound, Wardrobe  # noqa: E402
from app.core.store import Store, parse_dt  # noqa: E402


class FakeHub:
    """In-memory Archive (/api/wardrobe-store + /api/blobs) and a recorder for Hermes/Oracle calls."""

    def __init__(self):
        self.rows, self.seq, self.blobs, self.sent = {}, 0, {}, []

    def call(self, service, method, path, *, body=None, query=None, timeout=8):
        try:
            return 200, self.ok(service, method, path, body=body, query=query, timeout=timeout)
        except KeyError:
            return 404, {"detail": "not found"}

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        if service != "archive":
            self.sent.append((service, path, body))
            return {"ok": True}
        if path == "api/wardrobe-store/records":
            if method == "PUT":
                applied, stale = [], []
                for r in body["rows"]:
                    key = (r["kind"], r["id"])
                    old = self.rows.get(key)
                    if old and parse_dt(old["updated_at"]) > parse_dt(r["updated_at"]):
                        stale.append(old)
                        continue
                    self.seq += 1
                    self.rows[key] = {**r, "seq": self.seq}
                    applied.append({"kind": r["kind"], "id": r["id"], "seq": self.seq})
                return {"applied": applied, "stale": stale, "cursor": self.seq}
            since = int((query or {}).get("since_seq") or 0)
            return {"rows": sorted((r for r in self.rows.values() if r["seq"] > since), key=lambda r: r["seq"]),
                    "cursor": self.seq}
        if path == "api/blobs" and method == "POST":
            bid = f"b{len(self.blobs) + 1}"
            self.blobs[bid] = body
            return {"blob_id": bid, "size": len(body["data_base64"]), "deduped": False}
        if path.startswith("api/blobs/"):
            bid = path.split("/")[2]
            if method == "DELETE":
                self.blobs.pop(bid)
                return {"deleted": True}
            b = self.blobs[bid]
            return {"blob_id": bid, "mime": b["content_type"], "data_b64": b["data_base64"]}
        raise AssertionError(f"unexpected call {method} {path}")


SETTINGS: dict = {}


@pytest.fixture
def wd():
    SETTINGS.clear()
    hub = FakeHub()
    w = Wardrobe(Store(hub, min_refresh_seconds=0), hub, lambda key, default=None: SETTINGS.get(key, default),
                 tz="Europe/Rome")
    w.ensure_vocabularies()
    return w


def _basics(w):
    tee = w.save_piece({"name": "T-shirt bianca", "category": "tshirt", "colors": ["white"], "favorite": True})
    jeans = w.save_piece({"name": "Jeans blu", "category": "jeans", "colors": ["denim"]})
    sneak = w.save_piece({"name": "Sneakers bianche", "category": "sneakers", "colors": ["white"]})
    coat = w.save_piece({"name": "Cappotto cammello", "category": "coat", "colors": ["camel"], "seasons": ["autumn", "winter"]})
    return tee, jeans, sneak, coat


# ── domain ──────────────────────────────────────────────────────────────────
@pytest.mark.unit
def test_piece_subcategory_given_as_category():
    cats = {c["key"]: c for c in domain.DEFAULT_CATEGORIES}
    p = domain.piece({"name": "Camicia oxford", "category": "shirt"}, cats)
    assert (p["category"], p["subcategory"], p["kind"]) == ("top", "shirt", "garment")
    assert p["formality"] == 3 and p["seasons"] == list(domain.SEASONS)


@pytest.mark.unit
def test_piece_rejects_bad_input():
    cats = {c["key"]: c for c in domain.DEFAULT_CATEGORIES}
    with pytest.raises(Invalid):
        domain.piece({"name": "", "category": "shirt"}, cats)
    with pytest.raises(Invalid):
        domain.piece({"name": "X", "category": "spaceship"}, cats)
    with pytest.raises(Invalid):
        domain.piece({"name": "X", "category": "shirt", "status": "lost_in_space"}, cats)


@pytest.mark.unit
def test_wear_needs_something_and_no_future():
    today = date(2026, 10, 18)
    with pytest.raises(Invalid):
        domain.wear({}, {}, {}, today)
    with pytest.raises(Invalid):
        domain.wear({"piece_ids": ["a"], "date": "2026-10-19"}, {"a": {}}, {}, today)
    w = domain.wear({"outfit_id": "o"}, {"a": {}}, {"o": {"slots": [{"slot": "top", "piece_id": "a"}]}}, today)
    assert w["piece_ids"] == ["a"] and w["date"] == "2026-10-18"


@pytest.mark.unit
def test_photo_decode_limits():
    up = {"name": "x.jpg", "mime": "image/jpeg", "data_b64": base64.b64encode(b"abc").decode()}
    assert photos.decode(up, 1)[0] == b"abc"
    with pytest.raises(photos.PhotoError):
        photos.decode({**up, "mime": "application/pdf"}, 1)
    with pytest.raises(photos.PhotoError):
        photos.decode({**up, "data_b64": base64.b64encode(b"x" * 2048).decode()}, 0.001)


# ── suggestions ─────────────────────────────────────────────────────────────
@pytest.mark.unit
def test_season_and_warmth_band():
    assert suggest.season_of(date(2026, 1, 10)) == "winter"
    assert suggest.season_of(date(2026, 7, 10)) == "summer"
    assert suggest.warmth_band(30, "summer") == (1, 2)
    assert suggest.warmth_band(None, "winter")[0] >= 5


@pytest.mark.unit
def test_suggest_needs_a_coat_when_cold(wd):
    tee, jeans, sneak, coat = _basics(wd)
    out = wd.suggest(day="2026-01-10", temp_c=3, count=1)
    assert out["items"], out
    ids = {p["id"] for p in out["items"][0]["pieces"]}
    assert {tee["id"], jeans["id"], sneak["id"], coat["id"]} <= ids
    assert out["items"][0]["reasons"]


@pytest.mark.unit
def test_suggest_skips_laundry_and_recent(wd):
    tee, jeans, sneak, _ = _basics(wd)
    wd.save_piece({"status": "laundry"}, jeans["id"], partial=True)
    assert not wd.suggest(day="2026-07-10", temp_c=28)["items"]
    assert "hint" in wd.suggest(day="2026-07-10", temp_c=28)


@pytest.mark.unit
def test_italian_labels_become_vocabulary_keys(wd):
    """Bench run 2026-10-19: chat said «ufficio», the UI stores «office» — tags and the suggester must agree."""
    shirt = wd.save_piece({"name": "Camicia", "category": "shirt", "occasions": ["Ufficio", "gita"], "styles": "Elegante"})
    assert shirt["occasions"][0] == "office" and "gita" in shirt["occasions"]
    assert wd.vocab_keys("occasion", ["office"]) == ["office"]
    _basics(wd)
    assert wd.suggest(day="2026-01-10", temp_c=3, occasion="Ufficio")["occasion"] == "office"


# ── service ─────────────────────────────────────────────────────────────────
@pytest.mark.unit
def test_search_and_filters(wd):
    _basics(wd)
    assert [p["name"] for p in wd.pieces(q="bianc")["items"]] == ["Sneakers bianche", "T-shirt bianca"] or \
        {p["name"] for p in wd.pieces(q="bianc")["items"]} == {"Sneakers bianche", "T-shirt bianca"}
    assert wd.pieces(kind="shoes")["total"] == 1
    assert wd.pieces(season="summer")["total"] == 3


@pytest.mark.unit
def test_outfit_mark_once_per_day_and_undo(wd):
    tee, jeans, sneak, _ = _basics(wd)
    o = wd.save_outfit({"piece_ids": [tee["id"], jeans["id"], sneak["id"]], "favorite": True})
    assert [s["slot"] for s in o["slots"]] == ["top", "bottom", "shoes"]
    first = wd.mark_worn({"outfit_id": o["id"]})
    again = wd.mark_worn({"outfit_id": o["id"]})
    assert again.get("already") and wd.wears()["total"] == 1
    assert first["label"].endswith("indossato")
    assert wd.piece_detail(tee["id"])["wear_count"] == 1
    wd.quick_undo(o["id"])
    assert wd.wears()["total"] == 0
    with pytest.raises(NotFound):
        wd.quick_undo(o["id"])


@pytest.mark.unit
def test_quick_chips_favourites_then_suggestion(wd):
    tee, jeans, sneak, _ = _basics(wd)
    o = wd.save_outfit({"name": "Base", "piece_ids": [tee["id"], jeans["id"], sneak["id"]], "favorite": True})
    chips = wd.quick_chips()
    assert chips[0]["id"] == o["id"] and chips[0]["state"] == "todo"
    wd.quick_mark(o["id"])
    assert wd.quick_chips()[0]["state"] == "done"


@pytest.mark.unit
def test_goal_and_reminder_rules(wd):
    tee, jeans, sneak, _ = _basics(wd)
    assert wd.goal_progress() is None
    assert wd.reminder_decision()["why"] == "disabled"
    SETTINGS.update({"wardrobe.tracking.goal_times": 1, "wardrobe.tracking.goal_per": "day",
                     "wardrobe.reminder.enabled": True})
    assert wd.reminder_decision()["send"] is True
    wd.mark_reminder_sent()
    assert wd.reminder_decision()["why"] == "sent_today"      # one nudge a day
    wd.mark_worn({"piece_ids": [tee["id"], jeans["id"]]})
    g = wd.goal_progress()
    assert g["met"] and g["marked_today"]
    assert wd.reminder_decision()["why"] == "done_today"
    closes = [b for s, p, b in wd.hub.sent if s == "hermes"]
    assert closes and closes[-1]["payload"]["closes"] == "wardrobe.reminder"
    assert "_message" not in closes[-1]["payload"]


@pytest.mark.unit
def test_stats_forgotten_and_gaps(wd):
    tee, jeans, sneak, _ = _basics(wd)
    old = (wd.today() - timedelta(days=400)).isoformat()
    wd.save_piece({"last_worn_manual": old}, jeans["id"], partial=True)
    s = wd.stats()
    assert s["totals"]["garments"] == 3 and s["totals"]["shoes"] == 1
    assert jeans["id"] in [f["id"] for f in s["forgotten"]]
    assert any("pioggia" in g for g in s["gaps"])
    assert s["usage"]["has_marks"] is False


@pytest.mark.unit
def test_cost_per_wear():
    pieces = [{"id": "a", "name": "A", "kind": "garment", "category": "top", "status": "active",
               "purchase": {"price": 40}}]
    out = stats.compute(pieces, [], [{"date": "2026-10-01", "piece_ids": ["a"]}] * 4, {}, {}, date(2026, 10, 18), 180)
    assert out["usage"]["cost_per_wear"][0]["cost_per_wear"] == 10.0


@pytest.mark.unit
def test_photos_go_to_archive_blobs(wd):
    tee, *_ = _basics(wd)
    try:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1200, 900), (200, 30, 30)).save(buf, "JPEG")
        raw = base64.b64encode(buf.getvalue()).decode()
    except ModuleNotFoundError:                       # no Pillow: bytes are stored as they are
        raw = base64.b64encode(b"\xff\xd8\xff fake jpeg").decode()
    r = wd.add_photo("piece", tee["id"], {"name": "t.jpg", "mime": "image/jpeg", "data_b64": raw})
    assert len(wd.hub.blobs) == 3                     # original, medium, thumb
    assert r["item"]["photos"] == [r["photo_id"]]
    assert wd.photo_file(r["photo_id"], "thumb")["data_b64"]
    wd.remove_photo("piece", tee["id"], r["photo_id"])
    assert not wd.hub.blobs


@pytest.mark.unit
def test_packing_and_collection_check(wd):
    _basics(wd)
    c = wd.packing(name="Milano", date_from="2026-11-02", date_to="2026-11-04")
    assert c["piece_ids"] or c.get("items")
    some = (c["piece_ids"] or [i["id"] for i in c["items"]])[0]
    assert some in wd.toggle_check(c["id"], some)["checked"]
    # who tells the owner reads which garments go on which day, and that some days have none
    assert c["days"] == 3 and len(c["plan"]) <= 3 and all(x["day"] >= "2026-11-02" and x["pieces"] for x in c["plan"])


@pytest.mark.unit
def test_filters_in_the_owners_words(wd):
    """«cosa ho di bianco?» filtered the colour «bianco», the stored key is «white»: nothing found (2026-12-24)."""
    white = wd.save_piece({"name": "Camicia di lino", "category": "shirt", "colors": [{"key": "white"}]})
    wd.save_piece({"status": "laundry"}, white["id"], partial=True)
    for said in ("white", "bianco", "White"):
        assert [p["id"] for p in wd.pieces(color=said)["items"]] == [white["id"]], said
    assert wd.find_piece("la camicia in lino")["id"] == white["id"]


@pytest.mark.unit
def test_export_import_roundtrip(wd):
    _basics(wd)
    dump = wd.export()
    hub = FakeHub()
    other = Wardrobe(Store(hub, min_refresh_seconds=0), hub, lambda k, d=None: d)
    other.ensure_vocabularies()
    import json
    assert dump["filename"].endswith(".json")
    other.import_json(dump["text"])
    assert other.pieces()["total"] == 4


@pytest.mark.unit
def test_context_respects_budget(wd):
    _basics(wd)
    ctx = wd.context(budget=80)
    assert ctx["module"] == "wardrobe" and len(ctx["text"]) <= 80


# ── format: MCP tools and plugin manifest ───────────────────────────────────
@pytest.mark.format
def test_mcp_tools_and_manifest():
    from app import main
    tools = main._tools
    names = {t.name for t in tools}
    assert {"wardrobe_summary", "wardrobe_suggest", "wardrobe_log_worn", "wardrobe_delete"} <= names
    for t in tools:
        assert t.description and t.parameters["type"] == "object"
        assert t.path.startswith("/api/wardrobe/tools/")
    manifest = main.ui.manifest()
    assert manifest["module"] == "wardrobe"
    webui = manifest["clients"]["webui"]
    assert any(q["id"] == "worn" for q in webui.get("quick_action") or [])
    assert {"pieces", "outfit", "what-to-wear"} <= {p["id"] for p in webui["page"]}


@pytest.mark.unit
def test_reminder_day_is_the_local_day_near_midnight(wd):
    # Regression: timestamps are stored in UTC; at 00:20 in Rome the UTC date is still yesterday,
    # so "already sent today" compared the wrong day (CI red between 22:00 and 24:00 UTC).
    assert wd._local_day("2026-10-18T22:20:00+00:00") == "2026-10-19"
    assert wd._local_day("2026-10-18T12:00:00+00:00") == "2026-10-18"
    assert wd._local_day("2026-10-18") == "2026-10-18"


# ── daily recap piece (docs/work/2026-10-20-daily-recap) ─────────────
@pytest.mark.unit
def test_recap_lists_what_was_worn(wd):
    tee, jeans, *_ = _basics(wd)
    today = wd.today()
    assert wd.recap(today, today + timedelta(days=1)) == {"done": [], "note": ""}
    wd.mark_worn({"piece_ids": [tee["id"], jeans["id"]]})
    facts = wd.recap(today, today + timedelta(days=1))
    assert facts["done"][0]["text"].startswith("Indossato: ") and tee["name"] in facts["done"][0]["text"]


# ── weather (forecast from Hecate) ───────────────────────────────────────────
def _with_forecast(w, max_c=6, rain_prob=80):
    calls = []
    inner = w.hub.call

    def call(service, method, path, *, body=None, query=None, timeout=8):
        if service == "hecate":
            calls.append(query)
            days = [{"date": query["date_from"], "min_c": max_c - 6, "max_c": max_c, "rain_prob": rain_prob,
                     "rain_mm": 3, "condition": "pioggia", "icon": "rain"}]
            return 200, {"status": "ok", "place": {"label": "Casa · Milano"}, "days": days}
        return inner(service, method, path, body=body, query=query, timeout=timeout)
    w.hub.call = call
    return calls


@pytest.mark.unit
def test_suggest_uses_the_forecast_when_nothing_typed(wd):
    _basics(wd)
    calls = _with_forecast(wd, max_c=6)
    r = wd.suggest()
    assert r["weather"]["source"] == "forecast" and r["weather"]["temp_c"] == 6 and r["weather"]["rain"] is True
    assert r["temp_c"] == 6 and r["rain"] is True and calls
    typed = wd.suggest(temp_c=25, rain=False)
    assert typed["temp_c"] == 25 and typed["rain"] is False and "weather" not in typed
    assert len(calls) == 1                     # typed values: no forecast asked


@pytest.mark.unit
def test_suggest_without_forecast_behaves_as_before(wd):
    _basics(wd)
    r = wd.suggest()                           # FakeHub answers no forecast for hecate
    assert "weather" not in r and r["rain"] is False


@pytest.mark.unit
def test_packing_takes_the_trip_forecast(wd):
    _basics(wd)
    calls = _with_forecast(wd, max_c=4)
    d0 = wd.today() + timedelta(days=3)
    c = wd.packing(date_from=d0.isoformat(), date_to=(d0 + timedelta(days=2)).isoformat(), place="Roma")
    assert calls[-1]["place"] == "Roma" and calls[-1]["date_to"] == (d0 + timedelta(days=2)).isoformat()
    assert c["trip"]["weather"]["temp_c"] == 4


# ── reflection signals (hestia_common.signals_client) ───────────────────────
def _age(w, piece_id, days):
    """Pretend a piece was last changed ``days`` ago (laundry «da tanto» reads the piece's updated_at)."""
    row = w.store.rows[("piece", piece_id)]
    row["data"] = {**row["data"], "updated_at": (w.today() - timedelta(days=days)).isoformat() + "T08:00:00+00:00"}


@pytest.mark.unit
def test_signals_forgotten_laundry_repair_and_worn_metric(wd):
    tee, jeans, sneak, coat = _basics(wd)
    wd.save_piece({"last_worn_manual": (wd.today() - timedelta(days=90)).isoformat()}, jeans["id"], partial=True)
    wd.mark_worn({"piece_ids": [tee["id"], sneak["id"]]})
    wd.mark_worn({"piece_ids": [tee["id"]], "date": (wd.today() - timedelta(days=7)).isoformat()})
    socks = [wd.save_piece({"name": f"Felpa {i}", "category": "tshirt", "status": "laundry"}) for i in range(3)]
    for p in socks:
        _age(wd, p["id"], 10)
    wd.save_piece({"condition": "to_repair"}, coat["id"], partial=True)
    sigs, mets = wd.signals()
    by = {s["key"]: s for s in sigs}
    assert set(by) == {"forgotten", "laundry_backlog", "to_repair"}
    assert by["forgotten"]["metrics"]["count"] >= 1 and by["forgotten"]["page"] == "stats"
    assert by["laundry_backlog"]["severity"] == "warning" and by["laundry_backlog"]["metrics"]["count"] == 3
    assert by["to_repair"]["metrics"]["count"] == 1
    assert all(s["text"].startswith("Guardaroba") and "Wardrobe" not in s["text"] for s in sigs)
    assert len(mets) == 12 and {m["name"] for m in mets} == {"wardrobe.worn"} and mets[-1]["label"] == "Capi indossati"
    assert mets[-1]["value"] == 1 and mets[-2]["value"] == 1 and sum(m["value"] for m in mets) == 2


@pytest.mark.unit
def test_signals_quiet_without_marks_or_backlog(wd):
    _basics(wd)
    wd.save_piece({"name": "Felpa", "category": "tshirt", "status": "laundry"})     # fresh in laundry: fine
    sigs, mets = wd.signals()
    assert sigs == [] and len(mets) == 12 and all(m["value"] == 0 for m in mets)


@pytest.mark.unit
def test_context_topic_detail_and_unknown(wd):
    tee, jeans, *_ = _basics(wd)
    wd.save_piece({"last_worn_manual": (wd.today() - timedelta(days=90)).isoformat()}, jeans["id"], partial=True)
    normal = wd.context()
    detail = wd.context(topic="forgotten")
    assert set(detail) == {"module", "domain", "updated_at", "text"}
    assert "Jeans blu" in detail["text"] and "60+" in detail["text"]
    assert wd.context(topic="boh")["text"] == normal["text"]
    assert len(wd.context(budget=30, topic="forgotten")["text"]) <= 30


class _QuietSignals:
    """Stands in for the Signals publisher in API tests: counts ``changed()``, never touches the network."""

    def __init__(self):
        self.changes = 0

    def changed(self):
        self.changes += 1


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    hub = FakeHub()
    store = Store(hub, min_refresh_seconds=0)
    w = Wardrobe(store, hub, lambda key, default=None: SETTINGS.get(key, default), tz="Europe/Rome")
    w.ensure_vocabularies()
    monkeypatch.setattr(main, "hub", hub)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "wardrobe", w)
    monkeypatch.setattr(main, "signals", _QuietSignals())
    return TestClient(main.app), main, w


@pytest.mark.api
def test_api_writes_ask_signals_and_run_syncs(api, monkeypatch):
    c, main, w = api
    tee, jeans, *_ = _basics(w)
    assert c.post("/api/wardrobe/wears", json={"piece_ids": [tee["id"]]}).status_code == 200
    c.patch(f"/api/wardrobe/pieces/{jeans['id']}", json={"status": "to_repair"})
    assert main.signals.changes == 2
    assert "Jeans blu" in c.get("/api/module/context", params={"topic": "to_repair"}).json()["text"]
    assert c.get("/api/module/context", params={"topic": "x"}).json()["text"].startswith("Guardaroba: ")
    from hestia_common.signals_client import Signals
    calls = []

    def fake_call(self, method, path, *, body=None, query=None, timeout=10):
        calls.append((method, body))
        return {"rows": []} if method == "GET" else {"applied": []}
    monkeypatch.setattr(Signals, "_call", fake_call)
    monkeypatch.setattr(main, "signals", Signals("wardrobe", "wardrobe", evaluate=w.signals))
    out = c.post("/api/wardrobe/signals/run").json()
    assert out["signals"] == 1 and out["metrics"] == 12 and out["written"] == 13
    put = next(b for m, b in calls if m == "PUT")
    assert {r["id"] for r in put["rows"] if r["kind"] == "signal"} == {"wardrobe:to_repair"}
    job = next(r for r in main._agenda_rules() if r["key"] == "wardrobe.signals")
    assert "/api/wardrobe/signals/run" in str(job)


# ── photo sent in chat «aggiungi al guardaroba» (docs/work/2026-10-30-open-items) ──
def _chat_photo(wd, answer: str) -> str:
    """Oracle's vision answers ``answer``; returns the blob id of a photo sent in chat."""
    orig = wd.hub.ok

    def ok(service, method, path, **kw):
        if service == "oracle":
            return {"choices": [{"message": {"content": answer}}]}
        return orig(service, method, path, **kw)
    wd.hub.ok = ok
    try:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (600, 800), (140, 180, 230)).save(buf, "JPEG")
        raw = base64.b64encode(buf.getvalue()).decode()
    except ModuleNotFoundError:                       # no Pillow: bytes are stored as they are
        raw = base64.b64encode(b"\xff\xd8\xff fake jpeg").decode()
    return orig("archive", "POST", "api/blobs", body={"owner_module": "chat", "content_type": "image/jpeg",
                                                      "data_base64": raw})["blob_id"]


@pytest.mark.unit
def test_chat_photo_becomes_a_piece_with_its_photo(wd):
    bid = _chat_photo(wd, '{"name": "Camicia Oxford azzurra", "category": "shirt", "colors": ["light_blue"]}')
    out = wd.from_chat_photo(bid)
    assert out["handled"] is True and "Camicia Oxford azzurra" in out["text"] and out["piece_id"] not in out["text"]
    piece = wd.piece_detail(out["piece_id"])
    assert piece["subcategory"] == "shirt" and len(piece["photos"]) == 1
    assert "(Camicia; azzurro)" in out["text"]
    undo = out["undo"]                                   # «Undo» leaves nothing behind
    assert undo == {"method": "DELETE", "path": f"/api/wardrobe/pieces/{out['piece_id']}", "query": {"hard": "true"}}


@pytest.mark.unit
def test_chat_photo_not_recognised_asks_instead_of_saving(wd):
    bid = _chat_photo(wd, "non lo so")
    out = wd.from_chat_photo(bid)
    assert out["handled"] is True and "Dimmi cos'è" in out["text"]
    assert not wd.pieces()["items"] and out["read"] is False and "undo" not in out


@pytest.mark.format
def test_chat_photo_handler_declared():
    from app import main
    h = main.ATTACHMENT_HANDLERS[0]
    assert "image/jpeg" in h["mime"] and "wardrobe" in h["match"] and h["path"] == "/api/wardrobe/attachments" and h["about"]


@pytest.mark.unit
def test_search_in_the_owners_words(wd, monkeypatch):
    """Bench 2026-12-22: labels are English, so «camicia azzurro» found nothing; the assistant searches by code too."""
    from hestia_common import i18n
    monkeypatch.setattr(i18n, "current", lambda: "it")
    wd.save_piece({"name": "Oxford 12", "category": "shirt", "colors": ["light_blue"], "seasons": ["autumn"]})
    for words in ("camicia azzurro", "autunno oxford", "light_blue"):
        assert [p["name"] for p in wd.pieces(q=words)["items"]] == ["Oxford 12"], words


# ── start from an item (docs/work/2026-12-22-pages-redesign §3.1) ────────────
def _outfits_of(w):
    tee, jeans, sneak, coat = _basics(w)
    a = w.save_outfit({"name": "Bebop", "piece_ids": [tee["id"], jeans["id"], sneak["id"]], "occasions": ["office"],
                       "look": {"elegance": 4, "comfort": 9, "impact": None, "shoe": 3}, "weather": {"min_c": 4, "max_c": 14}})
    b = w.save_outfit({"name": "Espresso", "piece_ids": [tee["id"], jeans["id"], coat["id"]], "occasions": ["weekend"]})
    c = w.save_outfit({"name": "Solo", "piece_ids": [coat["id"]]})
    return tee, sneak, a, b, c


@pytest.mark.unit
def test_outfits_that_use_an_item(wd):
    tee, sneak, a, b, _c = _outfits_of(wd)
    assert {o["id"] for o in wd.outfits(piece=tee["id"])["items"]} == {a["id"], b["id"]}
    assert [o["id"] for o in wd.outfits(piece=sneak["id"])["items"]] == [a["id"]]
    assert wd.outfits(piece="nobody")["items"] == []


@pytest.mark.unit
def test_outfit_look_is_bounded_and_near_outfits_say_what_changes(wd):
    _t, _s, a, b, c = _outfits_of(wd)
    assert a["look"] == {"elegance": 4, "comfort": 5}
    near = wd.outfit_detail(a["id"])["near"]
    assert [(n["id"], n["changes"]) for n in near] == [(b["id"], ["Cappotto cammello"])]   # one item in common is not «near»
    assert wd.save_outfit({"look": {"elegance": None}}, a["id"], partial=True)["look"] == {}
    assert wd.outfit_detail(c["id"])["near"] == []


@pytest.mark.unit
def test_shop_photo_is_framed_and_a_real_photo_is_left_alone():
    pil = pytest.importorskip("PIL.Image")
    shop = pil.new("RGB", (400, 600), (245, 245, 245))
    shop.paste((30, 40, 80), (150, 100, 250, 500))
    out = photos.frame(shop)
    assert out.width == out.height == int(400 * 1.14)
    real = pil.new("RGB", (400, 600), (120, 110, 100))
    assert photos.frame(real) is real


@pytest.mark.parametrize("text, price", [("49,90", 49.9), ("1.250 €", 1250), ("1.250,50", 1250.5), (49.9, 49.9), ("", None)])
def test_a_price_as_it_is_typed(text, price):
    from app.core import domain
    assert domain._float(text) == price


@pytest.mark.unit
def test_an_item_changes_category_with_its_type_and_in_the_owners_words(wd):
    p = wd.save_piece({"name": "Adidas", "category": "tshirt"})
    p = wd.save_piece({"category": "sneakers"}, p["id"], partial=True)
    assert (p["kind"], p["category"], p["subcategory"]) == ("shoes", "shoes", "sneakers")
    p = wd.save_piece({"category": "bottom"}, p["id"], partial=True)
    assert (p["kind"], p["category"], p["subcategory"]) == ("garment", "bottom", "")
    q = wd.save_piece({"name": "Oxford", "category": "camicia", "colors": ["azzurro"], "pattern": "A righe"})
    assert q["subcategory"] == "shirt" and q["colors"][0]["key"] == "light_blue" and q["pattern"] == "striped"


@pytest.mark.unit
def test_an_outfit_survives_a_deleted_item_and_stars_can_be_taken_away(wd):
    tee, jeans, sneak, _ = _basics(wd)
    o = wd.save_outfit({"piece_ids": [tee["id"], jeans["id"], sneak["id"]], "rating": 4})
    wd.delete_piece(sneak["id"], hard=True)
    assert wd.save_outfit({"favorite": True}, o["id"], partial=True)["complete"] is False
    assert wd.save_outfit({"rating": None}, o["id"], partial=True)["rating"] is None
    assert wd.delete_outfit(o["id"])["archived"]


@pytest.mark.unit
def test_the_same_items_twice_in_a_day_are_one_mark(wd):
    tee, jeans, *_ = _basics(wd)
    chip = "s:" + ",".join(sorted([tee["id"], jeans["id"]]))
    wd.quick_mark(chip)
    assert wd.quick_mark(chip).get("already") and wd.wears()["total"] == 1
    assert wd.quick_undo(chip)["deleted"] and wd.wears()["total"] == 0


@pytest.mark.unit
def test_a_photo_of_another_item_is_never_removed(wd):
    tee, jeans, *_ = _basics(wd)
    with pytest.raises(NotFound):
        wd.remove_photo("piece", tee["id"], "photo-of-the-jeans")


@pytest.mark.unit
def test_a_broken_row_of_a_file_does_not_break_the_wardrobe(wd):
    out = wd.import_json('{"data": {"taxonomy": [], "piece": [{"id": "a"}, {"id": "b", "name": "Polo", "category": "polo"}], '
                         '"wear": [{"id": "w", "date": "ieri", "piece_ids": ["b"]}, {"id": "x", "date": "2026-01-02", "piece_ids": ["gone"]}]}}')
    assert out["imported"]["piece"] == 1 and out["imported"]["wear"] == 1
    assert [p["name"] for p in wd.pieces()["items"]] == ["Polo"] and wd.stats()["totals"]["pieces"] == 1


@pytest.mark.unit
def test_a_label_in_another_alphabet_keeps_a_key():
    from app.core import domain
    assert [v["key"] for v in domain.vocabulary("style", [{"label": "Праздник"}, {"label": "Più caldo"}])] == ["праздник", "piu_caldo"]
