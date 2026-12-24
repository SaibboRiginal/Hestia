import logging
import time
from typing import Any
from uuid import uuid4

from .archive_client import ArchiveClient
from .entity_batch_dispatcher import (
    BATCHED_DOMAINS,
    BATCHED_EVENT_TYPES,
    enqueue_entity,
    restore_queued,
    set_publisher as set_batch_publisher,
)
from .matcher import subscription_matches
from .notifications import NotificationCenter
from .oracle_client import narrate
from .hermes_settings import DEDUPE_RECURRING_MAX_AGE, notification_style, recurring_event_types, settings

logger = logging.getLogger("hestia_hermes.service")

# Event types whose dedup is time-limited (settings hermes.dedupe.*): once the
# previous delivery exceeds the max age it is treated as stale, letting a fresh
# notification through. Default 3600 s — matches the Hecate entity_id hourly
# scoping so a persistent auth failure gets at most one alert per hour.


def _dedupe_anchor(payload, question_id, brief_id, event_type, domain, entity_id) -> str:
    """What makes two events "the same notification".

    Explicit ``payload.dedupe_key`` wins, then question/brief ids.  For
    pre-formatted messages (system alerts, Forge, recoveries) the text is part
    of the key: a fixed entity_id like "argus-batch" used to dedupe EVERY later
    alert against the first delivered one, so the user only ever got one.
    Domain entities without a message keep entity-level dedupe (no repeat
    notification for the same listing).
    """
    import hashlib

    if isinstance(payload, dict) and str(payload.get("dedupe_key") or "").strip():
        return str(payload["dedupe_key"]).strip()
    if question_id or brief_id:
        return str(question_id or brief_id)
    base = f"{event_type}:{domain}:{entity_id}"
    message = payload.get("_message") if isinstance(payload, dict) else None
    if message:
        return f"{base}:{hashlib.sha1(str(message).encode()).hexdigest()[:12]}"
    return base


def _price(payload: Any) -> float | None:
    """Positive numeric price of an entity payload, else None."""
    try:
        value = float((payload or {}).get("price"))
    except (TypeError, ValueError, AttributeError):
        return None
    return value if value > 0 else None


def subscription_audience(channels: list[dict[str, Any]]) -> tuple[str, dict | None]:
    """Subscription channels → audience (SPEC §5.2/§5.6).

    ``{"type": "all"}`` (and legacy ``{"type": "telegram"}``, which only meant
    "the one channel that existed") → global. ``{"type": "client", "client": X,
    "target": session}`` → only that client (the others keep it in the inbox).
    """
    origin = None
    for ch in channels or [{"type": "all"}]:
        if not isinstance(ch, dict):
            continue
        if str(ch.get("type") or "all").lower() == "client" and ch.get("client"):
            origin = origin or {"client": str(ch["client"]), "session_id": str(ch.get("target") or "owner")}
        else:
            return "global", None
    return ("origin", origin) if origin else ("global", None)


def payload_origin(payload: dict[str, Any]) -> dict | None:
    """``_origin: {client, session_id}`` set by a module answering a session request."""
    raw = payload.get("_origin") if isinstance(payload, dict) else None
    if isinstance(raw, dict) and raw.get("client"):
        return {"client": str(raw["client"]), "session_id": str(raw.get("session_id") or "owner")}
    return None


def _entity_message(payload: dict[str, Any], domain: str) -> str:
    """One narration for every client (SPEC §5.5): Oracle, else a plain fallback."""
    from html import escape

    title = str(payload.get("title") or payload.get("summary") or "").strip()
    facts = "\n".join(f"{k}: {v}" for k, v in payload.items()
                      if not str(k).startswith("_") and isinstance(v, (str, int, float)) and str(v).strip())[:1500]
    text = narrate(
        f"Write a short notification about this item ({domain}). Start from the information. "
        f"Format: simple HTML only (<b>, <a href>).\n\n{facts}")
    if text:
        return text
    url = str(payload.get("url") or "").strip()
    label = escape(title or domain or "Update")
    if url:
        return f'🔔 <a href="{escape(url, quote=True)}"><b>{label}</b></a>'
    return f"🔔 <b>{label}</b>"


_ALERT_TYPES = {"service.action_required", "service.health"}


def conversational_message(message: str, title: str, *, level: str, event_type: str, payload: dict[str, Any],
                           style: str) -> str:
    """Style «Her sentence» (docs/work/2026-11-06-living-hestia F5): an informative notification is said as one
    short sentence of hers, like in chat. Warnings, errors and notifications with buttons, questions or secrets
    stay cards; Oracle down → the card text, unchanged."""
    if style != "sentence" or not str(message or "").strip():
        return message
    if str(level or "").lower() in ("warning", "error") or event_type in _ALERT_TYPES:
        return message
    if any(payload.get(k) for k in ("_actions", "_question", "_secret")):
        return message
    said = narrate(
        "Say this notification in ONE short natural sentence, like in chat, in the language of its text. No "
        "emoji. Keep numbers, times and links (HTML <a href> only if there is a link).\n\n"
        f"Title: {str(title or '').strip()[:120]}\nText: {str(message)[:1200]}")
    return said.strip() if said and said.strip() else message


class StorageUnavailable(RuntimeError):
    """The subscriptions could not be read: the event is not processed and its sender must know (503)."""


class HermesService:
    def __init__(self):
        self.archive = ArchiveClient()
        self.notifications = NotificationCenter(self.archive)
        set_batch_publisher(self._publish_batch, self._close_batch_row)

    def _close_batch_row(self, row_id: str, state: str, detail: str) -> None:
        self.archive.update_outbound_event_state(outbound_event_id=row_id, lifecycle_state=state, detail=detail)

    def restore_batches(self) -> int:
        """Startup: entities queued before a restart are batched again (nothing waits forever as «queued»)."""
        rows = self.archive._route_archive("GET", "api/outbound-events",
                                           query={"channel": "batch", "lifecycle_state": "queued", "limit": 500})
        if not isinstance(rows, list):
            raise RuntimeError("archive not reachable")
        return restore_queued(rows)

    def _publish_batch(self, subscription_id, audience_key: str, domain: str, text: str,
                       link: dict | None = None, voice: bool = False) -> bool:
        audience, origin = ("global", None)
        if audience_key.startswith("client:"):
            _, client, session = (audience_key.split(":", 2) + ["owner"])[:3]
            audience, origin = "origin", {"client": client, "session_id": session}
        result = self.notifications.publish(
            message=text, event_type="entity.upserted", domain=domain, source=domain,
            audience=audience, origin=origin, subscription_id=subscription_id, link=link,
            voice=voice)
        return bool(result.get("deliveries"))

    def _last_notified_price(self, dedupe_key: str) -> float | None:
        """Lowest price among the live rows of an entity for one subscription = the last price told to the owner
        (a new row is written only when the price falls). None while one is still queued in a batch: that batch
        has not been told yet, so there is nothing to compare with."""
        prices: list[float] = []
        for row in self.archive.get_outbound_events({"dedupe_key": dedupe_key, "limit": 50}):
            state = str(row.get("lifecycle_state") or "").lower()
            if state == "queued":
                return None
            if state not in {"created", "delivered", "seen", "answered"}:
                continue
            body = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            price = _price(body.get("event_payload") if isinstance(body.get("event_payload"), dict) else body)
            if price is not None:
                prices.append(price)
        return min(prices) if prices else None

    def _subscriptions(self, domain: str, event_type: str) -> list[dict]:
        rows = self.archive.get_active_subscriptions(domain=domain, event_type=event_type)
        if rows is None:
            raise StorageUnavailable(event_type)
        return rows

    def process_event(self, event_type: str, domain: str, entity_id: str, payload: dict):
        t0 = time.perf_counter()
        payload = payload if isinstance(payload, dict) else {}
        event_trace_id = str(payload.get("trace_id") or payload.get("x_trace_id") or "").strip()
        logger.info(
            "event=event_ingestion_start domain=%s event_type=%s entity_id=%s trace_id=%s",
            domain, event_type, entity_id, event_trace_id,
        )

        # A module closing its own notification (e.g. Themis proposal decided elsewhere).
        closes = str(payload.get("closes") or "").strip()
        if closes:
            closed = self.notifications.close(
                closes, str(payload.get("decision") or "closed"),
                str(payload.get("outcome_text") or ""), by=str(payload.get("_source") or domain))
            if not payload.get("_message"):
                return {"subscriptions_checked": 0, "subscriptions_matched": 0, "deliveries": 0,
                        "closed": closed}

        subscriptions = self._subscriptions(domain, event_type)
        if event_type == "service.action_required" and domain != "system" and not subscriptions:
            # «Something of mine needs you» is one permanent subscription (domain system): it holds whatever module asks.
            subscriptions = self._subscriptions("system", event_type)
        matched_subs = [s for s in subscriptions if subscription_matches(s, payload)]
        if not matched_subs:
            logger.info(
                "event=event_processed ms=%d domain=%s event_type=%s entity_id=%s subscriptions=%d matched=0 deliveries=0",
                int((time.perf_counter() - t0) * 1000), domain, event_type, entity_id, len(subscriptions))
            return {"subscriptions_checked": len(subscriptions), "subscriptions_matched": 0, "deliveries": 0}

        question_id = str(payload.get("question_id", "")).strip() or None
        brief_id = str(payload.get("brief_id", "")).strip() or None
        anchor = _dedupe_anchor(payload, question_id, brief_id, event_type, domain, entity_id)
        max_age = float(settings.get(DEDUPE_RECURRING_MAX_AGE)) if event_type in recurring_event_types() else None
        # Repeat chain (same reminder again): one live notification + counter, never deduped.
        replaces = str(payload.get("replaces") or payload.get("_replaces") or "").strip() or None

        # Batched domains: one narrated message per subscription after a settling window.
        if domain in BATCHED_DOMAINS and event_type in BATCHED_EVENT_TYPES and not replaces:
            queued = 0
            told: set[str] = set()              # audiences already served: two alerts that match say it once
            for subscription in matched_subs:
                sub_id = subscription.get("id")
                dedupe_key = f"{anchor}:{sub_id}"
                entity_payload = payload
                audience, origin = subscription_audience(subscription.get("channels") or [])
                audience_key = (f"client:{origin['client']}:{origin['session_id']}"
                                if audience == "origin" and origin else "all")
                if audience_key in told:
                    continue
                told.add(audience_key)
                if self.archive.find_active_outbound_event(dedupe_key, max_age_seconds=max_age):
                    # Already notified: again only when the price falls below the last one told (core review §4.5).
                    previous = self._last_notified_price(dedupe_key)
                    current = _price(payload)
                    if previous is None or current is None or current >= previous:
                        continue
                    entity_payload = {**payload, "previous_price": previous}
                    logger.info("event=entity_price_drop_renotify entity_id=%s subscription=%s previous=%s price=%s",
                                entity_id, sub_id, previous, current)
                row_id = str(uuid4())
                self.archive.upsert_outbound_event({
                    "outbound_event_id": row_id, "dedupe_key": dedupe_key,
                    "lifecycle_state": "queued", "event_type": event_type, "domain": domain,
                    "entity_id": entity_id, "subscription_id": str(sub_id), "channel": "batch",
                    "target": "*", "source_service": "hermes", "detail": "queued in entity batch",
                    "payload": {"event_payload": entity_payload, "audience_key": audience_key,
                                "filters": subscription.get("filters") or {}},
                })
                enqueue_entity(subscription_id=sub_id, channel_type=audience_key, channel_target="",
                               domain=domain, entity_id=entity_id, payload=entity_payload,
                               filters=subscription.get("filters") or {}, row_id=row_id)
                queued += 1
            return {"subscriptions_checked": len(subscriptions),
                    "subscriptions_matched": len(matched_subs), "deliveries": queued}

        # One notification per event, whatever the number of matching subscriptions.
        origin = payload_origin(payload)
        if origin:
            audience = "origin"
        else:
            audiences = [subscription_audience(s.get("channels") or []) for s in matched_subs]
            audience, origin = next((a for a in audiences if a[0] == "global"), audiences[0])

        message = payload.get("_message")
        if not message:
            message = _entity_message(payload, domain)
        message = conversational_message(
            str(message), str(payload.get("_title") or payload.get("title") or ""),
            level=str(payload.get("_level") or payload.get("level") or ""), event_type=event_type, payload=payload,
            style=notification_style())
        result = self.notifications.publish(
            message=str(message),
            title=str(payload.get("_title") or payload.get("title") or ""),
            level=str(payload.get("_level") or payload.get("level") or ""),
            source=str(payload.get("_source") or ""),
            event_type=event_type, domain=domain, entity_id=entity_id,
            actions=payload.get("_actions"), audience=audience, origin=origin,
            dedupe_key=anchor, dedupe_max_age=max_age, event_payload=payload,
            subscription_id=str(matched_subs[0].get("id")), replaces=replaces,
            link=payload.get("_link"), quiet=bool(payload.get("_quiet")), voice=bool(payload.get("_voice")),
            secret=payload.get("_secret"), question=payload.get("_question"),
        )
        logger.info(
            "event=event_processed ms=%d domain=%s event_type=%s entity_id=%s subscriptions=%d matched=%d deliveries=%d",
            int((time.perf_counter() - t0) * 1000), domain, event_type, entity_id,
            len(subscriptions), len(matched_subs), result.get("deliveries", 0))
        return {
            "subscriptions_checked": len(subscriptions),
            "subscriptions_matched": len(matched_subs),
            "deliveries": result.get("deliveries", 0),
            "notification_id": result.get("notification_id"),
            "deduped": result.get("deduped", False),
            **({"repeat": result["repeat"]} if replaces and result.get("repeat") else {}),
        }

    def send_direct(self, channel: str, target: str, message: str, metadata: dict | None = None,
                    actions: Any = None) -> tuple[bool, str]:
        """Legacy ``/api/dispatch/send``: ``target`` owner (or empty) → every client;
        a concrete target on a known client (e.g. Forge requester's chat) → that client only.
        ``metadata.quiet`` → stored in the inbox of every client without a push."""
        target = str(target or "").strip()
        channel = str(channel or "").strip().lower()
        origin = None
        if target and target != "owner" and channel and self.notifications.clients.get(channel):
            origin = {"client": channel, "session_id": target}
        meta = metadata if isinstance(metadata, dict) else {}
        result = self.notifications.publish(
            message=message, event_type=str(meta.get("type") or "direct.message"), domain="system",
            source=str(meta.get("source") or ""), actions=actions,
            audience="origin" if origin else "global", origin=origin,
            quiet=bool(meta.get("quiet")))   # inbox copy only, no push (e.g. an external AI's write)
        ok = bool(result.get("deliveries")) or bool(meta.get("quiet"))
        return ok, "sent" if ok else "no client reached"

    def retry_failed_deliveries(self, limit: int = 50) -> dict:
        """Resilience rule 7: failed client deliveries are retried per client."""
        return self.notifications.retry_failed()

    def update_outbound_event_state(
        self,
        outbound_event_id: str,
        lifecycle_state: str,
        detail: str | None = None,
        superseded_by: str | None = None,
    ) -> bool:
        """External state transition hook (seen/answered/dismissed/superseded)."""
        return self.archive.update_outbound_event_state(
            outbound_event_id=outbound_event_id,
            lifecycle_state=lifecycle_state,
            detail=detail,
            superseded_by=superseded_by,
        )
