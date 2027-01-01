"""An item from the page of a shop, and the fields that came with it (docs/work/2027-01-01-wardrobe-items-and-links).

Markers: unit
"""
import base64
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))      # the fixture of test_wardrobe

from hestia_common import product_page
from app.core import domain, shop
from app.core.domain import Invalid
from app.core.shop import PageUnread
from test_wardrobe import FakeHub, wd  # noqa: F401 — the fixture

LINK = "https://www.a-shop.example.com/felix-hardy-polo-black.html"


def _page(**product) -> str:
    data = {"@context": "https://schema.org", "@type": "Product", "name": "Felix Hardy - Polo Collar Pullover", "color": "nero",
            "brand": {"@type": "Brand", "name": "Felix Hardy"}, "image": ["/p/1.jpg?imwidth=100"],
            "offers": {"@type": "Offer", "price": "39,95", "priceCurrency": "EUR"}, **product}
    return ("<html><head><title>Felix Hardy Maglione | A Shop</title><meta property='og:site_name' content='A Shop'>"
            '<meta property="og:image" content="https://cdn.example.com/p/1.jpg">'
            f'<script type="application/ld+json">{json.dumps(data)}</script></head><body><nav>Saldi -50%</nav>'
            "<h1>Felix Hardy - Polo Collar Pullover</h1><p>Maglione con collo a polo</p>"
            "<dl><dt>Composizione</dt><dd>Cotone 80%</dd><dd>Poliammide 20%</dd></dl><p>Lavaggio in lavatrice a 30°C</p></body></html>")


def _jpeg() -> str:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (300, 300), "black").save(out, "JPEG")
    return base64.b64encode(out.getvalue()).decode()


def _shop(hub: FakeHub, page: dict | None = None, answer: dict | None = None) -> None:
    """Atlas opens the page, Oracle answers (None = away)."""
    plain = hub.ok

    def ok(service, method, path, **kw):
        if service == "atlas":
            if page is None:
                raise ConnectionError("off")
            return page
        if service == "oracle":
            if answer is None:
                raise ConnectionError("away")
            return {"choices": [{"message": {"content": json.dumps(answer)}}]}
        return plain(service, method, path, **kw)
    hub.ok = ok


def _opened(html: str = "", **more) -> dict:
    return {"html": html or _page(), "http_status": 200, "final_url": LINK,
            "pictures": [{"mime": "image/jpeg", "data_b64": _jpeg()}], **more}


@pytest.mark.unit
def test_what_a_page_declares():
    f = product_page.read(_page(), LINK)
    assert (f["brand"], f["price"], f["currency"], f["site"]) == ("Felix Hardy", 39.95, "EUR", "A Shop")
    assert f["pictures"][0] == "https://cdn.example.com/p/1.jpg"          # the whole picture before the small one
    bare = product_page.read("<title>Camicia blu</title><body><p>Cotone 100%</p><script>x='50%'</script></body>", LINK)
    assert bare["name"] == "Camicia blu" and not bare["is_product"] and "x=" not in bare["text"]


@pytest.mark.unit
@pytest.mark.parametrize("raw,price", [("1.299,00 €", 1299.0), ("1,299.00", 1299.0), ("39,95", 39.95), ("free", None)])
def test_prices_of_every_country(raw, price):
    assert product_page._price(raw) == price


@pytest.mark.unit
@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://localhost:19016/x", "http://192.168.1.5/", "http://hestia.local/",
                                 "http://127.1/", "http://[::1]/", "javascript:alert(1)"])
def test_only_pages_of_the_internet(url):
    assert not product_page.is_public(url)
    with pytest.raises(Invalid):
        shop.address(url)


@pytest.mark.unit
def test_the_link_is_found_in_a_shared_text():
    assert shop.address(f"Guarda questo capo: {LINK}.") == LINK
    assert shop.address("www.a-shop.example.com/x") == "https://www.a-shop.example.com/x" and shop.address("") == ""


@pytest.mark.unit
@pytest.mark.parametrize("text,want", [
    ("Composizione: 95% cotone, 5% elastan", [("cotone", 95), ("elastan", 5)]),
    ("Cotone 80%\nPoliammide 20%", [("cotone", 80), ("poliammide", 20)]),
    ("-20% sconto\nMateriale: 100% Cotone Biologico", [("cotone", 100)]),
    ("Esterno: 60% poliestere, 40% lana vergine. Fodera: 100% viscosa", [("poliestere", 60), ("lana", 40)]),
    ("98% cotton 2% spandex", [("cotone", 98), ("elastan", 2)]),
    ("Saldi fino al 70% su tutto", []),
    ("100% recycled polyester laces sourced from bottles", []),
    ("80% lana vergine - 20% cachemire", [("lana", 80), ("cashmere", 20)]),
    ("Composizione principale:\n95 % - COTONE 5 % - CASHMERE\nProdotto in: Cina", [("cotone", 95), ("cashmere", 5)]),
    ("cotone, 5% di sconto sul cashmere", []),
])
def test_materials_with_their_percentages(text, want):
    assert [(m["name"], m["percent"]) for m in shop.materials(text)] == want


@pytest.mark.unit
def test_a_new_item_from_its_link_with_and_without_the_model(wd):
    _shop(wd.hub, _opened(), {"name": "Maglione con collo a polo nero", "category": "sweater", "colors": ["black"],
                              "model": "Polo Collar Pullover", "brand": "Invented", "materials": ["silk"]})
    out = wd.from_link(LINK)
    f = out["fields"]
    assert out["ok"] and out["pictures"] and out["price"] == {"price": 39.95, "currency": "EUR"}
    assert (f["brand"], f["model"], f["subcategory"], f["colors"]) == ("Felix Hardy", "Polo Collar Pullover", "sweater", ["black"])
    assert f["materials"] == [{"name": "cotone", "percent": 80}, {"name": "poliammide", "percent": 20}]  # the page, not the model
    assert f["care"]["wash_c"] == 30 and f["store"] == "A Shop"
    _shop(wd.hub, _opened(_page(name="Felix Hardy Maglione a collo alto")), None)
    f = wd.from_link(LINK)["fields"]
    assert f["category"] == "top" and f["subcategory"] == "sweater" and f["colors"] == ["black"]


@pytest.mark.unit
def test_an_item_already_here_keeps_what_the_owner_wrote(wd):
    p = wd.save_piece({"name": "Il mio nero", "category": "sweater", "brand": "FELIX", "materials": "lana 100%",
                       "purchase": {"price": 25, "link": LINK}})
    _shop(wd.hub, _opened(), {"name": "Altro", "category": "shirt", "colors": ["black"]})
    out = wd.fill_from_link(p["id"])
    d = out["item"]
    assert (d["name"], d["brand"], d["subcategory"], d["purchase"]["price"]) == ("Il mio nero", "FELIX", "sweater", 25)
    assert d["materials"] == [{"name": "lana", "percent": 100}] and d["colors"][0]["key"] == "black" and len(d["photos"]) == 1
    assert d["prices"] == [{"date": wd.today().isoformat(), "price": 39.95, "currency": "EUR"}] and d["link_read"]
    assert set(out["filled"]) == {"colors", "care", "photos"}
    again = wd.fill_from_link(p["id"])
    assert again["filled"] == [] and len(again["item"]["photos"]) == 1 and len(again["item"]["prices"]) == 1


@pytest.mark.unit
def test_the_computer_off_keeps_the_links_for_later(wd):
    a = wd.save_piece({"name": "A", "category": "shirt", "purchase": {"link": LINK}})
    wd.save_piece({"name": "B", "category": "shirt"})
    _shop(wd.hub, None)
    out = wd.from_link(LINK)
    assert not out["ok"] and out["later"] and out["link"] == LINK
    assert wd.read_links() == {"read": 0, "left": 1} and wd.links_job.view()["error"]
    _shop(wd.hub, _opened())
    assert wd.read_links() == {"read": 1, "left": 0} and not wd.links_job.view()["error"]
    assert wd.piece_detail(a["id"])["brand"] == "Felix Hardy"
    wd.save_piece({"purchase": {"link": LINK + "?other"}}, a["id"], partial=True)
    assert len(wd.links_to_read()) == 1                                   # another page: to be read


@pytest.mark.unit
def test_a_page_gone_or_refused_is_said_and_not_asked_every_night(wd):
    wd.save_piece({"name": "A", "category": "shirt", "purchase": {"link": LINK}})
    _shop(wd.hub, _opened(http_status=404))
    with pytest.raises(PageUnread) as e:
        wd.read_link(LINK)
    assert not e.value.later
    assert wd.read_links() == {"read": 0, "left": 0}
    _shop(wd.hub, _opened("<title>Chi siamo</title><p>La nostra storia</p>"))
    assert not wd.from_link(LINK)["ok"]


@pytest.mark.unit
def test_the_new_fields_of_an_item(wd):
    old = wd.save_piece({"name": "Vecchio", "category": "shirt"})
    p = wd.save_piece({"name": "Nuovo", "category": "shirt", "replaces": old["id"], "materials": ["cotton 95%", "elastane 5%"],
                       "measures": [{"name": "Petto", "cm": "54,5"}, {"name": "", "cm": 3}]})
    assert p["materials"] == [{"name": "cotton", "percent": 95}, {"name": "elastane", "percent": 5}]
    assert p["measures"] == [{"name": "Petto", "cm": 54.5}] and p["replaces_piece"]["name"] == "Vecchio"
    assert [x["id"] for x in wd.piece_detail(old["id"])["replaced_by"]] == [p["id"]]
    back = wd.save_piece({"status": "returned"}, p["id"], partial=True)
    assert back["purchase"]["returned_at"] == wd.today().isoformat()
    assert [x["name"] for x in wd.pieces()["items"]] == ["Vecchio"]
    with pytest.raises(Invalid):
        domain.web_link("javascript:alert(1)")


@pytest.mark.unit
def test_a_maker_that_sells_on_its_own_site_is_the_brand():
    html = "<title>Dolcevita in maglia | Makers | Uomo</title><body><p>100% cotone</p></body>"
    assert shop.rules({**product_page.read(html, "https://www.makers.example.com/a.html"), "raw": html})["brand"] == "Makers"
    assert shop.rules({**product_page.read(html, "https://www.a-shop.example.com/a.html"), "raw": html})["brand"] == ""


@pytest.mark.unit
@pytest.mark.parametrize("name,key", [("Maglietta bianca", "tshirt"), ("Maglietta a manica lunga", "longsleeve"), ("Costume da bagno", "swimwear"),
                                      ("Merino jumper", "sweater"), ("Pantaloni in lino", "trousers"), ("Cintura in pelle", "belt")])
def test_the_category_from_the_words_people_use(wd, name, key):
    facts = {"name": name, "title": "", "category": "", "color": "", "description": ""}
    assert shop.by_words(facts, wd.vocab("category", hidden=False)) == [key]


@pytest.mark.unit
def test_what_the_label_forbids_is_not_an_advice():
    assert shop.care("Lavare a mano\nnon lavare a secco") == {"notes": shop.care("Lavare a mano")["notes"]}
    assert shop.care("Do not dry clean") == {} and shop.care("Dry clean only")["dry_clean"] is True
