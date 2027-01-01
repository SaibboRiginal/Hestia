"""Pre-parse email records to extract listing URLs without any LLM call.

This is the first stage of the optimized Scout pipeline.  It runs before
any AI call and produces the data structures needed to decide which records
require full LLM extraction vs. a lighter status-update path.
"""

from __future__ import annotations

import logging
import re

from worker.extractor import AMOUNT_RE, amounts_in, normalize_listing_url, sanitize_email_for_ai
from worker.mail_links import LinksUnreadable, open_links

logger = logging.getLogger("hestia_scout.pre_parser")

# Matches markers injected by sanitize_email_for_ai for known property links.
_PROPERTY_LINK_RE = re.compile(
    r"\[PROPERTY_LINK:\s*(https?://[^\]]+)\]",
    re.IGNORECASE,
)


# ─────────────────────────────────────────────────────────────────────
#  Public types
# ─────────────────────────────────────────────────────────────────────

class EmailPreParseResult:
    """Grouping structures derived from a set of raw email records.

    Attributes
    ----------
    url_to_record_ids:
        Maps each discovered normalized listing URL to the list of
        record IDs whose email body mentions that URL.
    record_id_to_urls:
        Maps each record ID to the (possibly empty) list of normalized
        listing URLs found in that email.
    record_id_to_clean_text:
        Maps each record ID to its sanitized plain text (HTML stripped,
        [PROPERTY_LINK:] markers inserted).  Used for downstream
        keyword-based status detection.
    unclassified_record_ids:
        Record IDs from which no listing URL could be extracted.  These
        must still go through the LLM extraction path so that no email
        is silently dropped.
    """

    __slots__ = (
        "url_to_record_ids",
        "record_id_to_urls",
        "record_id_to_clean_text",
        "unclassified_record_ids",
        "url_text",
        "url_amounts",
        "photos",
        "unreadable_record_ids",
    )

    def __init__(self) -> None:
        self.url_to_record_ids: dict[str, list[int]] = {}
        self.record_id_to_urls: dict[int, list[str]] = {}
        self.record_id_to_clean_text: dict[int, str] = {}
        self.unclassified_record_ids: list[int] = []
        # (record id, url) → the part of that email about this listing only (status scan of known houses).
        self.url_text: dict[tuple[int, str], str] = {}
        # (record id, url) → the euro amounts written for this listing in that email.
        self.url_amounts: dict[tuple[int, str], list[int]] = {}
        # url → the photo of the house in the email.
        self.photos: dict[str, str] = {}
        # Emails whose links could not be asked to the portal now: they wait for the next cycle.
        self.unreadable_record_ids: set[int] = set()


# ─────────────────────────────────────────────────────────────────────
#  Core logic
# ─────────────────────────────────────────────────────────────────────

def mail_source(record: dict) -> str:
    """The mail as it was made (links and photos live there); older records keep it in ``body``."""
    payload = record.get("payload") or {}
    return str(payload.get("html") or payload.get("body") or "")


def pre_parse_records(records: list[dict]) -> EmailPreParseResult:
    """Extract listing URLs (and the photo of each house) from all email records without calling an LLM.

    Only URLs that appear as ``[PROPERTY_LINK: ...]`` markers survive the
    sanitizer, so detection is exact.  Records whose emails yield no markers
    (e.g. some Immobiliare.it formats) are placed in
    ``unclassified_record_ids`` and will be sent to the LLM anyway, preserving
    backward-compatible behaviour.
    """
    result = EmailPreParseResult()

    for record in records:
        record_id: int = record["id"]
        raw_html: str = (
            mail_source(record)
            + " "
            + record.get("payload", {}).get("title", "")
        )

        try:
            raw_html, photos = open_links(raw_html)
            result.photos.update(photos)
        except LinksUnreadable as exc:
            logger.warning("[🔄] event=scout_mail_links_unreadable record_id=%s reason=%s", record_id, exc)
            result.unreadable_record_ids.add(record_id)
            continue
        clean_text = sanitize_email_for_ai(raw_html)
        result.record_id_to_clean_text[record_id] = clean_text

        found_urls = _extract_normalized_urls(clean_text)
        result.record_id_to_urls[record_id] = found_urls

        if not found_urls:
            result.unclassified_record_ids.append(record_id)
        else:
            for url in found_urls:
                result.url_to_record_ids.setdefault(url, []).append(record_id)
            for url, text in listing_segments(clean_text).items():
                result.url_text[(record_id, url)] = text
            for url, amounts in listing_amounts(clean_text).items():
                result.url_amounts[(record_id, url)] = amounts

    return result


def select_representative_records(
    new_urls: set[str],
    url_to_record_ids: dict[str, list[int]],
    record_id_to_clean_text: dict[int, str],
) -> set[int]:
    """Choose the minimal set of record IDs that covers all *new* listing URLs.

    For each new URL the record with the most textual content is chosen as
    representative.  Because a single email can mention multiple new URLs, the
    resulting set is automatically deduplicated — if one record is already
    selected as representative for URL A, it also covers URL B in that email
    for free.
    """
    representative_ids: set[int] = set()

    for url in new_urls:
        candidate_ids = url_to_record_ids.get(url, [])
        if not candidate_ids:
            continue
        # Prefer the richest email so the LLM has the most context.
        best_id = max(
            candidate_ids,
            key=lambda rid: len(record_id_to_clean_text.get(rid, "")),
        )
        representative_ids.add(best_id)

    return representative_ids


# ─────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────

def listing_segments(clean_text: str) -> dict[str, str]:
    """Split an alert email by listing: each URL gets its anchor text and what follows its link up to the next
    listing's link. An alert lists many houses, and a status word in one description («under offer») used to
    change the status of every known house of the same email."""
    segments: dict[str, list[str]] = {}
    matches = list(_PROPERTY_LINK_RE.finditer(clean_text))
    covered = -1
    for i, match in enumerate(matches):
        url = normalize_listing_url(match.group(1).strip())
        if match.start() < covered:                     # a second link of the same house, already in its part
            continue
        start = clean_text.rfind("\n", 0, match.start()) + 1      # the anchor text sits on the link's line
        end = len(clean_text)
        for later in matches[i + 1:]:
            if normalize_listing_url(later.group(1).strip()) != url:
                end = clean_text.rfind("\n", match.end(), later.start()) + 1 or later.start()
                break
        covered = end
        segments.setdefault(url, []).append(clean_text[start:end])
    return {url: "\n".join(parts) for url, parts in segments.items()}


def listing_amounts(clean_text: str) -> dict[str, list[int]]:
    """The euro amounts of each listing of an alert. Some portals write the price under the link of the house, others
    above it: which one is read from the whole email, or a house would take the price of its neighbour. An amount
    between two links of the same house (photo and title) is certainly its own."""
    groups: list[list] = []                     # [url, start of its first link, end of its last link]
    for match in _PROPERTY_LINK_RE.finditer(clean_text):
        url = normalize_listing_url(match.group(1).strip())
        if groups and groups[-1][0] == url:
            groups[-1][2] = match.end()
        else:
            groups.append([url, clean_text.rfind("\n", 0, match.start()) + 1, match.end()])
    inside, before, after = [], [], []
    for i, (_url, start, end) in enumerate(groups):
        inside.append(amounts_in(clean_text[start:end]))
        before.append(clean_text[groups[i - 1][2] if i else 0:start])
        after.append(clean_text[end:groups[i + 1][1] if i + 1 < len(groups) else len(clean_text)])

    def distance(texts: list[str], from_end: bool) -> tuple[int, float]:
        """How many houses have no amount on that side, then how far the nearest one is on average."""
        gaps = []
        for text in texts:
            found = list(AMOUNT_RE.finditer(text))
            if found:
                gaps.append(len(text) - found[-1].end() if from_end else found[0].start())
        return len(texts) - len(gaps), (sum(gaps) / len(gaps) if gaps else 0.0)

    above = bool(groups) and distance(before, True) < distance(after, False)
    out: dict[str, list[int]] = {}
    for i, (url, _start, _end) in enumerate(groups):
        amounts = inside[i] or amounts_in(before[i] if above else after[i])
        out.setdefault(url, [])
        out[url] += [a for a in amounts if a not in out[url]]
    return out


def _extract_normalized_urls(clean_text: str) -> list[str]:
    raw_urls = _PROPERTY_LINK_RE.findall(clean_text)
    seen: set[str] = set()
    result: list[str] = []
    for raw in raw_urls:
        normalized = normalize_listing_url(raw.strip())
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result
