"""Tests — client plugins: hestia_common.plugin_client + Hub catalog (docs/work/2026-10-17-client-plugins)."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hestia_common.plugin_client import PluginClient, on_device, page, quick_action, widget
import modules.discovery as disc
from modules.registry import ServiceRegistry


@pytest.fixture
def ui(tmp_path):
    (tmp_path / "webui").mkdir()
    (tmp_path / "webui" / "scout.js").write_text("customElements.define('scout-x', class extends HTMLElement {})")
    client = PluginClient("scout", title="Scout", icon="home", dist=tmp_path)
    client.webui(
        entry="scout.js",
        pages=[page("houses", "Houses", element="scout-listings"), page("houses/:id", "Listing", element="scout-listing")],
        widgets=[widget("new", "New houses", element="scout-new", sizes=["m", "l"], auto=True,
                        params={"city": {"type": "string"}})],
        quick_actions=[quick_action("fetch", "Controlla email", "POST", "/api/ui/cycle",
                                    undo={"method": "DELETE", "path": "/api/ui/cycle"})],
    )
    return client


class _Resp:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.mark.unit
class TestPluginClient:
    def test_manifest_shape(self, ui):
        m = ui.manifest()
        webui = m["clients"]["webui"]
        assert webui["entry"] == "/ui/webui/scout.js" and webui["api_prefix"] == "/api/ui/"
        assert [p["detail"] for p in webui["page"]] == [False, True]
        assert webui["widget"][0]["size"] == "m" and webui["quick_action"][0]["undo"]["method"] == "DELETE"
        assert m["version"].startswith("1.0.0+")

    def test_version_follows_bundle(self, ui, tmp_path):
        before = ui.manifest()["version"]
        (tmp_path / "webui" / "extra.css").write_text(":host{}")
        assert ui.manifest()["version"] != before

    def test_capabilities(self, ui):
        caps = ui.capabilities("http://hestia_scout:19006/")
        assert caps["ui_manifest"] == "http://hestia_scout:19006/api/ui/manifest" and caps["ui_version"]

    @pytest.mark.parametrize("bad", [
        lambda c: c.webui(entry="x.js", quick_actions=[quick_action("a", "A", "POST", "/api/other/x")]),
        lambda c: c.webui(entry="x.js", pages=[page("a", "A", element="other-page")]),
        lambda c: c.webui(entry="", pages=[page("a", "A", element="scout-a")]),
        lambda c: c.webui(entry="x.js", pages=[page("b", "B", element="scout-b", parent="missing")]),
        lambda c: c.webui(entry="x.js", widgets=[widget("w", "W", element="scout-w", sizes=["huge"])]),
        lambda c: c.webui(entry="x.js", pages=[page("a", "A", element="scout-a",
                                                    badge={"source": "/api/other/n", "field": "n"})]),
        lambda c: c.webui(entry="x.js", pages=[page("a", "A", element="scout-a", badge={"source": "/api/ui/n"})]),
    ])
    def test_validation(self, bad):
        with pytest.raises(ValueError):
            bad(PluginClient("scout", title="Scout"))

    def test_router_serves_bundle_only_inside_dist(self, ui):
        app = FastAPI()
        app.include_router(ui.router())
        c = TestClient(app)
        assert c.get("/api/ui/manifest").json()["module"] == "scout"
        r = c.get("/ui/webui/scout.js")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
        assert c.get("/ui/webui/scout.js", headers={"if-none-match": r.headers["etag"]}).status_code == 304
        assert c.get("/ui/webui/../../secret.js").status_code == 404
        assert c.get("/ui/telegram/scout.js").status_code == 404


@pytest.mark.unit
class TestHubCatalog:
    def setup_method(self):
        disc._ui_manifest_cache.clear()

    def test_catalog_by_client_and_type(self, ui, monkeypatch):
        monkeypatch.setattr(disc.requests, "get", lambda url, timeout=0: _Resp(ui.manifest()))
        reg = ServiceRegistry()
        reg.register({"name": "scout", "base_url": "http://s", "capabilities": ui.capabilities("http://s")})
        cat = disc.discover_catalog(reg, client="webui", types=["page", "widget", "quick_action"])
        webui = cat["contributions"]["webui"]
        assert [p["id"] for p in webui["page"]] == ["scout.houses", "scout.houses/:id"]
        assert webui["widget"][0]["module"] == "scout" and webui["bundle"][0]["entry"] == "/ui/webui/scout.js"
        assert cat["modules"][0]["online"] is True and cat["modules"][0]["kind"] == "domain"

    def test_connections_reach_the_catalog_with_their_prefix(self, monkeypatch):
        """A module with only connection cards (no pages): the bundle entry still names its api_prefix, so the WebUI
        proxy lets the cards call it (docs/work/2026-11-19-unified-connections)."""
        from hestia_common.connections import Connections, Connector
        conns = Connections("apollo", "/api/images/")
        conns.register(type("C", (Connector,), {"id": "comfyui", "label": "ComfyUI", "group": "home_service",
                                               "state": lambda self: {"status": "off"}})())
        mod = PluginClient("apollo", title="Apollo")
        mod.webui(entry="", api_prefix="/api/images/").connections(conns)
        monkeypatch.setattr(disc.requests, "get", lambda url, timeout=0: _Resp(mod.manifest()))
        reg = ServiceRegistry()
        reg.register({"name": "apollo", "base_url": "http://a", "capabilities": mod.capabilities("http://a")})
        webui = disc.discover_catalog(reg, client="webui", types=["connection"])["contributions"]["webui"]
        assert webui["connection"][0]["id"] == "apollo.comfyui" and webui["connection"][0]["source"] == "/api/images/connections"
        assert webui["bundle"][0]["api_prefix"] == "/api/images/" and webui["bundle"][0]["entry"] == ""

    def test_core_kind_and_badge_reach_the_catalog(self, monkeypatch):
        core = PluginClient("athena", title="Athena", kind="core")
        core.webui(entry="athena.js", api_prefix="/api/athena/",
                   pages=[page("thoughts", "Pensieri", element="athena-thinking",
                               badge={"source": "/api/athena/status", "field": "pending"})])
        monkeypatch.setattr(disc.requests, "get", lambda url, timeout=0: _Resp(core.manifest()))
        reg = ServiceRegistry()
        reg.register({"name": "athena", "base_url": "http://a", "capabilities": core.capabilities("http://a")})
        cat = disc.discover_catalog(reg, client="webui", types=["page"])
        assert cat["modules"][0]["kind"] == "core"
        assert cat["contributions"]["webui"]["page"][0]["badge"] == {"source": "/api/athena/status", "field": "pending"}
        with pytest.raises(ValueError):
            PluginClient("x", title="X", kind="system")

    def test_offline_module_keeps_last_manifest(self, ui, monkeypatch):
        monkeypatch.setattr(disc.requests, "get", lambda url, timeout=0: _Resp(ui.manifest()))
        reg = ServiceRegistry()
        reg.register({"name": "scout", "base_url": "http://s", "capabilities": ui.capabilities("http://s")})
        disc.discover_catalog(reg, client="webui", types=["page"])

        def down(url, timeout=0):
            raise RuntimeError("down")
        monkeypatch.setattr(disc.requests, "get", down)
        disc.ui_manifest_cache_invalidate()
        cat = disc.discover_catalog(reg, client="webui", types=["page"])
        assert cat["modules"][0]["online"] is False
        assert len(cat["contributions"]["webui"]["page"]) == 2


@pytest.mark.unit
def test_page_place_is_declared_and_checked():
    """A page says where it lives in the WebUI (rail/panel); an unknown place is refused at import."""
    assert page("week", "Your week", element="x-week", place="agenda")["place"] == "agenda"
    assert page("houses", "House hunting", element="x-houses")["place"] == ""
    with pytest.raises(ValueError):
        page("x", "X", element="x-x", place="sidebar")


@pytest.mark.unit
def test_search_providers_reach_the_catalog(monkeypatch):
    """«Search everything» (docs/work/2026-11-27-webui-rethink piece 3): a module declares a search provider under
    its api_prefix; the catalog gives it to the WebUI with the module and the group label."""
    from hestia_common.plugin_client import search
    mod = PluginClient("hera", title="People")
    mod.webui(entry="hera.js", api_prefix="/api/people/", pages=[page("people", "People", element="hera-people")],
              searches=[search("items", "People", "/api/people/search/items", icon="user")])
    monkeypatch.setattr(disc.requests, "get", lambda url, timeout=0: _Resp(mod.manifest()))
    disc._ui_manifest_cache.clear()
    reg = ServiceRegistry()
    reg.register({"name": "hera", "base_url": "http://h", "capabilities": mod.capabilities("http://h")})
    webui = disc.discover_catalog(reg, client="webui", types=["search"])["contributions"]["webui"]
    assert webui["search"][0]["module"] == "hera" and webui["search"][0]["path"] == "/api/people/search/items"
    with pytest.raises(ValueError):   # a provider outside the module's own prefix is refused at import
        PluginClient("hera", title="People").webui(entry="hera.js", api_prefix="/api/people/",
                                                   searches=[search("x", "X", "/api/other/search")])


@pytest.mark.unit
def test_search_helper_matches_words_without_accents_and_ranks_titles():
    from hestia_common import search as finder
    rows = [{"id": 1, "name": "Anna Rossi", "notes": "likes jazz"}, {"id": 2, "name": "Café of Anna", "notes": ""},
            {"id": 3, "name": "Marco", "notes": "friend of anna"}]
    out = finder.results("anna", rows, title=lambda r: r["name"], more=lambda r: [r["notes"]], link=lambda r: f"p/{r['id']}")
    assert [i["link"] for i in out["items"]] == ["p/1", "p/2", "p/3"]          # title start, title word, other text
    assert finder.matches("cafe anna", "Café of Anna") and not finder.matches("", "anything")
    assert finder.results("  ", rows, title=lambda r: r["name"], link="x") == {"items": []}
    assert len(finder.results("a", rows, title=lambda r: r["name"], link="x", limit=1)["items"]) == 1


@pytest.mark.unit
class TestKeptOnTheDevice:
    """Dossier 2026-12-24-app-on-phone-and-tablet: a module says what the owner's phone may keep; without a word, nothing."""

    def test_only_who_declares_it(self, ui, tmp_path):
        assert "offline" not in ui.manifest()["clients"]["webui"]
        ui.webui(entry="scout.js", offline=on_device(hide=["price", "price"], paths=["/api/ui/houses"]))
        assert ui.manifest()["clients"]["webui"]["offline"] == {"hide": ["price"], "paths": ["/api/ui/houses"], "writes": []}
        assert on_device(ready=["/api/ui/houses?day={day}"])["ready"] == ["/api/ui/houses?day={day}"]

    def test_money_modules_keep_nothing(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        for name in ("Plutus", "Iris", "Calliope", "Archive", "Hecate"):       # expenses, mail, papers, data, accounts
            for f in (root / f"Hestia-{name}").rglob("*.py"):
                assert "on_device" not in f.read_text(encoding="utf-8"), f
