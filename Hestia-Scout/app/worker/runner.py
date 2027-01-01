import os
import time
import logging
import requests
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.long_job import LongJob
from hestia_common.mail_client import read_result
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from core import scout_settings
from core.archive_client import ArchiveClient, ArchiveDown
from core.atlas_client import FetchResult
from domain.kinds import for_rent
from domain.listing_key import listing_key
from domain.house_entity import HouseEntity
from domain.places import city_of
from domain.wish import facts_of, judge
from tools.geocoding import GeocodingService
from worker.extractor import (
    GONE_HTTP,
    PAGE_READER,
    enrich_payload_from_listing,
    page_to_read,
    enrich_payload_geolocation,
    has_position,
    get_extractor_brain,
    normalize_listing_url,
    parse_ai_entities,
    payload_from_text,
    pick_price,
    to_price,
    with_price,
)
from worker.pre_parser import mail_source, pre_parse_records, select_representative_records
from worker.status_updater import StatusUpdater
from worker.text_facts import read_text, text_to_read


logger = logging.getLogger("hestia_scout.runner")
TEXTS_A_ROUND = 10      # one call of the model each

MAX_UNREADABLE_ATTEMPTS = 3   # an email whose extraction is never valid JSON is marked read after this many tries


GONE = {"sold", "investment_occupied"}


def is_discarded(payload: dict) -> bool:
    return str((payload or {}).get("user_flag") or "").strip().lower() == "discarded"


def is_favorite(payload: dict) -> bool:
    return str((payload or {}).get("user_flag") or "").strip().lower() == "favorite"


# The status of a deleted house: its record holds the address of the listing and nothing else.
FORGOTTEN = "forgotten"
DAY = 86400


def too_old(payload: dict) -> bool:
    """Discarded longer ago than the owner keeps them (0 days = always kept)."""
    days = scout_settings.get_int(scout_settings.DISCARDED_DAYS, 0)
    since = str(payload.get("flagged_at") or "")
    return bool(days and is_discarded(payload) and since and since < (datetime.now(timezone.utc) - timedelta(days=days)).isoformat())


def keeps(payload: dict) -> bool:
    """A favourite, a house with a visit (ahead or done) or with the owner's own words: it stays on the page, marked as gone."""
    note = payload.get("owner_note")
    return (is_favorite(payload) or str(payload.get("visit_at") or "none") != "none"
            or bool(str((note.get("text") if isinstance(note, dict) else note) or "").strip()))


def is_gone(payload: dict) -> bool:
    """To delete: the site itself answered «there is no such page», and the owner has nothing of theirs on the house."""
    return bool(payload.get("gone_at")) and payload.get("_unavailable_http_status") in GONE_HTTP and not keeps(payload)


def not_gone(payload: dict) -> dict:
    """The same house before the site said it was gone (also without the «hidden» that Scout gave it then)."""
    if not payload.get("gone_at"):
        return payload
    return {**payload, "listing_status": "unknown", "gone_at": 0, "_unavailable_http_status": 0, "hidden_as_gone": False,
            **({"user_flag": "none"} if payload.get("hidden_as_gone") else {})}


# How well the emails are read. Raise it when a change finds more in the emails already read: they are read again once.
# 2 (2026-12-31) = the photo of each house, and the houses of Immobiliare.it.
MAIL_READER = 2


def was_read(record: dict) -> bool:
    """An email an older reader went through: its houses are not news, its prices and states are old."""
    return bool((record.get("payload") or {}).get("ai_evaluation"))


def is_hidden(record: dict | None) -> bool:
    """A house that left for good (only its address is kept) or a discarded one on its way out: the next emails do not bring it back."""
    return (record or {}).get("status") == FORGOTTEN or (record or {}).get("status") == "inactive" and is_discarded((record or {}).get("payload"))


def only_known(payload: dict) -> dict:
    """What a new reading of a known house really says: an empty list, ``unknown`` or a «no» that only means «not
    written in the email» must not erase what the listing page or the owner gave before."""
    kept = {k: v for k, v in payload.items() if v not in (None, "", [], {})}
    if str(kept.get("listing_status") or "").endswith("unknown"):
        kept.pop("listing_status")
    if isinstance(kept.get("specs"), dict):
        kept["specs"] = {k: v for k, v in kept["specs"].items() if v not in (None, "", False)}
    return kept


def match_fields(payload: dict) -> dict:
    """Flat fields for the alert filters of Hermes (``city``, ``max_price``, ``min_rooms``, ``min_surface_m2``…
    compare top-level keys). The listing keeps rooms and surface under ``specs`` and has no city field, so an
    alert «houses in <city>» or «at least 3 rooms» never matched a single house."""
    specs = payload.get("specs") if isinstance(payload.get("specs"), dict) else {}
    fields = {"city": city_of(payload) or None, "rooms": specs.get("rooms"), "surface_m2": specs.get("surface_m2"),
              "bedrooms": specs.get("bedrooms"), "bathrooms": specs.get("bathrooms")}
    return {k: v for k, v in fields.items() if v is not None and k not in payload}


def with_history(before: dict, after: dict) -> dict:
    """``after`` that also remembers the price ``before`` had, when it changed."""
    old, new = (before or {}).get("price"), after.get("price")
    if not old or not new or old == new:
        return after
    past = [p for p in (before.get("price_history") or []) if isinstance(p, dict)]
    return {**after, "price_history": [*past, {"at": datetime.now(timezone.utc).isoformat(), "price": old}][-20:]}


class ScoutWorker:
    job = LongJob()                # what it does now, told to the page (main.py gives its own)
    new_houses = 0

    mail_read = staticmethod(lambda results: None)       # tells Iris which emails were read well (set by main)

    def __init__(self, target_domain: str):
        # Mails arrive by push: Iris stores them in Archive (this domain) and rings /api/scout/mail.
        self.target_domain = target_domain
        self.hub_api_url = os.getenv(
            "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

        self.vault = ArchiveClient(
            api_url="",
            hub_api_url=self.hub_api_url,
        )
        self.brain = get_extractor_brain()
        self.geocoder = GeocodingService(user_agent="hestia-scout-worker/1.0")
        self.status_updater = StatusUpdater(
            vault=self.vault, target_domain=target_domain
        )
        self._cycle_counter = 0
        self._alive: dict[str, float] = {}         # site → when one of its listings last opened
        self._llm_failures: dict[int, int] = {}     # email record id → failed extraction attempts

    # ── central settings (Themis, live: read at use time) ─────────────────
    @property
    def reconcile_every_cycles(self) -> int:
        return scout_settings.get_int(scout_settings.RECONCILE_EVERY_CYCLES, 0)

    @property
    def min_batch_size(self) -> int:
        return scout_settings.get_int(scout_settings.BATCH_MIN_SIZE, 1)

    @property
    def max_batch_size(self) -> int:
        return scout_settings.get_int(scout_settings.BATCH_MAX_SIZE, 1)

    @property
    def batch_debounce_seconds(self) -> int:
        return scout_settings.get_int(scout_settings.BATCH_DEBOUNCE, 0)

    @property
    def batch_cooldown_seconds(self) -> int:
        return scout_settings.get_int(scout_settings.BATCH_COOLDOWN, 0)

    @property
    def enable_listing_enrichment(self) -> bool:
        return bool(scout_settings.settings.get(scout_settings.ENRICHMENT_ENABLED))

    def _is_step_pending(self, payload: dict, step_name: str, legacy_key: str | None = None) -> bool:
        pending_steps = payload.get("pending_steps") if isinstance(
            payload.get("pending_steps"), dict) else {}
        if pending_steps.get(step_name) is True:
            return True
        return bool(legacy_key and payload.get(legacy_key) is False)

    def _set_step_pending(self, payload: dict, step_name: str, pending: bool, legacy_key: str | None = None) -> dict:
        updated = dict(payload)
        pending_steps = updated.get("pending_steps") if isinstance(
            updated.get("pending_steps"), dict) else {}
        pending_steps = dict(pending_steps)
        pending_steps[step_name] = bool(pending)
        updated["pending_steps"] = pending_steps
        if legacy_key and legacy_key in updated:
            updated.pop(legacy_key, None)
        return updated

    _old_mails_reopened = False

    def reopen_old_mails(self) -> None:
        """Once per start: what an older version read goes back in the queue (nothing, when it was all read by this)."""
        if self._old_mails_reopened:
            return
        try:
            count = self.vault.read_again(self.target_domain, MAIL_READER)
        except ArchiveDown as exc:              # the next cycle asks again
            logger.warning("[🔄] event=scout_old_mails_not_reopened reason=%s", exc)
            return
        self._old_mails_reopened = True
        logger.info("event=scout_old_mails_reopened count=%d reader=%d", count, MAIL_READER)

    def _save(self, record: dict, payload: dict, status: str | None = None) -> bool:
        """Write only what this pass changed on ``record`` (Archive merges the payload key by key). The maintenance
        reads every house, then works for minutes on the pages: writing the whole payload back put the owner's mark
        and corrected state of before over the ones given meanwhile."""
        before = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        changed = {k: v for k, v in payload.items() if k not in before or before[k] != v}
        return self.vault.upsert_entity({
            "entity_id": str(record.get("entity_id")), "domain": record.get("domain") or self.target_domain,
            "status": status or record.get("status") or "active", "payload": changed})

    def _read_texts(self, records: list[dict]) -> None:
        """What the texts say and the data do not: a few houses each round, the newest first; the others wait for the
        next one, and a model that does not answer twice in a row is left alone until then."""
        waiting = [r for r in records if r.get("entity_id") and isinstance(r.get("payload"), dict) and text_to_read(r["payload"])
                   and not is_discarded(r["payload"])]
        waiting.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
        read = failed = 0
        for record in waiting[:TEXTS_A_ROUND]:
            payload = read_text(record["payload"])
            if payload and self._save(record, payload):
                record["payload"], read, failed = payload, read + 1, 0
            else:
                failed += 1
                if failed == 2:
                    break
        if waiting:
            logger.info("event=scout_texts_read read=%d waiting=%d", read, len(waiting) - read)

    def _price_changed(self, entity_id: str, before: dict, after: dict) -> None:
        """Tell Hermes about a cheaper house (it writes to the owner only when the price is below the last one told).
        A discarded or sold house says nothing."""
        old, new = before.get("price"), after.get("price")
        if not old or not new or new >= old or is_discarded(after) or after.get("listing_status") in GONE:
            return
        logger.info("event=listing_price_drop entity_id=%s old=%s new=%s", entity_id, old, new)
        self._publish_entity_event(entity_id, after)

    def _publish_entity_event(self, entity_id: str, payload: dict) -> bool:
        """Publish entity.upserted to Hermes via Hub. Returns True on success (or when the owner wants no notices)."""
        if not scout_settings.settings.get(scout_settings.NOTIFY_ENABLED, True):
            return True
        # _link: the WebUI opens the listing in Scout's plugin page (several → the list page).
        wish = scout_settings.wish()          # the notice «New houses» asks for ``wanted`` (core/alert.py)
        link = {"module": "scout", "page": f"houses/{listing_key(str(entity_id))}", "list": "houses"}
        event_payload = {
            "event_type": "entity.upserted",
            "domain": self.target_domain,
            "entity_id": str(entity_id),
            "payload": {**(payload or {}), **match_fields(payload or {}), "_link": link,
                        "wanted": bool(wish) and judge(facts_of(payload or {}), payload or {}, wish)["fits"],
                        **({"_voice": True} if scout_settings.settings.get(scout_settings.NOTIFY_VOICE, False) else {})},
        }
        route_body = {
            "method": "POST",
            "body": event_payload,
            "headers": {},
            "query": {},
            "timeout_seconds": 8,
        }
        hub_endpoint = f"{self.hub_api_url}/route/hermes/api/events/ingest"
        try:
            response = requests.post(
                hub_endpoint,
                json=route_body,
                timeout=8,
            )
            if response.status_code != 200:
                logger.warning(
                    "event=hermes_route_call_failed_hub Hermes route call failed via Hub | entity_id=%s status=%s body=%s",
                    entity_id,
                    response.status_code,
                    response.text[:250],
                )
                return False

            routed = response.json() or {}
            routed_status = int(routed.get("status_code", 500) or 500)
            if routed_status >= 400:
                logger.warning(
                    "event=hermes_rejected_event_hub Hermes rejected event via Hub | entity_id=%s routed_status=%s target=%s payload=%s",
                    entity_id,
                    routed_status,
                    routed.get("target"),
                    str(routed.get("payload"))[:250],
                )
                return False

            logger.info(
                "event=hermes_event_published_hub Hermes event published via Hub | entity_id=%s target=%s",
                entity_id,
                routed.get("target"),
            )
            return True
        except Exception as error:
            logger.warning(
                "event=failed_publishing_event_hermes_hub Failed publishing event to Hermes via Hub | error=%s",
                error,
            )
            return False

    def reconcile_entities(self):
        logger.info(
            "event=scout_reconciliation_checking_existing_entities \n[🧹] Scout reconciliation: checking existing entities for missing geo/date/url...")

        records = self.vault.get_entity_records(
            domain=self.target_domain, status="active", limit=2000)
        if not records:
            logger.info(
                "event=active_entities_found_reconciliation [🧹] No active entities found for reconciliation.")
            return

        enriched = 0
        for record in records:
            entity_id = record.get("entity_id")
            payload = record.get("payload") if isinstance(
                record.get("payload"), dict) else {}
            if not entity_id or not payload:
                continue

            if has_position(payload):
                continue

            enriched_payload = enrich_payload_geolocation(
                payload, self.geocoder)
            new_location = enriched_payload.get("location") if isinstance(
                enriched_payload.get("location"), dict) else {}
            if new_location.get("lat") is None and not payload.get("location"):
                continue                                # nothing found, nothing wrong to take away

            if self._save(record, enriched_payload):
                record["payload"] = enriched_payload        # the steps below work on what is stored now
                enriched += 1

        logger.info(
            "event=reconciliation_geo_enrichment_complete_entities Reconciliation geo enrichment complete | enriched=%s",
            enriched,
        )

        # ── Listing enrichment retry ───────────────────────────────────────────
        # Any entity with pending_steps.listing_content_enrichment=true
        # is retried here (legacy atlas_enriched=False is still read), and the houses an older reader went through.
        if self.enable_listing_enrichment:
            enrichment_retried = 0
            enrichment_failed_again = 0
            failed_in_a_row: dict[str, int] = {}        # by site: one that blocks does not stop the other
            for record in records:
                entity_id = record.get("entity_id")
                payload = record.get("payload") if isinstance(
                    record.get("payload"), dict) else {}
                if not entity_id or not payload:
                    continue

                if not page_to_read(payload):
                    continue

                site = urlparse(str(payload.get("url") or entity_id)).netloc
                if failed_in_a_row.get(site, 0) >= 3:
                    continue
                logger.info(
                    "event=retrying_listing_enrichment Retrying listing enrichment | entity_id=%s",
                    entity_id,
                )
                enriched_payload = enrich_payload_from_listing(payload)
                if self._is_step_pending(
                    enriched_payload,
                    "listing_content_enrichment",
                    legacy_key="atlas_enriched",
                ):
                    enrichment_failed_again += 1
                    failed_in_a_row[site] = failed_in_a_row.get(site, 0) + 1
                    if failed_in_a_row[site] == 3:
                        logger.warning("[🔄] event=atlas_circuit_breaker site=%s failed=3 next_try=next_cycle", site)
                    continue

                enriched_payload = self._set_step_pending(
                    enriched_payload,
                    "listing_content_enrichment",
                    False,
                    legacy_key="atlas_enriched",
                )
                enriched_payload["page_reader"] = PAGE_READER
                enriched_payload = enrich_payload_geolocation(enriched_payload, self.geocoder)     # a better address: searched again

                enriched_payload = with_history(payload, enriched_payload)
                if self._save(record, enriched_payload):
                    record["payload"] = enriched_payload
                    self._price_changed(entity_id, payload, enriched_payload)
                    enrichment_retried += 1
                    failed_in_a_row[site] = 0
                    logger.info(
                        "event=listing_enrichment_succeeded Listing enrichment succeeded | entity_id=%s",
                        entity_id,
                    )

            if enrichment_retried or enrichment_failed_again:
                logger.info(
                    "event=listing_enrichment_retry_complete Listing enrichment retry complete | succeeded=%s pending=%s",
                    enrichment_retried,
                    enrichment_failed_again,
                )

        self._read_texts(records)

        # ── Notification retry ──────────────────────────────────────────────────
        # Entities marked pending for dispatch were successfully stored in
        # Archive but the Hermes/Hub call failed at the time. Re-fetch fresh
        # records (enrichment retry above may have just updated some of them)
        # and notify Hermes for any that are still pending.
        # We intentionally notify even if enrichment is still pending — the user
        # deserves to know about the entity even with partial data.
        logger.info(
            "event=checking_entities_pending_hermes_notification [🔔] Checking for entities pending Hermes notification...")
        fresh_records = self.vault.get_entity_records(
            domain=self.target_domain, status="active", limit=2000)
        hermes_retried = 0
        hermes_still_pending = 0
        for record in (fresh_records or []):
            entity_id = record.get("entity_id")
            payload = record.get("payload") if isinstance(
                record.get("payload"), dict) else {}
            if not entity_id or not payload:
                continue
            if not self._is_step_pending(
                payload,
                "event_dispatch",
                legacy_key="hermes_notified",
            ) or is_discarded(payload):
                continue  # Not pending; skip

            logger.info(
                "event=retrying_hermes_notification Retrying Hermes notification | entity_id=%s",
                entity_id,
            )
            ok = self._publish_entity_event(entity_id, payload)
            if ok:
                # Clear the pending flag in archive
                notified_payload = self._set_step_pending(
                    payload,
                    "event_dispatch",
                    False,
                    legacy_key="hermes_notified",
                )
                self._save(record, notified_payload)
                hermes_retried += 1
                logger.info(
                    "event=hermes_notification_sent Hermes notification sent | entity_id=%s",
                    entity_id,
                )
            else:
                hermes_still_pending += 1

        if hermes_retried or hermes_still_pending:
            logger.info(
                "event=hermes_retry_complete Hermes retry complete | notified=%s pending=%s",
                hermes_retried,
                hermes_still_pending,
            )

        cleanup_result = self.vault.cleanup_entities(
            domain=self.target_domain,
            # Only rows without a link are junk. Coordinates used to be required too: every house the map
            # service could not place was deleted at each cycle (favourites included).
            required_fields=["url"],
            require_created_at=True,
            dry_run=False,
        )
        if cleanup_result:
            logger.info(
                "event=cleanup_complete_scanned_deleted Cleanup complete | scanned=%s deleted=%s",
                cleanup_result.get("scanned", 0),
                cleanup_result.get("deleted", 0),
            )

        # ── Pruning: archive sold / investment_occupied listings ─────────────
        # A house with something of the owner stays on its page with its state: they must see that it is gone. A hidden one
        # stays among the hidden ones until it is deleted.
        prune_statuses = GONE
        pruned = 0
        for record in (records or []):
            entity_id = record.get("entity_id")
            payload = record.get("payload") if isinstance(
                record.get("payload"), dict) else {}
            if not entity_id or not payload:
                continue
            listing_status = str(
                payload.get("listing_status", "") or ""
            ).strip().lower()
            if listing_status not in prune_statuses or is_discarded(payload) or keeps(payload):
                continue
            self._save(record, payload, status="inactive")
            pruned += 1
            logger.info(
                "event=entity_pruned_inactive entity_id=%s listing_status=%s",
                entity_id, listing_status,
            )

        if pruned:
            logger.info(
                "event=pruning_complete Pruning complete | pruned=%s statuses=%s",
                pruned, sorted(prune_statuses),
            )

        # ── Discarded houses leave the page after a while ────────────────────
        self._forget_old_discarded(records or [])

        # ── URL availability recheck for active listings ───────────────────
        # Periodically re-fetch listing pages to detect sold/removed listings
        # that weren't caught by keyword scanning at ingestion time.
        url_recheck_count = 0
        url_sold_count = 0
        recheck_failed: dict[str, int] = {}
        for record in (records or []):
            entity_id = record.get("entity_id")
            payload = record.get("payload") if isinstance(
                record.get("payload"), dict) else {}
            if not entity_id or not payload:
                continue
            # Only recheck listings that are still active and available
            _status = str(payload.get("listing_status", "") or "").strip().lower()
            if _status in prune_statuses:
                continue  # already handled above
            _url = str(payload.get("url") or "").strip()
            if not _url:
                continue
            # Skip if we already have pending enrichment (will be retried above)
            if self._is_step_pending(payload, "listing_content_enrichment"):
                continue
            # Only recheck listings not checked in the last 24h (a discarded one: in the last week, only to know if it still exists)
            _last_check = payload.get("_last_url_check_ts") or 0
            if isinstance(_last_check, (int, float)) and _last_check > time.time() - DAY * (7 if is_discarded(payload) else 1):
                continue

            site = urlparse(_url).netloc
            if recheck_failed.get(site, 0) >= 3:
                continue
            enriched = enrich_payload_from_listing(payload, timeout_seconds=15)
            url_recheck_count += 1
            if self._is_step_pending(enriched, "listing_content_enrichment"):
                recheck_failed[site] = recheck_failed.get(site, 0) + 1
                if recheck_failed[site] == 3:     # the page service is down or blocked: try again next cycle
                    logger.warning("[🔄] event=url_recheck_circuit_breaker site=%s failed=3", site)
                continue
            recheck_failed[site] = 0
            if (enriched.get("house_read_at") or 0) > (payload.get("house_read_at") or 0):
                self._alive[site] = time.time()
            if is_discarded(payload):
                gone = {k: enriched[k] for k in ("gone_at", "_unavailable_http_status", "listing_status") if enriched.get("gone_at") and k in enriched}
                self._save(record, {**payload, **gone, "_last_url_check_ts": time.time()})
                continue
            new_status = str(enriched.get("listing_status", "") or "").strip().lower()
            if new_status in prune_statuses and _status not in prune_statuses:
                self._save(record, enriched, status="active" if keeps(payload) else "inactive")
                url_sold_count += 1
                logger.info(
                    "event=url_recheck_found_sold entity_id=%s old_status=%s url=%s",
                    entity_id, _status, _url[:100],
                )
            else:
                # Remember the check even when nothing changed: without it every listing page was opened
                # again at every cycle (one per arriving mail).
                enriched = with_history(payload, enriched)
                enriched["_last_url_check_ts"] = time.time()
                self._save(record, enriched)
                self._price_changed(entity_id, payload, enriched)

        if url_recheck_count:
            logger.info(
                "event=url_recheck_complete URL recheck complete | checked=%s sold=%s",
                url_recheck_count, url_sold_count,
            )

        self._forget_gone()

    def run_cycle(self) -> int:
        """Main work cycle for the Scout worker.

        Optimized pipeline (mails arrive by push: Iris already stored them in Archive):
        1. (gone: Scout used to command a mail fetch here)
        2. Fetch all unevaluated email records.
        3. Pre-parse every email (no LLM) to extract listing URLs.
        4. Load all known entity IDs from Archive for the domain.
        5. Classify each URL as new or existing.
        6. Status-update path: existing URLs not covered by LLM records
           → keyword scan → patch listing_status if changed.
        7. LLM extraction path: one representative record per new URL
           (deduplicated) + unclassified records (no detected URLs).
        8. Mark all email records as parsed (except the ones the model did not answer for).

        Returns how many emails were left waiting for a model answer (the caller plans a retry).
        """
        logger.info(
            "event=hestia_scout_activating_parser_extractor === Hestia-Scout: Activating Parser & Extractor ===")
        self._cycle_counter += 1
        t_cycle = time.perf_counter()

        if self.reconcile_every_cycles > 0 and self._cycle_counter % self.reconcile_every_cycles == 0:
            self.reconcile_entities()

        # ── 1. Fetch emails ──────────────────────────────────────────
        logger.info(
            "event=checking_vault_unread_emails \n[*] Checking Vault for unread emails...")
        pending_records = self.vault.get_unevaluated(domain=self.target_domain)
        if not pending_records:
            logger.info(
                "event=new_emails_found_going_back [*] No new emails found. Going back to sleep.")
            return 0

        if len(pending_records) < max(1, self.min_batch_size):
            logger.info(
                "event=only_emails_found Waiting for minimum batch size | emails_found=%s min_batch_size=%s",
                len(pending_records),
                self.min_batch_size,
            )
            return 0

        if self.batch_debounce_seconds > 0:
            logger.info(
                "event=debounce_window_active Debounce window active | seconds=%s",
                self.batch_debounce_seconds,
            )
            time.sleep(self.batch_debounce_seconds)
            pending_records = self.vault.get_unevaluated(
                domain=self.target_domain)
            if not pending_records:
                logger.info(
                    "event=pending_records_after_debounce [*] No pending records after debounce.")
                return 0

        logger.info(
            "event=found_unread_emails_process Found unread emails to process | count=%s",
            len(pending_records),
        )

        # ── 2. Pre-parse: extract URLs from all emails without LLM ───
        t_pre = time.perf_counter()
        logger.info(
            "event=pre_parse_extracting_listing_urls [PRE-PARSE] Extracting listing URLs from all emails (no LLM)...")
        self.job.step(tr("I read the emails of the property sites"), 0, len(pending_records))
        parsed = pre_parse_records(pending_records)

        total_unique_urls = len(parsed.url_to_record_ids)
        logger.info(
            "event=pre_parse_found_unique_listing Pre-parse URL summary | unique_urls=%s emails=%s unclassified=%s",
            total_unique_urls,
            len(pending_records),
            len(parsed.unclassified_record_ids),
        )
        logger.info(
            "event=pre_parse_done ms=%d urls=%s emails=%s",
            int((time.perf_counter() - t_pre) * 1000),
            total_unique_urls,
            len(pending_records),
        )

        # ── 3. Load all known entity IDs from Archive ────────────────
        logger.info(
            "event=dedup_loading_known_entity_ids [DEDUP] Loading known entity IDs from Archive...")
        try:
            known_entities = self.vault.get_entity_map(domain=self.target_domain)
            hidden = {url: r for status in (FORGOTTEN, "inactive") for url, r in self.vault.get_entity_map(domain=self.target_domain, status=status).items() if is_hidden(r)}
        except ArchiveDown:         # with an empty list every known house would be read again and told as new
            logger.warning("[🔄] event=scout_known_houses_unreadable waiting=%d", len(pending_records))
            return len(pending_records)
        known_entities = {**hidden, **known_entities}
        known_entity_ids = set(known_entities)
        logger.info(
            "event=dedup_entities_already_archive Existing entities loaded from Archive | count=%s",
            len(known_entity_ids),
        )

        new_urls: set[str] = set()
        existing_urls: set[str] = set()
        for url in parsed.url_to_record_ids:
            if is_hidden(known_entities.get(url)):
                continue
            if url in known_entity_ids:
                existing_urls.add(url)
            else:
                new_urls.add(url)

        logger.info(
            "event=dedup_classification_urls Dedup classification complete | new=%s existing=%s",
            len(new_urls),
            len(existing_urls),
        )

        # ── 4. Select representative records for LLM extraction ──────
        # One record per new URL (deduplicated) + all unclassified records.
        representative_ids = select_representative_records(
            new_urls=new_urls,
            url_to_record_ids=parsed.url_to_record_ids,
            record_id_to_clean_text=parsed.record_id_to_clean_text,
        )
        representative_ids.update(parsed.unclassified_record_ids)

        logger.info(
            "event=llm_records_queued_llm_extraction LLM extraction queue built | queued=%s new_urls=%s unclassified=%s",
            len(representative_ids),
            len(new_urls),
            len(parsed.unclassified_record_ids),
        )

        # ── 5. Status-update path for already-known listings ─────────
        # Only process existing URLs whose covering records are NOT already
        # going to the LLM (those will be re-upserted by the LLM path).
        status_update_count = 0
        already_read = {r["id"] for r in pending_records if was_read(r)}
        for url in existing_urls:
            covering_record_ids = parsed.url_to_record_ids.get(url, [])
            if any(rid in representative_ids and rid not in already_read for rid in covering_record_ids):
                # The LLM path will refresh this entity — skip.
                continue

            # Only the part of each email about this house: an alert lists many of them.
            existing_entity = known_entities.get(url) or {}
            self._add_photo(existing_entity, parsed.photos.get(url))
            covering_record_ids = [rid for rid in covering_record_ids if rid not in already_read]
            if not covering_record_ids:
                continue                    # only old emails: their price and state are not today's
            combined_text = "\n\n".join(
                parsed.url_text.get((rid, url)) or parsed.record_id_to_clean_text.get(rid, "")
                for rid in covering_record_ids
            )
            self._update_price(url, [a for rid in covering_record_ids for a in parsed.url_amounts.get((rid, url), [])],
                               existing_entity)
            updated = self.status_updater.check_and_update(
                entity_id=url,
                combined_email_text=combined_text,
                existing_entity=existing_entity,
            )
            if updated:
                status_update_count += 1

        logger.info(
            "event=status_existing_listing_updates Existing listing status updates complete | count=%s",
            status_update_count,
        )

        # ── 6. LLM extraction path ────────────────────────────────────
        keep_waiting: set[int] = set(parsed.unreadable_record_ids)
        given_up: set[int] = set()
        if not representative_ids:
            logger.info(
                "event=llm_records_require_llm_extraction [LLM] No records require LLM extraction.")
        else:
            record_map = {r["id"]: r for r in pending_records}
            llm_records = [
                record_map[rid]
                for rid in representative_ids
                if rid in record_map
            ]

            batch_size = max(1, self.max_batch_size)
            batches = [
                llm_records[i: i + batch_size]
                for i in range(0, len(llm_records), batch_size)
            ]

            for batch_index, batch in enumerate(batches):
                self.job.step(tr("I take the new houses out of the emails"), batch_index, len(batches))
                logger.info(
                    "event=llm_batch LLM batch start | batch_index=%s batch_total=%s batch_size=%s",
                    batch_index + 1,
                    len(batches),
                    len(batch),
                )
                outcome = self._process_llm_batch(
                    batch_index, batch, parsed.record_id_to_clean_text, parsed, known_entities, already_read
                )
                if outcome != "ok":
                    for record in batch:
                        failures = self._llm_failures.get(record["id"], 0) + 1
                        self._llm_failures[record["id"]] = failures
                        if outcome == "unreadable" and failures >= MAX_UNREADABLE_ATTEMPTS:
                            self._llm_failures.pop(record["id"], None)
                            given_up.add(record["id"])
                            continue        # the model never gives a readable answer for it: stop retrying
                        keep_waiting.add(record["id"])
                if outcome == "model_unavailable":
                    # The model did not answer (out of quota, offline, too slow): the remaining emails wait
                    # in Archive for the next cycle instead of being marked read with no house taken out.
                    for later in batches[batch_index + 1:]:
                        keep_waiting.update(r["id"] for r in later)
                    logger.warning("[🔄] event=scout_llm_unavailable_emails_kept waiting=%d", len(keep_waiting))
                    break
                if outcome == "ok":
                    for record in batch:
                        self._llm_failures.pop(record["id"], None)

                logger.info(
                    "event=cooling_down Cooling down for RPM limits | seconds=%s",
                    self.batch_cooldown_seconds,
                )
                time.sleep(max(0, self.batch_cooldown_seconds))

        # ── 7. Mark ALL email records as parsed ───────────────────────
        # Records that went through neither path (e.g. empty-text emails)
        # are marked skipped_empty so they don't accumulate.
        done = []
        for record in pending_records:
            record_id = record["id"]
            if record_id in keep_waiting:
                continue                    # back in the next cycle (next mail, «Check emails» or restart)
            clean_text = parsed.record_id_to_clean_text.get(record_id, "")
            if len(clean_text) <= 20:
                self.vault.save_evaluation(
                    record_id, {"status": "skipped_empty", "reader": MAIL_READER})
            else:
                self.vault.save_evaluation(record_id, {"status": "parsed", "reader": MAIL_READER})
            why = tr("There is no text I can read in it") if len(clean_text) <= 20 else tr("I could not take the houses out of it") if record_id in given_up else ""
            done.append(read_result(record, not why, why))
        self.mail_read(done)

        logger.info(
            "event=cycle_complete ms=%d waiting=%d \n[✓] Cycle complete.",
            int((time.perf_counter() - t_cycle) * 1000), len(keep_waiting),
        )
        return len(keep_waiting)

    # ─────────────────────────────────────────────────────────────────
    #  Private helpers
    # ─────────────────────────────────────────────────────────────────

    def _update_price(self, url: str, amounts: list[int], record: dict) -> None:
        """A known house comes back in an alert with another price («price drop» emails): store it and tell."""
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        old = payload.get("price")
        new = pick_price(amounts, old) if old and amounts else None
        if not new or new == old:
            return
        updated = with_history(payload, with_price(payload, new, old))
        if self._save(record, updated):
            record["payload"] = updated             # the status scan writes on top of this
            logger.info("event=listing_price_updated entity_id=%s old=%s new=%s", url, old, new)
            self._price_changed(url, payload, updated)

    def _add_photo(self, record: dict, photo: str | None) -> None:
        """A known house without a picture takes the one of the email."""
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        if photo and payload and not payload.get("image") and self._save(record, {**payload, "image": photo}):
            record["payload"] = {**payload, "image": photo}

    def _forget(self, entity_id: str, still) -> bool:
        """Delete a house: everything known of it goes, only the address stays so that an email does not bring it back.
        It is read again first: the owner may have put it back while the pages were being opened."""
        try:
            houses = {**self.vault.get_entity_map(domain=self.target_domain, status="inactive"), **self.vault.get_entity_map(domain=self.target_domain)}
        except ArchiveDown:
            return False
        if entity_id not in houses or not still(houses[entity_id].get("payload") or {}):
            return False
        return self.vault.upsert_entity({"entity_id": entity_id, "domain": self.target_domain, "status": FORGOTTEN, "replace": True,
                                         "payload": {"url": entity_id, "forgotten_at": datetime.now(timezone.utc).isoformat()}})

    def _forget_old_discarded(self, records: list[dict]) -> None:
        for record in records:
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            if is_discarded(payload) and not payload.get("flagged_at"):        # discarded before the date was kept: its time starts now
                self._save(record, {**payload, "flagged_at": datetime.now(timezone.utc).isoformat()})
        try:
            left = self.vault.get_entity_map(domain=self.target_domain, status="inactive").values()       # taken off the page by an older version
        except ArchiveDown:
            left = []
        for record in [*records, *left]:
            if too_old(record.get("payload") or {}) and self._forget(str(record.get("entity_id")), too_old):
                logger.info("event=scout_discarded_deleted entity_id=%s", record.get("entity_id"))

    def _forget_gone(self) -> None:
        """A listing that is gone is looked at again every day for a month. Deleted when the site answers 404 or 410 both times, a
        day apart; back on the page when its house is read again. A block, an error or a page without a house changes nothing, and
        nothing is deleted while no house of that site is read: a site that says «not there» to everything is not believed."""
        try:
            houses = {**self.vault.get_entity_map(domain=self.target_domain, status="inactive"), **self.vault.get_entity_map(domain=self.target_domain)}
        except ArchiveDown:
            return
        failed: dict[str, int] = {}
        for entity_id, record in houses.items():
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            site = urlparse(str(payload.get("url") or entity_id)).netloc
            now = time.time()
            if (not now - 30 * DAY < (payload.get("gone_at") or 0) < now - DAY or (payload.get("_last_url_check_ts") or 0) > now - DAY
                    or self._alive.get(site, 0) < now - DAY or failed.get(site, 0) >= 3):
                continue
            page = enrich_payload_from_listing({**payload, "listing_status": "unknown"}, timeout_seconds=15)
            if self._is_step_pending(page, "listing_content_enrichment"):
                failed[site] = failed.get(site, 0) + 1
                continue
            failed[site] = 0
            if (page.get("house_read_at") or 0) >= now:
                sold = page.get("listing_status") in GONE and not keeps(payload) and not is_discarded(payload)
                shown = {"hidden_as_gone": False, "user_flag": "none"} if payload.get("hidden_as_gone") else {}
                self._save(record, {**page, **shown, "_last_url_check_ts": now}, status="inactive" if sold else "active")
                logger.info("event=scout_gone_is_back entity_id=%s", entity_id)
            elif page.get("gone_at", 0) <= now - DAY and page.get("_unavailable_http_status") in GONE_HTTP and self._forget(entity_id, is_gone):
                logger.info("event=scout_gone_deleted entity_id=%s", entity_id)
            else:
                said = {k: page[k] for k in ("gone_at", "_unavailable_http_status") if k in page}
                self._save(record, {**payload, **said, "_last_url_check_ts": now})

    def gone_opened(self, url: str) -> str:
        """The owner opened a listing and the site told them it is not there. → ``hidden`` (the first time: they can put it back) |
        ``deleted`` (again, a day or more later) | ``kept`` (it has something of theirs) | ``unknown`` (not a house of the list)."""
        houses = {**self.vault.get_entity_map(domain=self.target_domain, status="inactive"), **self.vault.get_entity_map(domain=self.target_domain)}
        record = houses.get(url)
        if not record:
            return "unknown"
        before = record.get("payload") or {}
        done = "kept" if keeps(before) else "hidden"
        if is_gone(before) and before["gone_at"] < time.time() - DAY:
            done = "deleted" if self._forget(url, is_gone) else "kept"
        else:
            first = before.get("gone_at") if before.get("_unavailable_http_status") in GONE_HTTP else 0
            hide = {"user_flag": "discarded", "flagged_at": datetime.now(timezone.utc).isoformat(), "hidden_as_gone": True}
            self._save(record, {**before, "gone_at": first or time.time(), "_unavailable_http_status": 404, "listing_status": "sold",
                                **(hide if done == "hidden" and not is_discarded(before) else {})}, status="active")
        logger.info("event=scout_gone_opened entity_id=%s done=%s", url, done)
        return done

    def _store_house(self, entity_id: str, payload: dict, known: dict | None, status: str = "active",
                     tell: bool = True, page: FetchResult | None = None, mail: str = "") -> bool:
        """Complete one house (position, page), store it and tell Hermes. ``mail`` = id in Gmail of the email that told of it."""
        payload["url"] = normalize_listing_url(str(payload.get("url") or entity_id)) or entity_id
        t_geo = time.perf_counter()
        payload = enrich_payload_geolocation(payload, self.geocoder)
        logger.info("event=geo_enrich_done ms=%d entity_id=%s", int((time.perf_counter() - t_geo) * 1000), entity_id)
        if page or self.enable_listing_enrichment:
            payload = enrich_payload_from_listing(payload, page=page)
        house = HouseEntity.from_extracted(entity_id=entity_id, payload=payload, domain=self.target_domain, status=status)
        payload = house.payload.model_dump(mode="json")
        body = house.to_archive_upsert_payload()
        before = (known or {}).get("payload") if isinstance((known or {}).get("payload"), dict) else {}
        if known:
            if (before.get("location") or {}).get("source") not in (None, "nominatim"):
                body["payload"].pop("location", None)       # the portal's own position is better than a search on the map
                payload.pop("location", None)
            payload = {**before, **only_known(payload)}
            body["payload"] = with_history(before, only_known(body["payload"]))
        if mail and not before.get("from_mail"):
            body["payload"]["from_mail"] = mail           # «where do I know it from»: the first email
        location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
        logger.info("event=entity_processed entity_id=%s geo=%s summary_len=%d known=%s", house.entity_id,
                    "yes" if location.get("lat") is not None else "no", len(str(payload.get("summary") or "")), bool(known))
        if not self.vault.upsert_entity(body):
            return False
        self.new_houses += known is None
        if not tell or is_discarded(payload) or payload.get("listing_status") in GONE:
            return True                             # the owner said no to this house, or it is gone: no notification
        if not self._publish_entity_event(entity_id=house.entity_id, payload=payload):
            # Mark as pending notification so reconcile can retry when Hermes / Hub recovers.
            pending = self._set_step_pending(payload, "event_dispatch", True, legacy_key="hermes_notified")
            self.vault.upsert_entity({"entity_id": house.entity_id, "domain": self.target_domain, "status": house.status,
                                      "payload": {"pending_steps": pending["pending_steps"]}})
        return True

    def _opened(self, url: str, page: FetchResult) -> tuple[str, dict | None, dict, dict]:
        """(why it is left out: ``nothing`` | ``rental`` | empty, the house already known, what it said before, what the page says)."""
        houses = {**self.vault.get_entity_map(domain=self.target_domain, status="inactive"), **self.vault.get_entity_map(domain=self.target_domain)}
        record = houses.get(url)
        before = (record or {}).get("payload") if isinstance((record or {}).get("payload"), dict) else {}
        payload = enrich_payload_from_listing(not_gone(before) or {"url": url}, page=page)
        why_not = ""
        if self._is_step_pending(payload, "listing_content_enrichment") or not payload.get("title") or not (payload.get("price") or payload.get("specs")):
            why_not = "nothing"
        elif not record and for_rent(payload):
            why_not = "rental"
        return why_not, record, before, payload

    def left_out(self, url: str, page: FetchResult) -> str:
        """Quick, for the owner who is looking at the page: ``nothing`` (no listing in it) | ``rental`` | empty (it is taken)."""
        return self._opened(url, page)[0]

    def read_opened(self, url: str, page: FetchResult) -> str:
        """A listing the owner opened in their own browser: its house is completed, or becomes a house of the list (no
        notice: they are looking at it). → ``read`` | ``nothing`` (not a listing, or the site's check) | ``rental`` (left out) | ``not_stored``."""
        why_not, record, before, payload = self._opened(url, page)
        if why_not:
            logger.info("event=scout_opened_page_left_out url=%s why=%s", url, why_not)
            return why_not
        if record:
            payload = with_history(before, enrich_payload_geolocation(payload, self.geocoder))
            stored = self._save(record, payload, status="active" if before.get("gone_at") and not payload.get("gone_at") else None)
            if stored:
                self._price_changed(url, before, payload)
        else:
            stored = self._store_house(url, {"url": url}, None, tell=False, page=page)
        logger.info("event=scout_opened_page_read url=%s known=%s stored=%s", url, bool(record), stored)
        if not stored:
            return "not_stored"
        saved = self.vault.get_entity_map(domain=self.target_domain).get(url)
        if saved:
            self._read_texts([saved])
        return "read"

    def _process_llm_batch(
        self,
        batch_index: int,
        batch: list[dict],
        record_id_to_clean_text: dict[int, str],
        parsed=None,
        known_entities: dict[str, dict] | None = None,
        already_read: set[int] | None = None,
    ) -> str:
        """Run LLM extraction on one batch of email records.

        Returns ``"ok"``, ``"model_unavailable"`` (no answer: the caller stops and the emails wait),
        ``"unreadable"`` (an answer that is not the JSON asked: the emails are retried a few times) or
        ``"not_stored"`` (Archive refused a house: the emails wait).
        """
        t_batch = time.perf_counter()
        combined_text_to_read = ""
        for item_index, record in enumerate(batch):
            record_id = record["id"]
            clean_text = record_id_to_clean_text.get(record_id) or (
                mail_source(record)
                + " "
                + record.get("payload", {}).get("title", "")
            )
            if isinstance(clean_text, str) and len(clean_text) > 20:
                combined_text_to_read += f"\n\n--- EMAIL {item_index + 1} ---\n{clean_text}"

        if not combined_text_to_read.strip():
            logger.info(
                "event=all_emails_this_batch_were [!] All emails in this batch were empty. Skipping.")
            logger.info(
                "event=llm_batch_done ms=%d batch=%s entities=0",
                int((time.perf_counter() - t_batch) * 1000),
                batch_index + 1,
            )
            return "ok"

        ai_response = self.brain.evaluate(combined_text_to_read)
        raw_text = ai_response.get("raw_response", "").strip()

        if ai_response.get("error"):
            logger.warning(
                "event=ai_evaluate_error AI evaluate error | error=%s",
                ai_response.get("error"),
            )
            logger.info(
                "event=llm_batch_done ms=%d batch=%s error=true",
                int((time.perf_counter() - t_batch) * 1000),
                batch_index + 1,
            )
            return "model_unavailable"

        try:
            extracted_data = parse_ai_entities(raw_text)
            found_entities = 0
            logger.info(
                "event=ai_parsed_entities_from_ai Parsed entities from AI response | count=%s",
                len(extracted_data),
            )

            known_entities = known_entities or {}
            batch_ids = [r["id"] for r in batch]
            mail_of = {r["id"]: str((r.get("payload") or {}).get("gmail_id") or "") for r in batch}
            # Links of these emails: what the model answers is checked against them.
            links = {u: rid for rid in batch_ids for u in (parsed.record_id_to_urls.get(rid) or [])} if parsed else {}
            old_ids = already_read or set()

            def is_news(url: str) -> bool:      # in at least one email never read before, not only in the one read here
                return any(rid not in old_ids for rid in (parsed.url_to_record_ids.get(url) if parsed else None) or [-1])
            stored: set[str] = set()
            lost = 0
            for item in extracted_data:
                if not isinstance(item, dict):
                    continue
                payload = item.get("payload") if isinstance(item.get("payload"), dict) else dict(item)
                entity_id = normalize_listing_url(str(item.get("entity_id") or payload.get("url") or ""))
                if links and entity_id not in links:
                    entity_id = normalize_listing_url(str(payload.get("url") or ""))
                if not entity_id.startswith("http") or (links and entity_id not in links):
                    logger.warning("[🔄] event=extracted_link_not_in_email link=%s", entity_id[:120])
                    continue                        # a link the model made up: the check below adds the real one
                if entity_id in stored or is_hidden(known_entities.get(entity_id)):
                    continue
                stored.add(entity_id)
                old = links.get(entity_id) in old_ids
                if old and entity_id in known_entities:
                    self._add_photo(known_entities[entity_id], parsed.photos.get(entity_id))
                    continue                        # an old email says nothing new of a house already here
                payload["url"] = entity_id
                payload["image"] = payload.get("image") or (parsed.photos.get(entity_id) if parsed else None)
                if links:                           # the price written next to the link wins over a misread one
                    amounts = parsed.url_amounts.get((links[entity_id], entity_id)) or []
                    if amounts and to_price(payload.get("price")) not in amounts:
                        payload["price"] = pick_price(amounts)
                if self._store_house(entity_id, payload, known_entities.get(entity_id), tell=is_news(entity_id),
                                     mail=mail_of.get(links.get(entity_id), "")):
                    found_entities += 1
                else:
                    lost += 1

            # Houses of these emails the model left out: stored from the email's own words, never lost.
            for url, record_id in links.items():
                if url in stored or url in known_entities:
                    continue
                logger.warning("[🔄] event=listing_missing_from_answer url=%s stored_from=email", url)
                house = payload_from_text(url, parsed.url_text.get((record_id, url), ""),
                                          parsed.url_amounts.get((record_id, url)) or [])
                if self._store_house(url, {**house, "image": parsed.photos.get(url)}, None, tell=is_news(url),
                                     mail=mail_of.get(record_id, "")):
                    found_entities += 1
                else:
                    lost += 1

            logger.info(
                "event=extracted_entities_using Extracted entities | count=%s model=%s",
                found_entities,
                ai_response.get("model_used"),
            )
            logger.info(
                "event=llm_batch_done ms=%d batch=%s entities=%s",
                int((time.perf_counter() - t_batch) * 1000),
                batch_index + 1,
                found_entities,
            )

        except Exception as error:
            # (It used to write debug_broken_batch_<n>.txt in the working folder, i.e. inside the repo.)
            logger.warning(
                "[🔄] event=failed_parse_ai_json error=%s answer_start=%r",
                error, raw_text[:300],
            )
            logger.info(
                "event=llm_batch_done ms=%d batch=%s error=true",
                int((time.perf_counter() - t_batch) * 1000),
                batch_index + 1,
            )
            return "unreadable"
        return "not_stored" if lost else "ok"
