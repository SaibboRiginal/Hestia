"""Themis core: validation, live/restart apply, presets, scopes, undo, proposals (mocked Hub/Archive).

Markers: unit
"""
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core.registry import Registry
from app.core.service import Themis, ThemisError
from app.core.hub import HubError
from hestia_common.settings_client import SettingsClient, setting, preset

class FakeArchive:
    def __init__(s): s.values={}; s.hist=[]; s.props={}; s.calls=[]
    def call(s, svc, method, path, body=None, query=None, timeout=8):
        s.calls.append((svc, method, path))
        q = {k:v for k,v in (query or {}).items() if v is not None}
        if svc == "archive":
            if path == "api/settings-store/values" and method == "GET":
                rows=[dict(key=k[0],scope=k[1],scope_id=k[2],value=v) for k,v in s.values.items()
                      if (not q.get("key") or k[0]==q["key"]) and (not q.get("prefix") or k[0].startswith(q["prefix"]))
                      and (not q.get("scope") or k[1]==q["scope"]) and ("scope_id" not in q or k[2]==q["scope_id"])]
                return 200, rows
            if path == "api/settings-store/values" and method == "PUT":
                k=(body["key"],body["scope"],body["scope_id"]); old=s.values.get(k); s.values[k]=body["value"]
                s.hist.insert(0, dict(key=k[0],scope=k[1],scope_id=k[2],old_value=old,new_value=body["value"],actor=body["actor"]))
                return 200, {}
            if path == "api/settings-store/values" and method == "DELETE":
                k=(q["key"],q["scope"],q["scope_id"]); old=s.values.pop(k,None)
                s.hist.insert(0, dict(key=k[0],scope=k[1],scope_id=k[2],old_value=old,new_value=None,actor=q.get("actor")))
                return 200, {}
            if path == "api/settings-store/history":
                return 200, [h for h in s.hist if h["key"]==q["key"] and h["scope"]==q["scope"]][:q.get("limit",10)]
            if path == "api/settings-store/proposals" and method == "POST":
                s.props[body["proposal_id"]] = dict(body, status="pending"); return 200, s.props[body["proposal_id"]]
            if path == "api/settings-store/proposals" and method == "GET":
                return 200, [p for p in s.props.values() if not q.get("status") or p["status"]==q["status"]]
            if path.startswith("api/settings-store/proposals/") and method == "PATCH":
                p = s.props[path.rsplit("/",1)[1]]
                if p["status"] != body["only_if_status"]: return 409, {"detail":"x"}
                p["status"]=body["status"]; return 200, p
        if path == "api/settings/effective":
            return 200, {"values": client.values()}
        if path == "api/settings/reload":
            client.apply(body["values"]); return 200, {}
        return 200, {}
    def ok(s, svc, method, path, **kw):
        st, p = s.call(svc, method, path, **kw)
        if st >= 400: raise HubError(st, p)
        return p



@pytest.mark.unit
def test_themis_end_to_end():
    global client
    fake = FakeArchive()
    themis = Themis(fake, Registry(None))
    client = SettingsClient("argus", hub_api_url="http://x")
    client.declare([setting("argus.poll.interval","Intervallo","int",30,min=5,max=600),
                    setting("argus.workers","Worker","int",2,apply="restart"),
                    setting("argus.mode","Modo","enum","normal",options=[("calm","Calmo"),("normal","Normale")])],
                   presets=[preset("calm","Tranquillo",group="Generale",values={"argus.poll.interval":120,"argus.mode":"calm"})]).declare_log_level()
    client._call = lambda m, p, body=None, query=None, timeout=6: (200, themis.register(body["owner"], body["definitions"], body["presets"], body["effective"]))
    assert client.register()
    seen=[]; client.on_change(lambda c: seen.append(c))
    user = SettingsClient("oracle", hub_api_url="http://x")
    user.declare([setting("oracle.chat.tone","Tono","enum","warm",scope="user",options=["warm","neutral"])])
    themis.register("oracle", user._defs and list(user._defs.values()), [], {})

    r = themis.set("argus.poll.interval", "60"); time.sleep(0.2)
    assert client.get("argus.poll.interval") == 60, client.values()
    themis.set("argus.workers", 4); time.sleep(0.2)
    assert client.get("argus.workers") == 2
    items = {i["key"]: i for i in themis.list(module="argus")["items"]}
    assert items["argus.workers"]["status"] == "restart_required", items["argus.workers"]
    assert items["argus.poll.interval"]["status"] == "ok"
    try: themis.set("argus.poll.interval", 1); pytest.fail("min not enforced")
    except ThemisError as e: assert e.status == 422, e
    try: themis.set("argus.mode", "x"); pytest.fail("enum not enforced")
    except ThemisError: pass
    themis.undo("argus.poll.interval"); time.sleep(0.2); assert client.get("argus.poll.interval") == 30, client.values()
    themis.apply_preset("argus","calm"); time.sleep(0.2)
    st = themis.list(module="argus")["presets"]; assert st[0]["active"] == "calm", st
    themis.set("argus.mode","normal"); assert themis.list(module="argus")["presets"][0]["active"] == "custom"
    themis.set("argus.log.level","DEBUG"); time.sleep(0.2)
    from hestia_common.logging_utils import get_log_level; assert get_log_level()=="DEBUG"
    # user scope
    themis.set("oracle.chat.tone","neutral")  # profile
    assert themis.get("oracle.chat.tone")["source"] == "profile"
    themis.init_session("s1","webui")
    it = themis.get("oracle.chat.tone", session="s1"); assert it["source"]=="session" and it["value"]=="neutral", it
    themis.set("oracle.chat.tone","warm",scope="session",scope_id="s1")
    assert themis.get("oracle.chat.tone")["value"]=="neutral"
    # proposals
    try: themis.set("argus.mode","calm",actor="oracle"); pytest.fail("assistant direct set allowed")
    except ThemisError as e: assert e.status==403
    p = themis.propose("argus.mode","calm",proposer="oracle",reason="meno rumore")
    assert p["status"]=="pending"; assert themis.propose("argus.mode","calm",proposer="athena")["status"]=="already_pending"
    assert client.get("argus.mode")=="normal"
    d = themis.decide(p["proposal_id"], True, by="webui"); time.sleep(0.2)
    assert client.get("argus.mode")=="calm"
    try: themis.decide(p["proposal_id"], False); pytest.fail("second answer accepted")
    except ThemisError as e: assert e.status==409


@pytest.mark.unit
def test_chat_born_proposal_targets_client_layer_and_returns_confirm():
    """Client plugins SPEC §4.6: a proposal made in a chat answers with a confirm card; a client-owned
    user setting (webui.dashboards) is proposed on that client's layer."""
    fake = FakeArchive()
    themis = Themis(fake, Registry(None))
    webui = SettingsClient("webui", hub_api_url="http://x")
    webui.declare([setting("webui.dashboards", "Dashboard", "object", {"dashboards": []}, scope="user")])
    themis.register("webui", list(webui._defs.values()), [], {})
    emitted = []
    themis._emit = lambda kind, entity_id, payload: emitted.append((kind, payload))
    value = {"dashboards": [{"id": "home", "title": "Casa", "items": [{"widget": "scout.new", "size": "l"}]}]}
    p = themis.propose("webui.dashboards", value, proposer="oracle", reason="come chiesto",
                       origin={"client": "webui", "session_id": "s1"})
    assert p["status"] == "pending" and p["scope"] == "client" and p["scope_id"] == "webui"
    c = p["confirm"]
    assert c["question_id"] == f"themis:{p['proposal_id']}" and "«Casa» (1 elementi)" in c["prompt"]
    assert c["actions"]["approve"]["path"].endswith("/approve") and c["actions"]["approve"]["body"] == {"by": "<client>"}
    kind, payload = emitted[-1]
    assert kind == "settings.proposal" and payload["_quiet"] and payload["_origin"]["client"] == "webui"
    again = themis.propose("webui.dashboards", value, proposer="oracle", origin={"client": "webui", "session_id": "s1"})
    assert again["status"] == "already_pending" and again["confirm"]["question_id"] == c["question_id"]
    themis.decide(p["proposal_id"], True, by="webui")
    assert themis.get("webui.dashboards", client="webui")["value"] == value


@pytest.mark.unit
def test_external_ai_proposal_names_the_access():
    """An external AI's proposal (Hestia-MCP door, proposer external:<access>) reads as that AI, not as Hestia."""
    themis = Themis(FakeArchive(), Registry(None))
    text = themis._proposal_text({"key": "argus.mode", "label": "Modalità", "module": "argus"},
                                 {"proposer": "external:Claude Code PC", "value": "calm"}, "normal")
    assert text.startswith("⚙️ Claude Code PC (AI esterna) propone")


@pytest.mark.unit
def test_a_proposal_of_lists_says_the_change_in_words_never_raw_data():
    themis = Themis(FakeArchive(), Registry(None))
    value = {"code": {"label": "Code", "steps": [{"provider": "claude", "model": "opus"}]}}
    text = themis._proposal_text({"key": "oracle.chains", "label": "Modelli", "module": "oracle"},
                                 {"proposer": "oracle", "value": value, "reason": "Scrivere codice: Opus"}, "normal")
    assert text.count("Scrivere codice: Opus") == 1 and "{" not in text and "steps" not in text


@pytest.mark.unit
def test_unknown_key_proposal_names_the_close_keys():
    """A real model guessed «response_style»: the error points at settings_search and the close keys (2026-10-30)."""
    fake = FakeArchive()
    themis = Themis(fake, Registry(None))
    oracle = SettingsClient("oracle", hub_api_url="http://x")
    oracle.declare([setting("oracle.chat.tone", "Tono delle risposte (stile)", "enum", "warm", scope="user",
                            options=[("warm", "Caldo"), ("direct", "Diretto")])])
    themis.register("oracle", list(oracle._defs.values()), [], {})
    with pytest.raises(ThemisError) as err:
        themis.propose("response_style", "direct", proposer="oracle")
    assert "settings_search" in str(err.value) and "oracle.chat.tone" in str(err.value)


@pytest.mark.unit
def test_confirm_card_shows_choice_labels():
    fake = FakeArchive()
    themis = Themis(fake, Registry(None))
    oracle = SettingsClient("oracle", hub_api_url="http://x")
    oracle.declare([setting("oracle.chat.tone", "Tono delle risposte", "enum", "warm", scope="user",
                            options=[("warm", "Caldo"), ("direct", "Diretto")])])
    themis.register("oracle", list(oracle._defs.values()), [], {})
    themis._emit = lambda *a: None
    p = themis.propose("oracle.chat.tone", "direct", proposer="oracle", origin={"client": "webui", "session_id": "s"})
    assert p["confirm"]["prompt"].startswith("«Tono delle risposte»: Caldo → Diretto")


@pytest.mark.unit
def test_enum_with_live_choices_accepts_the_module_value():
    """A list given live by a module (calendars, voice engines) has no static options: its value is accepted, not
    refused as «not allowed» (2026-12-14 settings cleanup)."""
    from app.core.validation import validate
    defn = setting("chronos.sync.calendar_id", "Calendar to import", "enum", "primary",
                   options_source="hecate:/api/gateway/calendar/calendars/options")
    assert validate(defn, "abc@group.calendar.google.com") == "abc@group.calendar.google.com"
    with pytest.raises(Exception):
        validate(defn, {"x": 1})


@pytest.mark.unit
def test_preset_choices_are_translated_like_their_group():
    """The presets of a group (Calm / Watchful…) reach clients in the owner's language, not only the group name."""
    from hestia_common.settings_client import preset, translated
    group = {"group": "Checks", "presets": [preset("calm", "Calm", group="Checks", values={})]}
    out = dict(translated(group, "it"), presets=[translated(x, "it") for x in group["presets"]])
    assert out["presets"][0]["label"] == "Tranquillo"


def test_search_finds_a_setting_by_the_words_the_owner_reads(monkeypatch):
    """«conferma» found nothing: only the declared English words were searched. The language is read outside the
    registry's lock (it is a setting itself: with the lock held the whole service stopped)."""
    from hestia_common import i18n
    reg = Registry()
    reg.register("x", [{"key": "x.a", "label": "Week start", "help": "", "group": "Personal", "module": "x"}], [])
    monkeypatch.setattr(i18n, "current", lambda: reg.definitions() and "it")
    assert [d["key"] for d in reg.definitions(None, "settimana", "it")] == ["x.a"]
    assert [d["key"] for d in reg.definitions(None, "week", "it")] == ["x.a"]
    assert reg.definitions(None, "settimana") == []


def test_a_choice_removed_by_an_update_goes_back_to_the_default():
    """Upgrade from 1.0.0: «dry» was stored under its old name, so the module got a value it does not know and the
    page showed no choice. A value still offered, and a list given live by a module, are kept."""
    themis = Themis(FakeArchive(), Registry(None))
    style = setting("athena.recap.style", "Style", "enum", "friendly", options=["friendly", "dry"])
    tone = setting("athena.tone", "Tone", "enum", "warm", options=["warm", "direct"])
    live = setting("athena.voice", "Voice", "enum", "", options_source="/api/voices")
    stored = {"athena.recap.style": "asciutto", "athena.tone": "direct", "athena.voice": "anna"}
    themis.hub.ok = lambda *a, **k: [{"key": key, "scope": "system", "value": v} for key, v in stored.items()]
    themis.registry.register("athena", [style, tone, live], [], {}, [])
    assert themis.system_values("athena") == {"athena.tone": "direct", "athena.voice": "anna"}
    items = {i["key"]: i for i in themis.list(module="athena", include_status=False, translate=False)["items"]}
    assert (items["athena.recap.style"]["value"], items["athena.recap.style"]["source"]) == ("friendly", "default")
    assert items["athena.tone"]["value"] == "direct"


def test_a_query_written_by_a_model_finds_the_nearest_settings():
    """«temi automatici stagionali» in the module «aphrodite» found nothing, seven times in a row (2026-12-24)."""
    themis = Themis(FakeArchive(), Registry(None))
    themis.hub.ok = lambda *a, **k: []
    themis.registry.register("aphrodite", [
        setting("aphrodite.auto", "Themes by the calendar", "bool", True, group="Look", help="Automatic seasonal themes."),
        setting("aphrodite.effects", "Effects", "bool", True, group="Look")], [], {}, [])
    themis.registry.register("oracle", [setting("oracle.chat.tone", "Tone", "enum", "warm", options=["warm", "direct"])], [], {}, [])
    assert [i["key"] for i in themis.search("automatic theme by season", "aphrodite")][0] == "aphrodite.auto"
    assert [i["key"] for i in themis.search("tone of the answers", "aphrodite")] == ["oracle.chat.tone"]    # wrong module guessed
    assert themis.search("bicycle") == [] and len(themis.search("")) == 3
