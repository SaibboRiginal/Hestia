"""Habits said in passing reach the memory extractor (docs/work/2026-12-31-faults-of-1-2-0, point 74)."""
import pytest

from core.services.memory_intent import is_memory_worthy

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text", ["Non mangio carne", "Vado in palestra tre volte a settimana", "Faccio il programmatore",
                                  "Di solito mi sveglio alle 7", "Peso 80 kg ormai", "I don't eat meat", "I usually wake up at 7"])
def test_a_habit_is_read(text):
    assert is_memory_worthy(text)


@pytest.mark.parametrize("text", ["Domani ho il dentista", "Che tempo fa domani?", "Mostrami le case nuove", "Accendi la luce in cucina"])
def test_what_is_not_a_fact_is_left_out(text):
    assert not is_memory_worthy(text)
