"""Which pages may call a module from the browser (docs/work/2026-12-23-three-review-rounds): home yes, other sites no."""
import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from hestia_common.web_origin import accept_home_pages, allowed, is_home_host
from starlette.websockets import WebSocketDisconnect

pytestmark = pytest.mark.unit


@pytest.fixture()
def client():
    app = FastAPI()
    accept_home_pages(app)
    changed = []

    @app.post("/thing")
    def change():
        changed.append(1)
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.send_text("hi")

    c = TestClient(app)
    c.changed = changed
    return c


@pytest.mark.parametrize("host,home", [
    ("localhost", True), ("127.0.0.1", True), ("[::1]", True), ("192.168.1.20", True), ("100.101.2.3", True),
    ("my-pc", True), ("hestia.local", True), ("8.8.8.8", False), ("evil.example", False), ("localhost.evil.example", False),
    ("", False), (None, False),
])
def test_what_counts_as_home(host, home):
    assert is_home_host(host) is home


def test_the_very_site_that_answers_is_accepted():
    assert allowed("https://hestia.example", "hestia.example")
    assert not allowed("https://other.example", "hestia.example")
    assert not allowed("null", "localhost:19004")
    assert not allowed("http://[broken", "localhost")


def test_a_script_of_another_site_changes_nothing(client):
    r = client.post("/thing", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers
    assert client.changed == []


def test_home_pages_and_programs_go_on(client):
    r = client.post("/thing", headers={"Origin": "http://localhost:4200"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:4200"
    assert client.post("/thing").status_code == 200


def test_preflight(client):
    ask = {"Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type"}
    r = client.options("/thing", headers={"Origin": "http://192.168.1.5:19015", **ask})
    assert r.status_code == 200 and "PUT" in r.headers["access-control-allow-methods"]
    assert client.options("/thing", headers={"Origin": "https://evil.example", **ask}).status_code == 403


def test_sockets(client):
    with client.websocket_connect("/ws", headers={"Origin": "http://localhost:19015"}) as ws:
        assert ws.receive_text() == "hi"
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
            pass
