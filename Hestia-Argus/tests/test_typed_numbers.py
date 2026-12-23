"""Numbers as a person writes them (``hestia_common.typed_numbers``).

Markers: unit
"""
import pytest

from hestia_common.typed_numbers import typed_number

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text, value", [
    ("82,5", 82.5), ("82.5", 82.5), ("82", 82), ("1.250", 1250), ("350.000 €", 350000), ("1.250,50 €", 1250.5),
    ("1,250.50", 1250.5), ("1.250.000", 1250000), ("0.125", 0.125), ("-3,5", -3.5), ("+4", 4), (12.125, 12.125),
])
def test_read(text, value):
    assert typed_number(text) == value


@pytest.mark.parametrize("text", ["", None, True, "ten", "1.2.3", "1,2,3", "82,5x8", "nan"])
def test_not_a_number(text):
    assert typed_number(text) is None
