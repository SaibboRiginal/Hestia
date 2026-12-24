"""Calliope (Documenti): HTML → blocks, PDF/Word/Excel with themes, final check, blobs, endpoints. Markers: unit, api"""
import base64
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, NotFound, Store

from app.core.parse import parse, text_of
from app.core.render import THEMES, check, render
from app.core.service import Documents, filename

pytestmark = pytest.mark.unit

HTML = ("<h1>Riepilogo</h1><p>Ciao <b>Marko</b>, il <i>mese</i> è chiuso.</p><ol><li>Affitto</li><li>Spesa</li></ol>"
        "<h2>Ottobre</h2><table><tr><th>Voce</th><th>Euro</th></tr><tr><td>Affitto</td><td>650,00</td></tr></table>")


def test_parse_blocks():
    blocks = parse(HTML)
    assert [b["type"] for b in blocks] == ["h", "p", "list", "h", "table"]
    assert blocks[1]["runs"][1] == ("Marko", True, False) and blocks[2]["ordered"] is True
    assert "650,00" in text_of(blocks)
    assert [b["type"] for b in parse("uno\n\ndue")] == ["p", "p"]


@pytest.mark.parametrize("fmt", ["pdf", "docx", "xlsx"])
@pytest.mark.parametrize("theme", list(THEMES))
def test_every_format_and_theme_passes_the_check(fmt, theme):
    data = render(fmt, parse(HTML), "Spese di ottobre", theme)
    verdict = check(fmt, data, "Spese di ottobre", ["Affitto"])
    assert verdict["ok"], verdict
    assert not check(fmt, data, "Spese di ottobre", ["Bolletta inesistente"])["ok"]


def test_create_keeps_blob_and_record():
    hub = FakeArchive()
    docs = Documents(Store(hub, "office-store", min_refresh_seconds=0), hub)
    out = docs.create("Lettera al condominio", "<p>Gentile amministratore,</p><p>scrivo per...</p>", "docx",
                      must_contain=["amministratore"])
    assert out["created"] and out["name"] == "Lettera-al-condominio.docx" and hub.blobs
    d, data = docs.file(out["id"])
    assert data.startswith(b"PK") and docs.list()[0]["title"] == "Lettera al condominio"
    bad = docs.create("Nota", "<p>testo</p>", "pdf", must_contain=["non c'è"])
    assert bad["created"] is False and "non c'è" in bad["error"]
    with pytest.raises(Invalid):
        docs.create("Nota", "", "pdf")
    docs.delete(out["id"])
    assert not hub.blobs and filename("Ciao/ mondo!", "pdf") == "Ciao-mondo.pdf"


@pytest.mark.api
def test_endpoints_and_tool(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    hub = FakeArchive()
    monkeypatch.setattr(main, "docs", Documents(Store(hub, "office-store", min_refresh_seconds=0), hub))
    c = TestClient(main.app)
    out = c.post("/api/office/tools/create", json={"title": "Tabella", "html": HTML, "format": "xlsx"}).json()
    assert out["created"] and out["display"]["files"][0]["mime"].endswith("sheet")
    r = c.get(f"/api/office/{out['id']}/file")
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert c.get("/api/office").json()["items"][0]["format"] == "xlsx"
    assert base64.b64decode(hub.blobs[out["display"]["files"][0]["blob_id"]]["data_b64"]) == r.content


# ── file explorer (docs/work/2026-12-22-pages-redesign §3.2) ─────────────────
def _docs():
    hub = FakeArchive()
    return hub, Documents(Store(hub, "office-store", min_refresh_seconds=0), hub)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_folders_hold_documents_and_folders():
    _, docs = _docs()
    visits = docs.folder_by_path("House / Visits")
    assert docs.folder_by_path("house/visits") == visits                       # made once, whatever the case
    d = docs.create("Questions", "<p>roof</p>", "docx", folder="House / Visits")
    up = docs.upload("plan.txt", _b64(b"three rooms"), visits)
    assert up["title"] == "plan" and up["by"] == "owner" and d["folder"] == visits
    house = next(f for f in docs.folders() if f["path"] == "House")
    assert (house["folders"], house["files"]) == (1, 0)
    assert next(f for f in docs.folders() if f["id"] == visits)["files"] == 2
    with pytest.raises(Invalid):
        docs.move([house["id"]], visits)                                       # not inside itself
    docs.move([d["id"]], "")
    assert docs.find(d["id"])["folder"] == ""


def test_trash_keeps_a_folder_with_its_content_and_gives_it_back():
    hub, docs = _docs()
    fid = docs.folder_by_path("Bills")
    d = docs.upload("may.pdf", _b64(render("pdf", parse(HTML), "May", "modern")), fid)
    docs.throw([fid])
    assert docs.list() == [] and docs.folders() == [] and [f["name"] for f in docs.trash()["folders"]] == ["Bills"]
    docs.restore([fid])
    assert [x["id"] for x in docs.list()] == [d["id"]]
    docs.throw([d["id"]])
    docs.throw([fid])
    docs.restore([d["id"]])                                                    # its folder is still in the trash: back at the top
    assert docs.list()[0]["folder"] == ""
    docs.move([d["id"]], "")
    docs.throw([d["id"]])
    assert docs.empty_trash()["deleted"] == 2 and not hub.blobs


def test_changing_a_document_keeps_its_place_and_drops_the_old_file():
    hub, docs = _docs()
    d = docs.create("Letter", "<p>first</p>", "docx", folder="Work")
    assert "first" in docs.text("letter")["html"]
    new = docs.create("", "<p>second</p>", document="Letter")
    assert new["id"] == d["id"] and new["format"] == "docx" and new["folder"] == d["folder"] and new["changed"]
    assert len(hub.blobs) == 1 and "second" in docs.text(d["id"])["html"]
    twin = docs.copy(d["id"])
    assert twin["blob_id"] != new["blob_id"] and docs.rename(twin["id"], "Letter two") and docs.find(twin["id"])["name"] == "Letter-two.docx"


def test_every_format_can_be_looked_at():
    _, docs = _docs()
    for fmt in ("pdf", "docx", "xlsx"):
        d = docs.create(f"October {fmt}", HTML, fmt)
        assert docs.pages(d["id"]) >= 1 and docs.picture(d["id"], 0, 240).startswith(b"\xff\xd8")
    csv = docs.upload("rows.csv", _b64("Voice;Euro\nRent;650".encode()))
    assert docs.pages(csv["id"]) == 1 and "<th>Voice</th>" in docs.text(csv["id"])["html"]
    odd, broken = docs.upload("data.bin", _b64(b"\x00\x01")), docs.upload("broken.pdf", _b64(b"not a pdf"))
    assert docs.pages(odd["id"]) == 0 and docs.pages(broken["id"]) == 0
    with pytest.raises(NotFound):
        docs.picture(broken["id"])
    for bad in ("", "%%%"):
        with pytest.raises(Invalid):
            docs.upload("x.txt", bad)


def test_a_file_is_sent_to_telegram_through_hermes(monkeypatch):
    hub, docs = _docs()
    d, sent = docs.upload("plan.txt", _b64(b"rooms")), []
    monkeypatch.setattr(hub, "notify", lambda e: sent.append(e) or True)
    docs.send(d["id"])
    assert sent[0]["payload"]["_origin"] == {"client": "telegram"} and sent[0]["payload"]["files"][0]["name"] == "plan.txt"


@pytest.mark.api
def test_explorer_endpoints(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    _, docs = _docs()
    monkeypatch.setattr(main, "docs", docs)
    c, api = TestClient(main.app), "/api/office"
    fid = c.post(f"{api}/folders", json={"name": "House"}).json()["id"]
    did = c.post(f"{api}/upload", json={"name": "a.txt", "data_b64": _b64(b"hello"), "folder": fid}).json()["id"]
    assert c.get(f"{api}/{did}/pages").json() == {"pages": 1}
    assert c.get(f"{api}/{did}/picture?width=200").json()["mime"] == "image/jpeg"
    assert c.patch(f"{api}/entries/{did}", json={"name": "b"}).status_code == 200
    assert c.post(f"{api}/tools/move", json={"documents": ["b"], "folder": "Work / Notes"}).json()["moved"] == 1
    assert c.get(f"{api}/tools/read", params={"document": "b"}).json()["html"] == "<p>hello</p>"
    assert c.post(f"{api}/entries/trash", json={"ids": [did, fid]}).json() == {"trashed": 2}
    listed = c.get(f"{api}?trash=true").json()
    assert listed["items"] == [] and len(listed["trash"]["items"]) == 1 and [f["path"] for f in listed["folders"]] == ["Work", "Work / Notes"]
    assert c.delete(f"{api}/trash").json() == {"deleted": 2}


def test_a_folder_path_full_of_spaces_is_read_at_once():
    """GitHub note #99: the spaces around the separator used to be read again from each of them."""
    import time
    _, docs = _docs()
    start = time.monotonic()
    fid = docs.folder_by_path("House" + " " * 60000 + "/ ›  Visits ")
    assert time.monotonic() - start < 2
    assert fid == docs.folder_by_path("House > Visits")


# ── three review rounds (docs/work/2026-12-23-three-review-rounds) ───────────
def _fresh():
    hub = FakeArchive()
    return Documents(Store(hub, "office-store", min_refresh_seconds=0), hub), hub


def test_a_copy_keeps_its_file_when_the_original_goes(monkeypatch):
    docs, hub = _fresh()
    one = docs.create("Lettera", "<p>uno</p>", "docx")
    two = docs.copy(one["id"])
    row = docs.store.data("document", two["id"])                     # Archive keeps the same bytes once
    docs.store.upsert("document", two["id"], {**{k: v for k, v in row.items() if k != "id"}, "blob_id": one["blob_id"]})
    docs.delete(one["id"])
    assert one["blob_id"] in hub.blobs and docs.file(two["id"])[1].startswith(b"PK")
    docs.delete(two["id"])
    assert one["blob_id"] not in hub.blobs


def test_cells_with_paragraphs_and_loose_html():
    rows = parse("<title>x</title><style>p{color:red}</style><table><tr><td><p>a</p><p>b</p></td><td>c<tr><td>d</table>")
    assert [b["type"] for b in rows] == ["table"]
    texts = [["".join(t for t, _, _ in c["runs"]) for c in r] for r in rows[0]["rows"]]
    assert texts == [["a\nb", "c"], ["d"]]
    assert parse("<p>a\x0bb</p>")[0]["runs"][0][0] == "ab" and parse("<h5>t</h5>")[0]["type"] == "h"


def test_sheet_numbers_and_names():
    html = "".join(f"<h2>Un nome molto lungo di tabella uguale</h2><table><tr><td>650,00</td><td>{n}</td></tr></table>"
                   for n in ("0039123", "4111111111111111", "12")) + "<h2>note</h2><table><tr><td>x</td></tr></table><p>fine</p>"
    data = render("xlsx", parse(html), "Spese", "modern")
    assert check("xlsx", data, "Spese", ["650,00", "0039123", "4111111111111111"])["ok"]
    assert not check("xlsx", data, "Spese", ["651,00"])["ok"]


def test_pdf_ignores_pictograms_and_a_long_cell_fits():
    long = "<table><tr><td>" + "parola " * 3000 + "</td></tr></table>"
    data = render("pdf", parse("<p>ok 🎉</p>" + long), "Festa 🎉", "modern")
    assert check("pdf", data, "Festa 🎉", ["ok 🎉"])["ok"]


@pytest.mark.api
def test_download_with_any_letters(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    docs, _ = _fresh()
    monkeypatch.setattr(main, "docs", docs)
    out = docs.create("Dopis Vidić č", "<p>x</p>", "docx")
    r = TestClient(main.app).get(f"/api/office/{out['id']}/file")
    assert r.status_code == 200 and "UTF-8''Dopis-Vidi" in r.headers["content-disposition"]


# ── papers sent in chat (docs/work/2026-12-24-photos-to-the-right-place) ──────────
def _papers(monkeypatch=None):
    from datetime import date

    from app.core.papers import Papers
    hub = FakeArchive()
    hub.blobs["chat"] = {"mime": "image/jpeg", "data_b64": base64.b64encode(b"photo").decode()}
    docs = Documents(Store(hub, "office-store", min_refresh_seconds=0), hub)
    return Papers(docs, hub, today=lambda: date(2027, 1, 2)), docs, hub


def test_a_bill_goes_in_its_folder_with_facts_and_a_reminder():
    papers, docs, hub = _papers()
    out = papers.add("chat", {"title": "Bolletta luce Enel", "kind": "bill", "from": "Enel", "amount": "84,20", "due": "2027-01-15",
                              "summary": "Consumi di novembre."})
    d = docs.find(out["document_id"])
    assert docs.folders()[0]["name"] == "Bollette e fatture" and d["folder"] == docs.folders()[0]["id"]
    assert d["facts"]["amount"] == 84.2 and docs.file(d["id"])[1] == b"photo" and d["by"] == "owner"
    assert "84,20" in out["text"] and "15 gennaio 2027" in out["text"]
    step = out["more"][0]
    assert step["tool"] == "reminder_add" and step["args"]["start"] == "2027-01-13T09:00:00" and "13 gennaio" in step["label"]
    assert out["undo"]["path"] == f"/api/office/{d['id']}"
    assert docs.text("Bolletta luce Enel")["facts"]["from"] == "Enel"


@pytest.mark.parametrize("due,on", [("2027-01-03", "2027-01-03"), ("2027-01-02", None), ("2026-12-01", None), ("boh", None)])
def test_the_reminder_is_never_in_the_past(due, on):
    papers, *_ = _papers()
    more = papers.add("chat", {"title": "Bollo", "kind": "public", "due": due})["more"]
    assert (more[0]["args"]["start"][:10] if more else None) == on


def test_a_paper_nobody_can_read_or_already_here_is_not_kept():
    papers, docs, hub = _papers()
    assert papers.add("chat", {})["read"] is False and not docs.list()
    first = papers.add("chat", {"title": "Contratto", "kind": "strano"})
    assert docs.find(first["document_id"])["facts"]["kind"] == "other"
    hub._blob = lambda method, path, body, base=hub._blob: {"blob_id": "b1"} if method == "POST" else base(method, path, body)
    again = papers.add("chat", {"title": "Contratto affitto"})
    assert "undo" not in again and len(docs.list()) == 1


@pytest.mark.api
def test_the_assistant_knows_what_papers_are():
    from app import main
    h = main.kit.registration()["capabilities"]["attachment_handlers"][0]
    assert h["keep"] and h["about"] and "bill" in h["fields"] and h["path"] == "/api/office/attachments"
