"""Abstract base for website-specific listing enrichment.

Each real-estate portal has its own HTML structure. Subclasses implement
site-specific logic for extracting structured data from a listing page.

The LLM handles primary extraction from notification emails; site handlers
augment and verify that data by parsing the actual listing page.
"""

import re
from abc import ABC, abstractmethod
from typing import Optional

from bs4 import BeautifulSoup

from hestia_common.typed_numbers import typed_number


# «250.000» · «250 000» · «1200», with or without cents; never two numbers in one.
_AMOUNT = r"(\d{1,3}(?:\.\d{3})+|\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:,\d{1,2})?"
_MONEY_BEFORE = re.compile(r"€\s?" + _AMOUNT)
_MONEY_AFTER = re.compile(r"(?<![\d.,])" + _AMOUNT + r"\s?€")


def money_in(text: str) -> Optional[int]:
    """The first euro amount of a text, whole: «€ 250.000», «1.667,50 €/m²»."""
    match = _MONEY_BEFORE.search(str(text or "")) or _MONEY_AFTER.search(str(text or ""))
    return int(re.sub(r"\D", "", match.group(1))) or None if match else None


def number_in(text: str) -> Optional[float | int]:
    """The first number of a text as an Italian page writes it: «1.200 m²», «85,5», «85.5»."""
    match = re.search(r"\d[\d.,]*", str(text or ""))
    value = typed_number(match.group(0).strip(".,")) if match else None
    return int(value) if value is not None and value.is_integer() else value


class BaseSiteHandler(ABC):
    """Handles listing enrichment for a specific real-estate website."""

    @property
    @abstractmethod
    def site_name(self) -> str:
        """Human-readable site identifier (e.g. ``'idealista'``)."""

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Return ``True`` if this handler supports the given URL."""

    @abstractmethod
    def enrich(self, soup: BeautifulSoup, payload: dict) -> dict:
        """Enrich *payload* with data extracted from the listing page.

        Args:
            soup: Parsed HTML of the listing page.
            payload: Current entity payload (from LLM + prior enrichment).

        Returns:
            Updated payload dict with any new or improved fields.
        """

    def normalize_url(self, url: str) -> str:
        """Normalize URL for a consistent ``entity_id``.  Override per site."""
        return url.strip()
