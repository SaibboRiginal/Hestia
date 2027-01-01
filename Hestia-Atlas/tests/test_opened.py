"""Pages the owner opens in their own browser: only the extension of this computer hands them over."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import opened

pytestmark = pytest.mark.api
LISTING = {"url": "https://www.immobiliare.it/annunci/1", "html": "<p>" + "word " * 200 + "</p>"}   # external-name: the site's own address


@pytest.fixture()
def door(monkeypatch):
    sent = []

    class Answer:
        ok = True

        @staticmethod
        def json():
            return {"status_code": 200, "payload": {"status": "started"}}
    monkeypatch.setattr(opened.requests, "post", lambda url, json, timeout: sent.append((url, json["body"])) or Answer)
    app = FastAPI()
    app.include_router(opened.router)
    return TestClient(_From(app)), sent


class _From:
    """The app as a call from ``host`` sees it."""
    host = "127.0.0.1"

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        await self.app({**scope, "client": (self.host, 1)}, receive, send)


def test_only_the_extension_of_this_computer_hands_a_page_over(door):
    client, sent = door
    for origin in ({}, {"origin": "https://www.immobiliare.it"}, {"origin": "https://bad.test"}, {"origin": "chrome-extension://" + "a" * 32}):
        assert client.post("/api/fetch/opened", json=LISTING, headers=origin).status_code == 403
    assert not sent
    assert client.post("/api/fetch/opened", json=LISTING, headers={"origin": opened.EXTENSION}).json() == {"status": "started"}
    assert sent[0][0].endswith("/route/scout/api/scout/opened-page") and sent[0][1] == LISTING


def test_other_sites_and_the_check_of_a_site_go_nowhere(door):
    client, sent = door
    mine = {"origin": opened.EXTENSION}
    for url in ("https://bank.test/annunci/1", "http://www.immobiliare.it/annunci/1", "https://www.immobiliare.it.bad.test/annunci/1",
                "https://www.immobiliare.it/utente/messaggi/", "https://www.idealista.it/annunci/1", "https://www.immobiliare.it/x?u=/annunci/1"):
        assert client.post("/api/fetch/opened", json={**LISTING, "url": url}, headers=mine).status_code == 422
    check = {**LISTING, "html": "<script src='https://geo.captcha-delivery.com/x.js'></script>" + " " * 100}
    assert client.post("/api/fetch/opened", json=check, headers=mine).json() == {"status": "check"} and not sent


def test_the_id_is_the_one_of_the_manifest_and_it_may_call_this_computer_only():
    manifest = json.loads((Path(__file__).parents[1] / "extension" / "manifest.json").read_text(encoding="utf-8"))
    made = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    assert opened.EXTENSION == "chrome-extension://" + "".join(chr(97 + int(c, 16)) for c in made)
    assert manifest["host_permissions"] == ["http://127.0.0.1:19030/*"] and "permissions" not in manifest
    sites = {pattern.split("/")[2] for pattern in manifest["content_scripts"][0]["matches"]}
    assert sites == set(opened.READERS)


def test_another_computer_cannot_hand_a_page_over(door, monkeypatch):
    client, sent = door
    monkeypatch.setattr(_From, "host", "192.0.2.7")
    assert client.post("/api/fetch/opened", json=LISTING, headers={"origin": opened.EXTENSION}).status_code == 403 and not sent


def test_a_listing_left_out_says_why(door, monkeypatch):
    client, _ = door

    class Answer:
        ok = True

        @staticmethod
        def json():
            return {"status_code": 200, "payload": {"status": "left_out", "why": "rental", "message": "a home to rent"}}
    monkeypatch.setattr(opened.requests, "post", lambda *_a, **_k: Answer)
    said = client.post("/api/fetch/opened", json=LISTING, headers={"origin": opened.EXTENSION}).json()
    assert said == {"status": "left_out", "message": "a home to rent"}


def test_a_listing_that_is_gone_is_handed_over_without_its_page(door):
    client, sent = door
    mine = {"origin": opened.EXTENSION}
    gone = {"url": LISTING["url"], "status": 410}
    assert client.post("/api/fetch/opened", json=gone, headers=mine).status_code == 200 and sent[0][1] == gone
    assert client.post("/api/fetch/opened", json={**gone, "status": 200}, headers=mine).status_code == 422 and len(sent) == 1
