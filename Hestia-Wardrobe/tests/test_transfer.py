"""Export / import of the wardrobe with photos (Archive blobs): files travel only on request, ids are remapped.
SPEC docs/work/2026-10-20-import-export.

Markers: unit
"""
import base64
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core.service import Wardrobe  # noqa: E402
from app.core.store import Store  # noqa: E402
from hestia_common.module_kit import HubError  # noqa: E402
from hestia_common.transfer import StoreSection, Transfer, TransferError  # noqa: E402
from tests.test_wardrobe import FakeHub  # noqa: E402

pytestmark = pytest.mark.unit


class BlobHub(FakeHub):
    """FakeHub + blob meta (owner check) and new ids that differ between two Hestia."""

    def __init__(self, prefix):
        super().__init__()
        self.prefix = prefix

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        if service == "archive" and path == "api/blobs" and method == "POST":
            bid = f"{self.prefix}{len(self.blobs) + 1}"
            self.blobs[bid] = body
            return {"blob_id": bid}
        if service == "archive" and path.startswith("api/blobs/") and path.endswith("/meta"):
            b = self.blobs.get(path.split("/")[2])
            if b is None:
                raise HubError(404, "blob not found")
            return {"blob_id": path.split("/")[2], "owner_module": b["owner_module"], "content_type": b["content_type"],
                    "meta": b.get("meta") or {}}
        return super().ok(service, method, path, body=body, query=query, timeout=timeout)


def _hestia(prefix):
    hub = BlobHub(prefix)
    store = Store(hub, min_refresh_seconds=0)
    w = Wardrobe(store, hub, lambda key, default=None: default, tz="Europe/Rome")
    w.ensure_vocabularies()
    t = Transfer("wardrobe", hub, sections=[
        StoreSection("pieces", "Capi", store, ["piece"], depends_on=["vocabularies", "photos"]),
        StoreSection("vocabularies", "Vocabolari", store, ["taxonomy"]),
        StoreSection("photos", "Foto", store, ["photo"], file_fields=["original", "medium", "thumb"]),
    ])
    return w, t


def test_photos_travel_only_on_request_and_are_remapped():
    cloud, ct = _hestia("c")
    tee = cloud.save_piece({"name": "T-shirt bianca", "category": "tshirt", "colors": ["white"]})
    try:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (400, 300), (200, 30, 30)).save(buf, "JPEG")
        raw = base64.b64encode(buf.getvalue()).decode()
    except ModuleNotFoundError:                       # no Pillow: bytes are stored as they are
        raw = base64.b64encode(b"\xff\xd8\xff fake jpeg").decode()
    cloud.add_photo("piece", tee["id"], {"name": "t.jpg", "mime": "image/jpeg", "data_b64": raw})

    light = ct.export({"pieces": {"keys": [f"piece:{tee['id']}"]}})
    assert "photos" not in light["sections"] and light["files"] == []

    full = json.loads(json.dumps(ct.export({"pieces": {"keys": [f"piece:{tee['id']}"]}}, include_files=True)))
    assert len(full["sections"]["photos"]["records"]) == 1 and len(full["files"]) == 3
    files = [ct.file_get(f) for f in full["files"]]

    home, ht = _hestia("h")
    mapping = {}
    for f in files:
        out = ht.file_put(f)
        mapping[out["old_id"]] = out["new_id"]
    assert all(v.startswith("h") for v in mapping.values())
    ht.import_(full, mode="merge", dry_run=False, files_map=mapping)
    photo = home.store.items("photo")[0]
    assert {photo["original"], photo["medium"], photo["thumb"]} == set(mapping.values())
    assert home.store.data("piece", tee["id"])["photos"] == [photo["id"]]


def test_file_of_another_module_is_refused():
    cloud, ct = _hestia("c")
    cloud.hub.blobs["x1"] = {"owner_module": "hygieia", "content_type": "image/png", "data_base64": "AA=="}
    with pytest.raises(TransferError):
        ct.file_get("x1")


def _with_photo(prefix, **section):
    hub = BlobHub(prefix)
    store = Store(hub, min_refresh_seconds=0)
    t = Transfer("wardrobe", hub, sections=[StoreSection("photos", "Photos", store, ["photo"], file_fields=["original", "all"], **section)])
    bid = hub.ok("archive", "POST", "api/blobs", body={"owner_module": "wardrobe", "content_type": "image/jpeg", "data_base64": "eA=="})["blob_id"]
    store.upsert("photo", "p1", {"name": "one", "original": bid, "all": [bid]})
    return store, t


def test_going_back_after_a_replace_brings_the_photos_back():
    store, t = _with_photo("c")
    before = t.export(restore_point=True)
    assert before["files"] == [] and len(before["sections"]["photos"]["records"]) == 1
    t.import_({"sections": {"photos": {"schema": 1, "records": []}}}, mode="replace", dry_run=False)
    assert store.items("photo") == []
    t.import_(json.loads(json.dumps(before)), mode="replace", dry_run=False)
    assert store.items("photo")[0]["original"] == "c1"


def test_a_section_that_makes_sense_without_photos_always_leaves():
    _, t = _with_photo("c")
    assert "photos" not in t.export()["sections"]
    _, t = _with_photo("c", optional_files=True)
    light = json.loads(json.dumps(t.export()))
    assert light["files"] == [] and len(light["sections"]["photos"]["records"]) == 1
    other, ot = _with_photo("h")
    other.delete("photo", "p1")
    light["sections"]["photos"]["records"][0]["updated_at"] = "2099-01-01T00:00:00+00:00"
    ot.import_(light, mode="merge", dry_run=False)
    got = other.items("photo")[0]
    assert got["name"] == "one" and got["original"] is None and got["all"] == []
