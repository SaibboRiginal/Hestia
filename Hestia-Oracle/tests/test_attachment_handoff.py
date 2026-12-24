"""Chat attachments handed to the module that declares them (generic: Oracle knows no domain).

Markers: unit
"""
import json
from unittest.mock import MagicMock

import pytest

from core.document.analyser import DocumentAnalyser
from core.document.handoff import AttachmentHandoff

pytestmark = pytest.mark.unit

_SERVICES = {"services": [
    {"name": "plutus", "capabilities": {"attachment_handlers": [
        {"mime": ["application/pdf"], "match": ["lista movimenti", "saldo finale", "iban"], "min_hits": 2,
         "path": "/api/finance/attachments", "label": "Estratto conto"}]}},
    {"name": "scout", "capabilities": {}}]}


def _hub(handled=True):
    hub = MagicMock()
    hub.hub_get.return_value = _SERVICES
    hub.post.return_value = {"status_code": 200, "payload": {"blob_id": "abc"}}
    hub.route_to_service.return_value = (True, {"handled": handled, "text": "Li registro? (import_id imp_1)",
                                                "import_id": "imp_1"})
    return hub


def test_matches_by_text_hits_or_message_word():
    h = AttachmentHandoff(_hub()).handlers()[0]
    assert h["service"] == "plutus"
    assert AttachmentHandoff.matches(h, "application/pdf", "Lista movimenti ... Saldo finale 10,00", "")
    assert not AttachmentHandoff.matches(h, "application/pdf", "solo lista movimenti", "")
    assert AttachmentHandoff.matches(h, "application/pdf", "", "ecco la lista movimenti di ottobre")
    assert not AttachmentHandoff.matches(h, "image/png", "lista movimenti saldo finale", "")


def test_run_stores_blob_and_hands_id():
    hub = _hub()
    ho = AttachmentHandoff(hub)
    out = ho.run(ho.handlers()[0], file_bytes=b"%PDF-1.4", mime="application/pdf", filename="m.pdf",
                 message="", session_id="s1")
    assert out["import_id"] == "imp_1" and out["blob_id"] == "abc"
    assert hub.post.call_args[0][1]["owner_module"] == "chat"
    svc, path, method = hub.route_to_service.call_args[0]
    assert (svc, path, method) == ("plutus", "/api/finance/attachments", "POST")
    assert hub.route_to_service.call_args[1]["body"]["blob_id"] == "abc"


def _analyser(hub):
    analyst = MagicMock()
    analyst.ask_with_attachment.return_value = "analisi normale"
    return DocumentAnalyser(hub_client=hub, archiver=MagicMock(), analyst=analyst,
                            style_contract_fn=lambda: ""), analyst


def _final(lines):
    return [json.loads(l) for chunk in lines for l in chunk.splitlines() if l.strip()][-1]


def test_analyser_uses_handoff(monkeypatch):
    monkeypatch.setattr("core.document.analyser.extract_text", lambda b, m: "Lista movimenti\nSaldo finale 1,00")
    an, analyst = _analyser(_hub())
    final = _final(an.analyse(b"%PDF-1.4", "application/pdf", "", "s1", filename="m.pdf"))
    assert "import_id imp_1" in json.dumps(final) and not analyst.ask_with_attachment.called


def test_analyser_falls_back_when_module_declines(monkeypatch):
    monkeypatch.setattr("core.document.analyser.extract_text", lambda b, m: "Lista movimenti\nSaldo finale 1,00")
    an, analyst = _analyser(_hub(handled=False))
    final = _final(an.analyse(b"%PDF-1.4", "application/pdf", "", "s1", filename="m.pdf"))
    assert "analisi normale" in json.dumps(final) and analyst.ask_with_attachment.called


# ── photos to the right place (docs/work/2026-12-24-photos-to-the-right-place) ─────────────────────────────
import base64  # noqa: E402

from core.document.filing import Filing, asks_something  # noqa: E402


class _House:
    """Hub, Archive and two areas: a place for receipts (its fields read by Oracle) and one for clothes."""

    def __init__(self, unreadable=False, undo_ok=True):
        self.records, self.blobs, self.calls, self.unreadable, self.undo_ok = {}, {}, [], unreadable, undo_ok

    def hub_get(self, *_a, **_kw):
        return {"services": [
            _SERVICES["services"][0] | {"capabilities": {"attachment_handlers": [
                *_SERVICES["services"][0]["capabilities"]["attachment_handlers"],
                {"mime": ["image/jpeg"], "about": "a receipt", "fields": '"total"', "path": "/api/finance/receipts"}]}},
            {"name": "wardrobe", "capabilities": {"attachment_handlers": [
                {"mime": ["image/jpeg"], "about": "a garment", "match": ["nuovo capo"], "path": "/api/wardrobe/attachments"}]}}]}

    def post(self, path, body, **_kw):
        if path == "/blobs":
            bid = next((k for k, v in self.blobs.items() if v == body["data_base64"]), f"b{len(self.blobs) + 1}")
            self.blobs[bid] = body["data_base64"]
            return {"payload": {"blob_id": bid}}
        return {}

    def delete(self, path, **_kw):
        self.blobs.pop(path.split("/")[-1], None)

    def route_to_service(self, service, path, method, body=None, query=None, **_kw):
        self.calls.append((service, method, path, body))
        if path == "api/oracle-store/records":
            if method == "PUT":
                for r in body["rows"]:
                    self.records[r["id"]] = r
                return True, {}
            rows = [r for r in self.records.values() if not r["deleted"] and all(
                not (query or {}).get(q) or r[k] == query[q] for q, k in (("ids", "id"), ("ref_id", "ref_id")))]
            if query.get("at_to"):
                rows = [r for r in rows if r["at"] < query["at_to"]]
            return True, {"rows": sorted(rows, key=lambda r: r["at"], reverse=query.get("order") == "-at")}
        if service == "archive":
            bid = path.split("/")[2]
            return bid in self.blobs, {"data_b64": self.blobs.get(bid)}
        if method == "DELETE":
            return self.undo_ok, {}
        if self.unreadable:
            return True, {"handled": True, "read": False, "text": "Non leggo"}
        n = sum(1 for c in self.calls if c[0] == service and c[1] == "POST")
        return True, {"handled": True, "text": f"Messo in {service}", "title": f"cosa {n}",
                      "undo": {"method": "DELETE", "path": f"/api/{service}/{n}"}}


def _photo(house, answer, words="", mime="image/jpeg"):
    analyst = MagicMock()
    analyst.ask_with_attachment.side_effect = lambda **kw: (
        answer if "Choose where it goes" in kw["user_message"] else '{"total": 12.5}' if "Copy what is written" in kw["user_message"]
        else "analisi normale")
    an = DocumentAnalyser(hub_client=house, archiver=MagicMock(), analyst=analyst, style_contract_fn=lambda: "")
    out = [json.loads(l) for chunk in an.analyse(b"jpg", mime, words or "Describe this image.", "s1", filename="f.jpg", own_words=words)
           for l in chunk.splitlines() if l.strip()]
    final = next(f["reply"] for f in out if f["type"] == "final")
    return an, final, next((f["items"][0] for f in out if f["type"] == "changes"), None), analyst


def test_photo_without_words_goes_to_its_area_with_undo_and_other_places():
    house = _House()
    an, final, change, _ = _photo(house, '{"place": "plutus", "sure": true}')
    body = next(b for s, m, p, b in house.calls if p == "/api/finance/receipts")
    assert final == "Messo in plutus" and body["fields"] == {"total": 12.5}
    assert change["undo"]["tool"] == "file_undo" and [p["args"]["place"] for p in change["places"]] == ["wardrobe"]
    ok, out = an.filing.undo(**change["undo"]["args"])
    assert ok and ("plutus", "DELETE", "api/plutus/1", None) in house.calls and not house.blobs
    assert an.filing.undo()[0] is False                                     # twice: nothing left to undo


def test_move_writes_there_before_taking_away_here():
    house = _House()
    an, _, change, _ = _photo(house, '{"place": "wardrobe", "sure": true}')
    ok, out = an.filing.move(place="Expenses")                              # «no, it's an expense»: the last file
    assert ok and out["message"] == "Messo in plutus" and out["change"]["undo"]["tool"] == "file_undo"
    did = [(s, m) for s, m, p, _b in house.calls if s in ("plutus", "wardrobe")]
    assert did == [("wardrobe", "POST"), ("plutus", "POST"), ("wardrobe", "DELETE")] and len(house.blobs) == 1
    assert an.filing.move(place="cucina")[0] is False


def test_a_move_that_cannot_be_read_leaves_the_file_where_it_was():
    house = _House()
    an, _, change, _ = _photo(house, '{"place": "wardrobe", "sure": true}')
    house.unreadable = True
    assert an.filing.move(place="plutus")[0] is False
    assert not [c for c in house.calls if c[1] == "DELETE"] and house.blobs    # same bytes: the copy is still needed
    house.unreadable = False
    assert an.filing.move(place="plutus")[0] is True


def test_not_sure_answers_and_asks_where():
    house = _House()
    an, final, change, _ = _photo(house, '{"place": "plutus", "sure": false}')
    assert final == "analisi normale" and change["undo"] is None and len(change["places"]) == 2
    assert not [c for c in house.calls if c[0] in ("plutus", "wardrobe")]
    assert an.filing.move(**change["places"][1]["args"])[0] is True


@pytest.mark.parametrize("answer", ['{"place": "none", "sure": true}', "boh", '{"place": "cucina", "sure": true}', "[1]"])
def test_a_view_or_a_strange_answer_is_described_as_always(answer):
    house = _House()
    _, final, change, _ = _photo(house, answer)
    assert final == "analisi normale" and change is None and not house.blobs


def test_a_question_about_a_photo_files_nothing():
    house = _House()
    _, final, change, analyst = _photo(house, '{"place": "wardrobe", "sure": true}', words="Ti piace questa giacca?")
    assert final == "analisi normale" and change is None and analyst.ask_with_attachment.call_count == 1
    assert asks_something("cosa ne dici?") and not asks_something("scontrino")


def test_unreadable_there_falls_back_unless_the_owner_named_the_place():
    house = _House(unreadable=True)
    assert _photo(house, '{"place": "wardrobe", "sure": true}')[1] == "analisi normale" and not house.blobs
    _, final, change, _ = _photo(house, "", words="nuovo capo")
    assert final == "Non leggo" and change is None and not house.blobs


def test_the_same_photo_twice_keeps_the_copy_until_the_last_undo():
    house = _House()
    an, *_ = _photo(house, '{"place": "wardrobe", "sure": true}')
    an, *_ = _photo(house, '{"place": "wardrobe", "sure": true}')
    assert len(house.blobs) == 1
    assert an.filing.undo()[0] and len(house.blobs) == 1
    assert an.filing.undo()[0] and not house.blobs


def test_undo_that_fails_is_said_and_can_be_tried_again():
    house = _House(undo_ok=False)
    an, *_ = _photo(house, '{"place": "wardrobe", "sure": true}')
    assert an.filing.undo()[0] is False and house.blobs
    house.undo_ok = True
    assert an.filing.undo()[0] is True


def test_the_copy_of_an_old_filing_goes_away():
    house = _House()
    an, *_ = _photo(house, '{"place": "wardrobe", "sure": true}')
    for r in house.records.values():
        r["at"] = "2020-01-01T00:00:00+00:00"
    house.blobs["other"] = base64.b64encode(b"x").decode()
    an.filing._tidy()
    assert list(house.blobs) == ["other"] and not [r for r in house.records.values() if not r["deleted"]]


@pytest.mark.unit
def test_every_tool_can_be_reached_by_the_buttons():
    """A tool without a path is «Unknown tool» for the site and Telegram: «Undo» and «Change place» did nothing."""
    import re
    from pathlib import Path
    source = Path(__file__).parents[1].joinpath("app", "main.py").read_text(encoding="utf-8")
    routes = set(re.findall(r'@app\.(?:get|post|put|patch|delete)\("([^"]+)"', source))
    for block in source.split("MCPTool(")[1:]:
        name = re.search(r'name="([\w.]+)"', block)
        path = re.search(r'path="([^"]+)"', block[:4000])
        assert name and path, block[:120]
        if name.group(1).startswith("file_"):
            assert path.group(1) in routes
