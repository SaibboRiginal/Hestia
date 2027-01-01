"""Clean and to wash, items worn in the place of others, the brand first (docs/work/2027-01-01-wardrobe-items-and-links §3.3-3.5).

Markers: unit
"""
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))      # the fixture of test_wardrobe
from test_wardrobe import wd  # noqa: E402,F401

from app.core import domain  # noqa: E402

pytestmark = pytest.mark.unit


def _piece(w, name, category, **more):
    return w.save_piece({"name": name, "category": category, **more})


def _state(w, p):
    return w.piece_detail(p["id"])["wash"]


def _worn(w, p, days_ago=0):
    return w.mark_worn({"piece_ids": [p["id"]], "date": (w.today() - timedelta(days=days_ago)).isoformat()})


def test_worn_to_its_limit_then_washed_and_undone(wd):
    shirt, knit, shoes = _piece(wd, "Shirt", "shirt"), _piece(wd, "Jumper", "sweater"), _piece(wd, "Boots", "boots")
    for p in (shirt, knit, shoes):
        _worn(wd, p)
    assert [_state(wd, p)["state"] for p in (shirt, knit, shoes)] == ["to_wash", "worn", "clean"]
    assert [p["id"] for p in wd.pieces(status="to_wash")["items"]] == [shirt["id"]]
    out = wd.washed([shirt["id"]])
    assert _state(wd, shirt) == {"state": "clean", "uses": 0, "limit": 1} and wd.to_wash() == []
    wd.unwashed(out["undo"])
    assert _state(wd, shirt)["state"] == "to_wash"


def test_a_wear_of_before_the_wash_told_late_does_not_dirty_it(wd):
    shirt = _piece(wd, "Shirt", "shirt")
    wd.washed([shirt["id"]])
    _worn(wd, shirt, days_ago=1)
    assert _state(wd, shirt)["state"] == "clean"
    _worn(wd, shirt)                                             # today, after the wash
    assert _state(wd, shirt)["state"] == "to_wash"


def test_back_from_the_laundry_is_clean(wd):
    shirt = _piece(wd, "Shirt", "shirt")
    _worn(wd, shirt)
    wd.save_piece({"status": "laundry"}, shirt["id"], partial=True)
    assert _state(wd, shirt)["state"] == "laundry"
    wd.save_piece({"status": "active"}, shirt["id"], partial=True)
    assert _state(wd, shirt)["state"] == "clean"


def test_how_many_times_is_of_the_item_then_of_its_category(wd):
    knit = _piece(wd, "Jumper", "sweater")
    _worn(wd, knit)
    values = [{**v, **({"wash_after": 1} if v["key"] == "sweater" else {})} for v in wd.vocab("category")]
    wd.set_vocabulary("category", values)
    assert _state(wd, knit) == {"state": "to_wash", "uses": 1, "limit": 1}
    wd.save_piece({"wash_after": 0}, knit["id"], partial=True)   # never
    assert _state(wd, knit)["state"] == "clean"
    wd.save_piece({"wash_after": None}, knit["id"], partial=True)   # as its category again
    assert _state(wd, knit)["limit"] == 1


def test_an_item_to_wash_is_suggested_last_and_says_so(wd):
    a, b = _piece(wd, "Shirt A", "shirt"), _piece(wd, "Shirt B", "shirt")
    _piece(wd, "Chinos", "chinos"), _piece(wd, "Shoes", "sneakers")
    _worn(wd, a, days_ago=6)
    first = wd.suggest(count=1, temp_c=20, rain=False)["items"][0]
    assert b["id"] in [x["id"] for x in first["pieces"]]
    wd.save_piece({"status": "stored"}, b["id"], partial=True)
    only = wd.suggest(count=1, temp_c=20, rain=False)["items"][0]
    assert any("Shirt A" in r for r in only["reasons"])


def test_an_item_worn_in_the_place_of_another_has_its_outfits(wd):
    beige = _piece(wd, "Jumper beige", "sweater", brand="Maker", model="Polo Collar")
    black = _piece(wd, "Jumper black", "sweater", brand="Maker", model="polo collar")
    chinos = _piece(wd, "Chinos", "chinos")
    o = wd.save_outfit({"name": "Riviera", "piece_ids": [beige["id"], chinos["id"]]})
    d = wd.piece_detail(black["id"])
    assert d["outfits"] == [] and [x["name"] for t in d["twins"] for x in t["outfits"]] == ["Riviera"]
    wd.save_outfit({"alternatives": [{"for": beige["id"], "piece_id": black["id"]}]}, o["id"], partial=True)
    d = wd.piece_detail(black["id"])
    assert [(x["name"], x["instead_of"]) for x in d["outfits"]] == [("Riviera", "Maker Jumper beige")] and d["twins"][0]["outfits"] == []
    found = wd.outfits(piece=black["id"])["items"]
    row = next(r for r in found[0]["pieces"] if r["id"] == beige["id"])
    assert [a["id"] for a in row["alternatives"]] == [black["id"]]
    # Its place is gone: so is the alternative. An item already in the outfit is not one.
    kept = wd.save_outfit({"slots": [s for s in found[0]["slots"] if s["piece_id"] != beige["id"]]}, o["id"], partial=True)
    assert kept["alternatives"] == []


def test_the_brand_comes_first(wd):
    assert domain.called({"brand": "Felix", "name": "Polo"}) == "Felix Polo"
    assert domain.called({"brand": "Felix", "name": "FELIX Polo"}) == "FELIX Polo" and domain.called({"name": "Polo"}) == "Polo"
    for brand, name in (("Zed", "Alpha"), ("", "Aaa"), ("Abe", "Zulu")):
        _piece(wd, name, "shirt", brand=brand)
    assert [p["name"] for p in wd.pieces(sort="name")["items"]] == ["Zulu", "Alpha", "Aaa"]
    assert wd.find_piece("Zed Alpha")["name"] == "Alpha"


def test_a_category_of_the_owner_with_its_picture_takes_the_items(wd):
    a = wd.save_piece({"name": "Long sleeve tee", "category": "tshirt"})
    rows = [*wd.vocab("category"), {"label": "Long sleeves", "parent": "top", "kind": "garment", "slot": "top", "picture": a["id"]}]
    mine = next(c for c in wd.set_vocabulary("category", rows) if c["label"] == "Long sleeves")
    assert mine["picture"] == a["id"]
    wd.bulk([a["id"]], {"category": mine["key"]})
    p = wd.piece_detail(a["id"])
    assert (p["category"], p["subcategory"]) == ("top", mine["key"])
