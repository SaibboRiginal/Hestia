"""She remembers everything and uses what fits (docs/work/2026-12-24-memory-by-meaning)."""
from unittest.mock import MagicMock

import pytest

from core.oracle_engine import TaggedVector, _last_user_message
from core.services import embedding_phrases, memory_relevance as rel
from core.services.memory_service import MemoryService
from core.services.memory_vectors import ModelAway, VectorKeeper
from core.services.preference_domains import PreferenceDomainClassifier

pytestmark = pytest.mark.unit

GEMMA = {"provider": "ollama", "model": "embeddinggemma:300m-qat-q4_0"}
TAG = "ollama/embeddinggemma:300m-qat-q4_0#p1"


def _row(i, fact, area="food", model=TAG, weight=1.0):
    return {"id": i, "fact": fact, "domain": area, "domains": [area], "embedding_model": model, "weight": weight,
            "memory_class": "durable_user_preference"}


# ── Opening phrases ─────────────────────────────────────────────────────────
def test_each_model_gets_its_phrases_and_a_mark():
    assert embedding_phrases.apply(GEMMA, "ciao", "query") == "task: search result | query: ciao"
    assert embedding_phrases.apply(GEMMA, "ciao") == "title: none | text: ciao"
    assert embedding_phrases.mark(GEMMA) == "#p1"
    for name in ("bge-m3", "multilingual-e5-large-instruct"):
        assert embedding_phrases.apply({"model": name}, "ciao", "query") == "ciao"
        assert embedding_phrases.mark({"model": name}) == ""


# ── Which ones fit ──────────────────────────────────────────────────────────
def test_clothes_bring_no_food_among_sixty_memories():
    rows = [_row(i, f"likes dish {i}") for i in range(58)] + [_row(58, "wears size M", "clothing"),
                                                               _row(59, "wants short answers", "general")]
    similar = [{**r, "_similarity": 0.8 if r["id"] == 58 else 0.3 + r["id"] / 1000} for r in rows]
    got = rel.choose(rows, "what do I put on?", similar=similar, tag=TAG, scale=rel.Scale(0.3, 0.05), limit=8)
    assert got.fitting == ["wears size M"] and got.general == ["wants short answers"] and got.others == 58
    assert "58 more memories" in got.note()


def test_nothing_fits_brings_nothing():
    rows = [_row(i, f"fact {i}") for i in range(20)]
    similar = [{**r, "_similarity": 0.30 + r["id"] / 1000} for r in rows]
    got = rel.choose(rows, "hello", similar=similar, tag=TAG, scale=rel.Scale(0.3, 0.05), limit=8)
    assert got.fitting == [] and got.others == 20


def test_without_a_model_words_then_the_most_important():
    rows = [_row(1, "allergic to peanuts"), _row(2, "drives a Panda"), _row(3, "has a cat called Leo")]
    got = rel.choose(rows, "where is the Panda?", similar=[], tag="", scale=None, limit=2)
    assert got.fitting == ["drives a Panda", "allergic to peanuts"]


def test_a_memory_without_vector_is_found_by_its_words():
    rows = [_row(1, "likes tea"), _row(2, "the Panda has winter tyres", "vehicle", model=None)]
    similar = [{**rows[0], "_similarity": 0.2}]
    got = rel.choose(rows, "Panda tyres?", similar=similar, tag=TAG, scale=rel.Scale(0.3, 0.05), limit=8)
    assert got.fitting == ["the Panda has winter tyres"]


def test_a_short_question_is_read_with_the_message_before():
    history = "--- PREVIOUS CONVERSATION ---\nUser [Thu 6 Nov 21:14]: what do I wear today?\nHestia: the jacket\n\n"
    assert _last_user_message(history) == "what do I wear today?"
    assert rel.question_of("and tomorrow?", _last_user_message(history)) == "what do I wear today? and tomorrow?"
    assert rel.question_of("what do I put on this evening?", "", ["wardrobe", "general"]) == \
        "what do I put on this evening? (wardrobe)"
    assert rel.question_of("what does my sister like to eat?", "x") == "what does my sister like to eat?"


# ── Areas ───────────────────────────────────────────────────────────────────
def test_the_nearest_area_whatever_the_scale_of_the_model(monkeypatch):
    from core.services import preference_domains
    monkeypatch.setattr(preference_domains, "_parse_domains",
                        lambda: {"food": "f", "clothing": "c", "work": "w", "general": "g; g2"})
    vec = {"f": [1, 0, 0, 9.0], "c": [0, 1, 0, 9.0], "w": [0, 0, 1, 9.0], "g": [0, 0, 0, 9.0], "g2": [1, 1, 1, 9.0],
           "shoes": [0, 1, 0, 9.0]}
    assert PreferenceDomainClassifier(embed_fn=lambda t: vec[t]).classify("shoes") == ["clothing"]


# ── Saving and searching ────────────────────────────────────────────────────
def _service(rows, similar=None, vector=(1.0, 0.0)):
    svc = MemoryService("", "http://hub", MagicMock(), MagicMock(),
                        embed_fn=lambda t: TaggedVector(vector, TAG) if vector else [],
                        query_fn=lambda t: {"query_vectors": [{"model": TAG, "vector": [1.0]}]} if similar else {})
    svc.sent = []

    def archive(method, path, body=None, query=None, timeout=6):
        svc.sent.append((method, path, body))
        return {"/memory/active": rows, "/memory/search/similar": similar}.get(path, {"id": 9})
    svc._route_archive = archive
    return svc


def test_a_memory_is_saved_with_its_vector_and_also_without_a_model():
    svc = _service([])
    assert svc.save_memory("wears size M")[0]
    body = next(b for m, p, b in svc.sent if m == "POST" and p == "/memory")
    assert body["embedding"] == [1.0, 0.0] and body["embedding_model"] == TAG
    svc = _service([], vector=None)
    assert svc.save_memory("wears size M")[0]
    assert "embedding" not in next(b for m, p, b in svc.sent if m == "POST" and p == "/memory")


def test_search_by_meaning_comes_before_words():
    rows = [_row(1, "does not eat peanuts"), _row(2, "allergic reactions scare him"), _row(3, "drives a Panda")]
    similar = [{**rows[0], "_similarity": 0.8}, {**rows[1], "_similarity": 0.4}, {**rows[2], "_similarity": 0.2}]
    ok, found = _service(rows, similar).search_memories("what am I allergic to")
    assert ok and [r["id"] for r in found][:2] == [1, 2]


# ── Vectors made again ──────────────────────────────────────────────────────
class _Chain:
    def __init__(self):
        self.tag, self.away, self.bad = TAG, False, set()

    def current_tag(self):
        return self.tag

    def embed_with(self, tag, text, side="document"):
        return [] if self.away or tag != self.tag or text in self.bad else [float(len(text)), 1.0]


def _keeper(rows, chunks=()):
    chain, chunks = _Chain(), list(chunks)

    def archive(method, path, body=None, query=None, timeout=6):
        if path == "/documents/vectors/stale":
            source = chunks if query["kind"] == "chunk" else []
            return [c for c in source if c["id"] > query["after"] and c["embedding_model"] != query["model"]]
        table = rows if path == "/memory/vectors" else chunks
        for item in body["items"]:
            next(r for r in table if r["id"] == item["id"]).update(
                {k: v for k, v in item.items() if k != "embedding"})
        return {"updated": len(body["items"])}
    return chain, VectorKeeper(chain=chain, archive=archive, memories=lambda: rows, areas=lambda f, v: ["clothing"],
                               scales=rel.Scales(chain.embed_with), tagged=TaggedVector)


def _chunk(i, model=None):
    return {"id": i, "title": "Bill", "filename": "b.pdf", "summary": "", "text": f"part {i}", "embedding_model": model}


def test_another_model_makes_every_vector_again_without_a_restart():
    rows, chunks = [_row(1, "a", model=None), _row(2, "b")], [_chunk(1), _chunk(2, TAG)]
    chain, keeper = _keeper(rows, chunks)
    assert keeper.run() == 2 and rows[0]["domains"] == ["clothing"] and rows[1]["domains"] == ["food"]
    assert keeper.run() == 0
    chain.tag = "ollama/other"
    assert keeper.run() == 4
    assert {r["embedding_model"] for r in rows + chunks} == {"ollama/other"}


def test_a_model_away_stops_the_work_and_loses_nothing():
    rows = [_row(1, "a", model=None)]
    chain, keeper = _keeper(rows)
    keeper._scales.measure(TAG)
    chain.away = True
    for _ in range(3):
        with pytest.raises(ModelAway):
            keeper.run()
    chain.away = False
    assert keeper.run() == 1


def test_a_text_the_model_cannot_read_does_not_stop_the_others():
    rows = [_row(1, "bad", model=None), _row(2, "good", model=None)]
    chain, keeper = _keeper(rows)
    chain.bad = {"bad"}
    assert keeper.run() == 1 and rows[1]["embedding_model"] == TAG
    assert keeper._stale(rows, TAG) == []
