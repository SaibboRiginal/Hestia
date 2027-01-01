"""Tests — machines: pairing, join token, satellite relay (docs/work/2026-10-30-one-click-setup §4.0)."""
from __future__ import annotations

import json

import pytest

from modules import relay
from modules.nodes import NodeError, Nodes


@pytest.mark.unit
class TestNodes:
    def test_join_with_code_then_token_admits_only_own_address(self, tmp_path):
        n = Nodes(tmp_path / "nodes.json")
        code = n.new_code()["code"]
        joined = n.join(code, "PC studio", "192.168.1.20")
        assert joined["token"] and joined["node_id"]
        assert n.admit(joined["token"], "http://192.168.1.20:19021")["name"] == "PC studio"
        with pytest.raises(NodeError) as wrong_host:
            n.admit(joined["token"], "http://192.168.1.99:19021")
        assert wrong_host.value.status == 403
        with pytest.raises(NodeError) as bad:
            n.admit("nope", "http://192.168.1.20:19021")
        assert bad.value.status == 401

    def test_code_is_single_use_and_burns_after_tries(self, tmp_path):
        n = Nodes(tmp_path / "nodes.json")
        code = n.new_code()["code"]
        n.join(code, "a", "10.0.0.2")
        with pytest.raises(NodeError):
            n.join(code, "b", "10.0.0.3")                  # used
        n.new_code()
        for _ in range(5):
            with pytest.raises(NodeError):
                n.join("000000x", "b", "10.0.0.3")
        assert not n._code                                   # burned

    def test_linked_again_takes_the_place_of_the_silent_one(self, tmp_path):
        n = Nodes(tmp_path / "nodes.json")
        first = n.join(n.new_code()["code"], "PC", "10.0.0.2")["node_id"]
        n.join(n.new_code()["code"], "other", "10.0.0.3")
        second = n.join(n.new_code()["code"], "PC", "10.0.0.2")["node_id"]
        ids = {x["id"] for x in n.list()}
        assert first not in ids and second in ids and len(ids) == 2

    def test_tokens_survive_restart_hashed_and_revoke(self, tmp_path):
        n = Nodes(tmp_path / "nodes.json")
        joined = n.join(n.new_code()["code"], "a", "10.0.0.2")
        assert joined["token"] not in (tmp_path / "nodes.json").read_text()
        again = Nodes(tmp_path / "nodes.json")
        assert again.check(joined["token"])
        again.revoke(joined["node_id"])
        assert Nodes(tmp_path / "nodes.json").check(joined["token"]) is None
        assert "token_sha256" not in json.dumps(again.list())

    @pytest.mark.parametrize("address", ["", "http://x", "a b", "x:1"])
    def test_address_must_be_bare_host(self, tmp_path, address):
        n = Nodes(tmp_path / "nodes.json")
        with pytest.raises(NodeError):
            n.join(n.new_code()["code"], "a", address)


@pytest.mark.unit
def test_satellite_copy_answers_first_then_central_is_fallback():
    import time
    from modules.registry import ServiceRegistry
    reg = ServiceRegistry()
    reg.register({"name": "echo", "base_url": "http://10.0.0.2:19021", "node": "n1"})
    reg.register({"name": "echo", "base_url": "http://hestia_echo:19021"})      # newer, but local
    assert reg.get("echo")[0]["base_url"] == "http://10.0.0.2:19021"
    for it in reg._services["echo"]:
        if it.get("node"):
            it["updated_at"] = time.time() - 600                                    # satellite gone quiet
    assert reg.get("echo")[0]["base_url"] == "http://hestia_echo:19021"


@pytest.mark.unit
class TestRelay:
    CFG = {"upstream": "http://c:19031/api", "token": "t", "address": "10.0.0.2"}
    DOOR = "http://10.0.0.2:19031/host/" + relay.host_key("t")

    def test_registration_gives_the_address_of_this_hub(self):
        m = relay.RelayMiddleware(None, self.CFG)
        body = json.dumps({"name": "echo", "base_url": "http://hestia_echo:19021",
                           "capabilities": {"mcp_endpoint": "http://hestia_echo:19021/mcp", "voice": {"api": "/api/voice"},
                                            "ui": ["http://hestia_echo:19021/ui/webui/echo.js"]}}).encode()
        out = json.loads(m._registration(body))
        assert out["base_url"] == self.DOOR + "/echo"             # the satellite's address: the central admits it
        assert out["capabilities"]["mcp_endpoint"] == self.DOOR + "/echo/mcp"
        assert out["capabilities"]["ui"] == [self.DOOR + "/echo/ui/webui/echo.js"]
        assert out["capabilities"]["voice"] == {"api": "/api/voice"}
        assert m.modules == {"echo": "http://hestia_echo:19021"}
        assert relay.host_key("t") not in relay.without_key(out["base_url"])

    def test_program_outside_docker_registers_through_this_hub(self):
        m = relay.RelayMiddleware(None, {**self.CFG, "host_modules": relay.host_modules("atlas:19030, ,broken:x")})
        def registered(name, base):
            return json.loads(m._registration(json.dumps(
                {"name": name, "base_url": base, "capabilities": {"mcp_endpoint": base + "/mcp"}}).encode()))
        out = registered("atlas", "http://host.docker.internal:19030")
        assert out["base_url"] == self.DOOR + "/atlas"
        assert out["capabilities"]["mcp_endpoint"] == self.DOOR + "/atlas/mcp"
        # another name or another port of the computer gets no way through this Hub
        for name, port in (("other", 19030), ("atlas", 445)):
            base = f"http://host.docker.internal:{port}"
            assert registered(name, base)["base_url"] == base
        assert list(m.modules) == ["atlas"]

    def test_calls_for_a_program_outside_docker_reach_it(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        class Atlas(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                out = json.dumps({"path": self.path, "body": body}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        server = HTTPServer(("127.0.0.1", 0), Atlas)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        app = FastAPI()
        relayed = relay.RelayMiddleware(app, {"upstream": "http://127.0.0.1:1/api", "token": "t", "address": ""})
        relayed.modules = {"atlas": f"http://127.0.0.1:{server.server_port}", "off": "http://127.0.0.1:1"}
        client, door = TestClient(relayed), "/host/" + relay.host_key("t")
        got = client.post(door + "/atlas/api/web/read?a=1%202", json={"url": "x"})
        assert got.status_code == 200 and got.json()["path"] == "/api/web/read?a=1%202"
        assert json.loads(got.json()["body"]) == {"url": "x"}
        assert client.get(door + "/ssh/").status_code == 404
        assert client.get("/host/wrong/atlas/").status_code == 404
        assert client.get(door + "/off/health").status_code == 502
        server.shutdown()


@pytest.mark.api
class TestNodesApi:
    @pytest.fixture(autouse=True)
    def _client(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock, patch
        from fastapi.testclient import TestClient
        with patch("requests.post"), patch("requests.get"):
            import src.main as hub_main
        monkeypatch.setattr(hub_main, "nodes", hub_main.Nodes(tmp_path / "nodes.json"))   # src.modules copy: its NodeError
        monkeypatch.setattr("requests.post", lambda *a, **kw: MagicMock(status_code=200))
        monkeypatch.setattr("requests.get", lambda *a, **kw: MagicMock(status_code=200))
        self.hub = hub_main
        self.client = TestClient(hub_main.app)

    def test_pair_join_register_list_revoke(self):
        code = self.client.post("/api/nodes/pair").json()["code"]
        joined = self.client.post("/api/nodes/join", json={"code": code, "name": "PC", "address": "10.9.9.9"}).json()
        reg = {"name": "nodetest", "base_url": "http://10.9.9.9:19021", "tags": ["core"]}
        assert self.client.post("/api/registry/register", json=reg,
                                headers={"X-Hestia-Node-Token": "bad"}).status_code == 401
        assert self.client.post("/api/registry/register", json=reg,
                                headers={"X-Hestia-Node-Token": joined["token"]}).status_code == 200
        listed = self.client.get("/api/nodes").json()["nodes"]
        assert listed[0]["name"] == "PC" and listed[0]["modules"] == [{"name": "nodetest", "online": True}]
        assert self.client.delete(f"/api/nodes/{joined['node_id']}").json()["revoked"] == "PC"
        assert not self.hub.registry.get("nodetest")

    def test_join_with_wrong_code(self):
        self.client.post("/api/nodes/pair")
        resp = self.client.post("/api/nodes/join", json={"code": "nope", "name": "PC", "address": "10.9.9.9"})
        assert resp.status_code == 403


@pytest.mark.unit
class TestHomeNetworkDoor:
    """The port open on the home network answers only to linked machines (dossier 2026-12-24-app-on-phone-and-tablet)."""

    @staticmethod
    def _asked(port, path, token="", key="", kind="http"):
        import asyncio
        from src.modules.door import LanDoor
        sent = []

        async def inside(scope, receive, send):
            sent.append("in")

        async def send(message):
            sent.append(message.get("status") or message["type"])

        door = LanDoor(inside, check=lambda t: t == "good", header="X-Hestia-Node-Token", key=key)
        headers = [(b"host", b"localhost:19001"), (b"x-hestia-node-token", token.encode())]
        asyncio.run(door({"type": kind, "server": ("10.0.0.2", port), "path": path, "headers": headers}, None, send))
        return sent[0]

    def test_outside_docker_the_open_door_stays_inside_the_computer(self):
        from src.serve import _listen
        with _listen(0, "127.0.0.1") as s:
            assert s.getsockname()[0] == "127.0.0.1"

    def test_central(self):
        assert self._asked(19001, "/api/route/archive/x") == "in"
        assert self._asked(19031, "/api/route/archive/x") == 403
        assert self._asked(19031, "/api/route/archive/x", "bad") == 403
        assert self._asked(19031, "/api/route/archive/x", "good") == "in"
        assert self._asked(19031, "/api/nodes/join") == "in" and self._asked(19031, "/health") == "in"
        assert self._asked(19031, "/api/nodes/pair", "good") == 403          # only from the central's own pages
        assert self._asked(19031, "/ui/webui/hub.js", "good") == 403
        assert self._asked(19031, "/x", "good", kind="websocket") == "websocket.close"

    def test_satellite(self):
        assert self._asked(19031, "/host/k/echo/health", key="k") == "in"
        for path in ("/host/other/echo/health", "/api/route/archive/x", "/api/nodes/join"):
            assert self._asked(19031, path, "good", key="k") == 403


@pytest.mark.unit
def test_only_the_site_and_the_guarded_door_are_open_on_the_home_network():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for name in ("docker-compose.global.yml", "docker-compose.rpi.yml"):
        published = re.findall(r'^\s+- "([\d.:]+:\d+)"', (root / name).read_text(encoding="utf-8"), re.M)
        assert len(published) > 5
        assert {p for p in published if not p.startswith("127.0.0.1:")} <= {"19015:19015", "19031:19031"}, name
