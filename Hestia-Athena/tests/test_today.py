"""«Today» (docs/work/2026-12-22-today-page): one day put together from Chronos and the modules' pieces, the
sentence written by the model only when the day changes, the fixed one without it."""
from __future__ import annotations

from datetime import datetime

import pytest

from core.recap import RecapComposer
from core.today import TodayView, assemble, build_prompt, clean_sentence, fixed_sentence, telegram_card
from .test_recap import FakeHub, _Resp

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 22, 14, 20)


def _item(at, title, state="", module="chronos", detail="", all_day=False):
    return {"ref": title, "at": f"2026-12-22T{at}:00+01:00", "end": None, "all_day": all_day, "title": title,
            "detail": detail, "kind": "event", "module": module, "page": "", "state": state}


DAY = [_item("11:00", "Riunione", "past"), _item("17:00", "Allenamento", "next", "hercules"),
       _item("21:00", "Viso sera", "later", "hygieia")]


class TodayHub(FakeHub):
    def __init__(self, *a, day=DAY, **kw):
        super().__init__(*a, **kw)
        self.day = day

    def post(self, url, json=None, timeout=None):
        if "/route/chronos/api/agenda/day" in url:
            return _Resp({"status_code": 200, "payload": {"items": [dict(i) for i in self.day]}})
        return super().post(url, json=json, timeout=timeout)


def _view(hub, now=NOW):
    recap = RecapComposer("http://hub/api", session=hub, now=lambda: now)
    return TodayView(recap, now=lambda: now)


def test_nothing_is_said_twice():
    pieces = [
        {"module": "hygieia", "title": "Cura di sé", "done": [{"text": "Fatte: Viso sera, Crema"}],
         "next": [{"text": "Da fare: Mani"}]},
        {"module": "hercules", "title": "Allenamento", "next": [{"text": "Push A · circa 40 min"}]},
        {"module": "chronos", "title": "Agenda", "done": [{"text": "Impegni: 11:00 Riunione"}],
         "next": [{"text": "17:00 Allenamento"}], "handled": [{"text": "Notizie: tre titoli"}]},
        {"module": "hermes", "title": "Notifiche", "done": [{"text": "8 notifiche"}]},
        {"module": "scout", "title": "Case", "handled": [{"text": "1 nuovo annuncio"}]},
    ]
    out = assemble(DAY, pieces, hour=14)
    by = {i["title"]: i for i in out["timeline"]}
    assert by["Viso sera"]["state"] == "done"                                # the piece knows it was done
    assert by["Allenamento"]["detail"] == "Push A · circa 40 min" and by["Allenamento"]["state"] == "next"
    assert [x["text"] for x in out["done"]] == ["Fatte: Crema"]
    assert [x["text"] for x in out["loose"]] == ["Da fare: Mani"]
    assert [x["text"] for x in out["handled"]] == ["Notizie: tre titoli", "1 nuovo annuncio"]


def test_the_same_plan_item_done_and_planned_again_is_one():
    day = [_item("12:00", "Crema", "next", "hygieia"), _item("12:00", "Crema", "done", "hygieia")]
    out = assemble(day, [], hour=9)
    assert [i["state"] for i in out["timeline"]] == ["done"]


def test_undone_lines_of_a_day_not_over_are_left_out_and_offers_wait_for_the_evening():
    pieces = [{"module": "psyche", "title": "Umore", "missed": [{"text": "non fatto"}],
               "actions": [{"label": "Come stai?", "command": "mood_log"}]}]
    morning, evening = assemble([], pieces, hour=9), assemble([], pieces, hour=19)
    assert "non fatto" not in str(morning) and morning["offers"] == []
    assert evening["offers"][0]["command"] == "mood_log"


def test_private_facts_are_on_the_page_but_never_in_the_sentence():
    facts = assemble(DAY, [{"module": "psyche", "title": "Umore", "private": True,
                            "done": [{"text": "Umore 1/5 · a terra"}]}], hour=14)
    assert facts["done"][0]["text"].startswith("Umore 1/5")
    assert "Umore" not in build_prompt(facts, NOW, "afternoon")


def test_fixed_sentence():
    assert fixed_sentence({"timeline": DAY}) == "Alle 17:00: Allenamento."
    assert fixed_sentence({"timeline": DAY[:1]}) == "Per oggi non c'è altro in programma."
    assert fixed_sentence({"timeline": []}) == "Giornata libera: niente in programma."


def test_clean_sentence():
    assert clean_sentence('"**Mattina piena** ✨."') == "Mattina piena ."
    assert clean_sentence("Breve e chiara. " + "parola " * 60) == "" or len(clean_sentence("x. " * 90)) <= 200


def test_the_model_writes_once_until_the_day_changes():
    hub = TodayHub({}, oracle="Mattina piena. Alle 17 ti alleni.")
    view = _view(hub)
    first = view.view()
    assert first["headline"] == {"text": "Alle 17:00: Allenamento.", "written": False}   # the facts never wait
    assert view.write() == {"text": "Mattina piena. Alle 17 ti alleni.", "written": True}
    view.write()
    assert view.view()["headline"]["written"] is True
    calls = [b for s, b in hub.calls if s == "oracle"]
    assert len(calls) == 1 and calls[0]["body"]["use_case"] == "athena.today" and calls[0]["body"]["voice"] is True
    hub.day = [{**DAY[0]}, {**DAY[1], "state": "done"}, {**DAY[2], "state": "next"}]
    assert view.view()["headline"]["written"] is False
    view.write()
    assert len([1 for s, _ in hub.calls if s == "oracle"]) == 2


def test_model_away_keeps_the_fixed_sentence_and_does_not_insist():
    hub = TodayHub({}, oracle=None)
    view = _view(hub)
    assert view.write() == {"text": "Alle 17:00: Allenamento.", "written": False}
    view.write()
    assert len([1 for s, _ in hub.calls if s == "oracle"]) == 1


def test_telegram_card_has_the_day():
    view = _view(TodayHub({"scout": {"module": "scout", "title": "Case", "handled": [{"text": "1 nuovo annuncio"}]}}))
    card = telegram_card(view.view(), waiting=2)
    assert card["title"] == "La tua giornata"
    assert "2 cose aspettano una tua risposta." in card["lines"]
    assert any(line.startswith("Ci ho pensato io: 1 nuovo annuncio") for line in card["lines"])
    assert card["items"][1]["title"] == "17:00 Allenamento"
