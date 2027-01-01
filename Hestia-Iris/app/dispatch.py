"""Iris mail dispatch — modules subscribe, Iris pushes matching mail to them (SPEC 2026-10-19-email-push-expenses).

- Subscriptions live in Archive (``/api/iris-store``, kind ``subscription``, id ``<owner>:<key>``) so they survive
  restarts; a small in-memory copy serves matching and keeps working when Archive is briefly away.
- Hecate (the only mailbox watcher) posts new mail *headers* to ``incoming``. Matching is deterministic on headers
  (senders, subject words, labels); rules with Gmail ``queries`` are checked by asking Hecate.
- Delivery is durable: the full mail is shipped to Archive as a raw record under the subscriber's domain
  (``reference_id = mail:<domain>:<gmail id>``, deduplicated by Archive), then the subscriber is rung through Hub
  (``POST <path> {owner, key, domain, count, reference_ids}``). A module that is down finds its mails pending in
  Archive when it comes back.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from typing import Any, Callable

from hestia_common.i18n import t as tr

logger = logging.getLogger("hestia_iris.dispatch")

MATCH_FIELDS = ("senders", "subject_contains", "labels", "queries")
DEFAULT_BACKFILL_DAYS = 7
AT_ONCE = 50

HubCall = Callable[..., tuple[int, Any]]   # (service, method, path, *, body=None, query=None, timeout=...) → (status, payload)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip() for v in value if str(v).strip()]


def _queries(rule: dict) -> list[str]:
    """Gmail queries may contain commas: a list, or a string split on ``||``."""
    value = rule.get("queries") or []
    if isinstance(value, str):
        value = value.split("||")
    return [str(q).strip() for q in value if str(q).strip()]


def fingerprint(rule: dict) -> str:
    raw = json.dumps({f: sorted(_queries(rule) if f == "queries" else _list(rule.get(f))) for f in MATCH_FIELDS}
                     | {"domain": rule.get("domain")},
                     sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def split_sender(header_from: str) -> tuple[str, str]:
    """(name, address). «service@shop.it <service@shop.it>» without quotes is read too: the standard reader refuses it."""
    raw = (header_from or "").strip()                        # by hand, not with a pattern: a stranger wrote it, however long
    name, _, address = raw[:-1].rpartition("<") if raw.endswith(">") else ("", "", "")
    plain = "@" in name and "@" in address and ">" not in address and len(address.split()) == 1 and address == address.strip()
    return (name.strip().strip('"'), address) if plain else parseaddr(raw)


def sender_address(header_from: str) -> str:
    return (split_sender(header_from)[1] or header_from or "").strip().lower()


def sender_matches(address: str, senders: list[str]) -> bool:
    address = address.lower()
    domain = address.rsplit("@", 1)[-1] if "@" in address else ""
    for s in senders:
        s = s.lower().strip().strip('"')
        if "@" in s and not s.startswith("@"):
            if address == s:
                return True
        else:
            d = s.lstrip("@")
            if domain == d or domain.endswith("." + d):
                return True
    return False


def header_match(rule: dict, header: dict) -> bool | None:
    """True/False on the header groups the rule fills; None when the rule only has Gmail queries."""
    senders, words, labels = _list(rule.get("senders")), _list(rule.get("subject_contains")), _list(rule.get("labels"))
    if not (senders or words or labels):
        return None
    if senders and not sender_matches(sender_address(header.get("from", "")), senders):
        return False
    if words:
        subject = (header.get("subject") or "").lower()
        if not any(w.lower() in subject for w in words):
            return False
    if labels and not set(labels) & set(header.get("labels") or []):
        return False
    return True


def gmail_query(rule: dict) -> list[tuple[str, bool]]:
    """Gmail searches equivalent to the rule (for backfill): ``(query, check_headers)`` pairs. The header
    part is re-checked locally (Gmail's ``from:`` is fuzzier than the rule); the rule's own queries are not."""
    out = [(q, False) for q in _queries(rule)]
    parts = []
    senders = _list(rule.get("senders"))
    if senders:
        parts.append("from:(" + " OR ".join(s.lstrip("@") for s in senders) + ")")
    words = _list(rule.get("subject_contains"))
    if words:
        parts.append("subject:(" + " OR ".join(f'"{w}"' if " " in w else w for w in words) + ")")
    for label in _list(rule.get("labels")):
        parts.append(f"label:{label}")
    if parts:
        out.append((" ".join(parts), True))
    return out


class Dispatcher:
    def __init__(self, hub: HubCall):
        self.hub = hub
        self.subs: dict[str, dict] = {}
        self.loaded = False
        self.log: deque[dict] = deque(maxlen=200)
        self.stats: dict[str, Any] = {"incoming_batches": 0, "incoming_messages": 0, "unmatched": 0,
                                      "last_incoming_at": None, "last_source": None}
        self._lock = threading.RLock()
        self._filling: set[str] = set()

    # ── storage (Archive iris-store) ─────────────────────────────────────────
    def load(self, force: bool = False) -> bool:
        if self.loaded and not force:
            return True
        status, payload = self.hub("archive", "GET", "api/iris-store/records",
                                   query={"kind": "subscription", "limit": 5000}, timeout=10)
        if not status or status >= 400 or not isinstance(payload, dict):
            logger.warning("[🔄] event=iris_subscriptions_load_failed status=%s fallback=memory", status)
            return False
        with self._lock:
            self.subs = {r["id"]: {**(r.get("data") or {}), "id": r["id"]} for r in payload.get("rows") or []
                         if not r.get("deleted")}
            self.loaded = True
        logger.info("event=iris_subscriptions_loaded count=%d", len(self.subs))
        return True

    def _write(self, rows: list[dict]) -> bool:
        if not rows:
            return True
        now = _now().isoformat()
        body = {"rows": [{"kind": "subscription", "id": r["id"], "ref_id": r.get("owner"), "data": r.get("data", {}),
                          "updated_at": now, "deleted": bool(r.get("deleted"))} for r in rows]}
        status, _ = self.hub("archive", "PUT", "api/iris-store/records", body=body, timeout=10)
        if not status or status >= 400:
            logger.warning("[🔄] event=iris_subscriptions_write_failed status=%s rows=%d", status, len(rows))
            return False
        return True

    # ── subscriptions ────────────────────────────────────────────────────────
    def register(self, owner: str, rules: list[dict]) -> dict:
        """Full rule set of ``owner`` (idempotent). New or changed match rules → backfill."""
        self.load()
        owner = owner.strip()
        if not owner:
            raise ValueError("owner required")
        if any(not str(r.get("key") or "").strip() or not r.get("path") or not r.get("domain") for r in rules):
            raise ValueError("each rule needs key, path and domain")
        writes, backfill, keep = [], [], set()
        with self._lock:
            for rule in rules:
                key = str(rule.get("key") or "").strip()
                sid = f"{owner}:{key}"
                keep.add(sid)
                current = self.subs.get(sid)
                fp = fingerprint(rule)
                data = {k: rule.get(k) for k in ("key", "title", "path", "domain", "description", "group", "icon", "color", "done", "page")}
                data.update(html=bool(rule.get("html")), things=bool(rule.get("things")))
                data.update({f: _queries(rule) if f == "queries" else _list(rule.get(f)) for f in MATCH_FIELDS})
                data.update(owner=owner, fingerprint=fp,
                            backfill_days=int(rule.get("backfill_days", DEFAULT_BACKFILL_DAYS)),
                            delivered_total=(current or {}).get("delivered_total", 0),
                            last_delivery_at=(current or {}).get("last_delivery_at"),
                            last_ring=(current or {}).get("last_ring"),
                            created_at=(current or {}).get("created_at") or _now().isoformat())
                if current and all(current.get(k) == v for k, v in data.items()):
                    if int(current.get("owed") or 0) > 0:
                        backfill.append(sid)
                    continue
                # matched otherwise, or wanted from further back than what was given; ``owed`` stays until the mailbox was really read
                new = not current or current.get("fingerprint") != fp or data["backfill_days"] > int(current.get("backfill_days") or 0)
                data["owed"] = data["backfill_days"] if new else int(current.get("owed") or 0)
                if data["owed"] > 0:
                    backfill.append(sid)
                self.subs[sid] = {**data, "id": sid}
                writes.append({"id": sid, "owner": owner, "data": data})
            for sid, sub in list(self.subs.items()):
                if sub.get("owner") == owner and sid not in keep:
                    writes.append({"id": sid, "owner": owner, "data": sub, "deleted": True})
                    self.subs.pop(sid)
        self._write(writes)
        if writes:
            logger.info("event=iris_subscriptions_registered owner=%s rules=%d changed=%d backfill=%d",
                        owner, len(rules), len(writes), len(backfill))
        for sid in backfill:
            threading.Thread(target=self.backfill, args=(sid,), daemon=True, name=f"iris-backfill-{sid}").start()
        return {"status": "ok", "owner": owner, "rules": len(rules), "changed": len(writes),
                "backfill": [s.split(":", 1)[1] for s in backfill]}

    def remove(self, owner: str, key: str) -> bool:
        self.load()
        sid = f"{owner}:{key}"
        with self._lock:
            sub = self.subs.pop(sid, None)
        if sub:
            self._write([{"id": sid, "owner": owner, "data": sub, "deleted": True}])
        return bool(sub)

    def list(self, owner: str | None = None) -> list[dict]:
        self.load()
        return sorted((s for s in self.subs.values() if not owner or s.get("owner") == owner),
                      key=lambda s: s["id"])

    # ── matching & delivery ──────────────────────────────────────────────────
    def _hecate_search(self, q: str, since: datetime, limit: int = 200, light: bool = False) -> list[dict] | None:
        status, payload = self.hub("hecate", "GET", "api/gateway/email/messages",
                                   query={"q": q, "since": since.date().isoformat(), "limit": limit,
                                          **({"light": "true"} if light else {"html": "true"})}, timeout=90)
        if not status or status >= 400 or not isinstance(payload, dict) or payload.get("status") == "error":
            logger.warning("[🔄] event=iris_hecate_search_failed q=%s status=%s", q, status)
            return None
        return payload.get("messages") or []

    def _full(self, gmail_id: str) -> dict | None:
        status, payload = self.hub("hecate", "GET", f"api/gateway/email/messages/{gmail_id}", query={"html": "true"}, timeout=30)
        if status and status < 400 and isinstance(payload, dict):
            return payload.get("message")
        if status == 404:
            return {}                    # deleted meanwhile: nothing to deliver, and nothing to try again
        logger.warning("[🔄] event=iris_message_fetch_failed id=%s status=%s", gmail_id, status)
        return None

    def incoming(self, messages: list[dict], source: str = "watch") -> dict:
        """New mail headers from Hecate → deliver to every matching subscription.
        Returns ``ok=False`` when a matched mail could not be stored (Hecate keeps its cursor and retries)."""
        if not self.load():
            # Who wants which mail is not known yet (just started, Archive away): taken now they would reach nobody.
            logger.warning("[🔄] event=mail_incoming_postponed count=%d reason=subscriptions_unknown", len(messages))
            return {"status": "partial", "ok": False, "received": len(messages), "delivered": [], "unmatched": 0, "matched": {}}
        headers = {m["id"]: m for m in messages if m.get("id")}
        self.stats.update(incoming_batches=self.stats["incoming_batches"] + 1,
                          incoming_messages=self.stats["incoming_messages"] + len(headers),
                          last_incoming_at=_now().isoformat(), last_source=source)
        matched_any: set[str] = set()
        by_mail: dict[str, str] = {}
        ok, delivered = True, []
        for sub in self.list():
            ids = [mid for mid, h in headers.items() if header_match(sub, h)]
            queries = _queries(sub)
            if queries and headers:
                oldest = min((_parse(h.get("created_at")) for h in headers.values()), default=_now())
                for q in queries:
                    found = self._hecate_search(q, oldest - timedelta(days=1), light=True)
                    if found is None:
                        ok = False
                        continue
                    ids += [m["id"] for m in found if m.get("id") in headers and m["id"] not in ids]
            if not ids:
                continue
            matched_any.update(ids)
            for mid in ids:
                if sub.get("senders") or queries or mid not in by_mail:      # words in the subject are the weakest sign
                    by_mail[mid] = sub["id"]
            result = self.deliver(sub, ids, source=source)
            ok = ok and result["stored"] + result["dropped"] == len(ids)
            delivered.append({"owner": sub["owner"], "key": sub["key"], "count": result["stored"]})
        unmatched = len(set(headers) - matched_any)
        self.stats["unmatched"] = self.stats["unmatched"] + unmatched
        if headers:
            logger.info("event=mail_incoming count=%d delivered=%d unmatched=%d source=%s", len(headers),
                        sum(d["count"] for d in delivered), unmatched, source)
        return {"status": "ok" if ok else "partial", "ok": ok, "received": len(headers), "delivered": delivered,
                "unmatched": unmatched, "matched": by_mail}

    def deliver(self, sub: dict, gmail_ids: list[str], *, rows: dict[str, dict] | None = None,
                source: str = "watch") -> dict:
        """Store each mail under the subscriber's domain, then ring the subscriber once."""
        refs, subjects, dropped = [], [], 0
        for gid in gmail_ids:
            msg = (rows or {}).get(gid) or self._full(gid)
            if not msg:
                dropped += msg == {}
                continue
            ref = f"mail:{sub['domain']}:{gid}"
            record = {"reference_id": ref, "domain": sub["domain"], "source": "email",
                      "payload": {"reference_id": ref, "source": "email", "gmail_id": gid,
                                  "thread_id": msg.get("thread_id"), "message_id": msg.get("message_id"),
                                  "title": msg.get("subject") or "No Subject",
                                  "sender": msg.get("from") or "Unknown Sender",
                                  "to": msg.get("to"), "labels": msg.get("labels") or [],
                                  "body": msg.get("body") or msg.get("snippet") or "",
                                  # as it was made, for who reads links and photos in it (a rule saved before this existed: yes)
                                  **({"html": msg["html"]} if msg.get("html") and sub.get("html", True) else {}),
                                  "timestamp": msg.get("created_at"),
                                  "subscription": f"{sub['owner']}:{sub['key']}"}}
            status, _ = self.hub("archive", "POST", "api/archive", body=record, timeout=10)
            if status and status < 400:
                refs.append(ref)
                subjects.append((msg.get("subject") or "")[:80])
            else:
                dropped += status in (400, 413, 422)     # refused for what it is: offered again it would block the others for ever
                logger.warning("[🔄] event=mail_store_failed owner=%s id=%s status=%s", sub["owner"], gid, status)
        ring_ok = None
        if refs:
            status, _ = self.hub(sub["owner"], "POST", sub["path"].lstrip("/"),
                                 body={"owner": sub["owner"], "key": sub["key"], "domain": sub["domain"],
                                       "count": len(refs), "reference_ids": refs, "source": source}, timeout=20)
            ring_ok = bool(status and status < 400)
            if ring_ok:
                logger.info("event=mail_dispatched owner=%s key=%s count=%d source=%s", sub["owner"], sub["key"],
                            len(refs), source)
            else:
                logger.warning("[🔄] event=mail_ring_failed owner=%s key=%s count=%d status=%s (mails wait in "
                               "Archive)", sub["owner"], sub["key"], len(refs), status)
            now = _now().isoformat()
            with self._lock:
                live = self.subs.get(sub["id"])
                if live is not None:
                    live.update(delivered_total=int(live.get("delivered_total") or 0) + len(refs),
                                last_delivery_at=now, last_ring="ok" if ring_ok else "failed")
                    data = {k: v for k, v in live.items() if k != "id"}
                    self._write([{"id": sub["id"], "owner": sub["owner"], "data": data}])
            self.log.appendleft({"at": now, "owner": sub["owner"], "key": sub["key"], "title": sub.get("title"),
                                 "count": len(refs), "subjects": subjects[:3], "ring_ok": ring_ok,
                                 "source": source})
        return {"stored": len(refs), "ring_ok": ring_ok, "dropped": dropped}

    def ring_things(self, ids: list[str]) -> None:
        """More is known about these purchases: whoever asked to know is rung (no mails come with it)."""
        for sub in self.list():
            if sub.get("things"):
                status, _ = self.hub(sub["owner"], "POST", sub["path"].lstrip("/"), body={"owner": sub["owner"], "key": sub["key"], "domain": sub["domain"],
                                     "count": 0, "reference_ids": [], "things": ids, "source": "things"}, timeout=20)
                if not status or status >= 400:
                    logger.warning("[🔄] event=things_ring_failed owner=%s status=%s", sub["owner"], status)

    def backfill(self, sid: str, days: int | None = None) -> dict:
        """Deliver the matching mails of the last ``days`` (new subscription or "check now")."""
        self.load()
        sub = self.subs.get(sid)
        if not sub:
            return {"status": "error", "error": f"subscription '{sid}' not found"}
        days = int(days if days is not None else sub.get("backfill_days", DEFAULT_BACKFILL_DAYS))
        if days <= 0:
            return {"status": "ok", "found": 0, "stored": 0}
        with self._lock:
            if sid in self._filling:
                return {"status": "ok", "found": 0, "stored": 0, "days": days}
            self._filling.add(sid)
        try:
            since, ids, failed = _now() - timedelta(days=days), [], False
            for q, check_headers in gmail_query(sub):
                found = self._all(q, since, sub if check_headers else None)
                failed = failed or found is None
                ids += [i for i in found or [] if i not in ids]
            stored = 0
            for i in range(0, len(ids), AT_ONCE):           # oldest first: an order comes before its delivery
                got = self.deliver(sub, ids[i:i + AT_ONCE], source="backfill")
                stored += got["stored"]
                failed = failed or got["stored"] + got["dropped"] < len(ids[i:i + AT_ONCE])
            if not failed and days >= int(sub.get("owed") or 0) and sid in self.subs and sub.get("owed"):
                sub["owed"] = 0
                self._write([{"id": sid, "owner": sub["owner"], "data": {k: v for k, v in sub.items() if k != "id"}}])
        finally:
            with self._lock:
                self._filling.discard(sid)
        logger.info("event=mail_backfill owner=%s key=%s days=%d found=%d stored=%d complete=%s", sub["owner"], sub["key"],
                    days, len(ids), stored, str(not failed).lower())
        out = {"status": "error" if failed and not ids else "ok", "found": len(ids), "stored": stored, "days": days}
        if out["status"] == "error":
            out["error"] = tr("I can't read the mailbox: check in Connections that Google is linked")
        return out

    def _all(self, q: str, since: datetime, sub: dict | None) -> list[str] | None:
        """Ids of every mail the search finds, however many, oldest first; with ``sub`` only those whose headers match it."""
        status, payload = self.hub("hecate", "GET", "api/gateway/email/ids", query={"q": q, "since": since.date().isoformat()}, timeout=90)
        if not status or status >= 400 or not isinstance(payload, dict) or payload.get("status") == "error":
            logger.warning("[🔄] event=iris_backfill_search_failed q=%s status=%s fallback=next_look", q, status)
            return None
        ids = list(reversed(payload.get("ids") or []))
        if not sub:
            return ids
        good: set[str] = set()
        for i in range(0, len(ids), 100):
            status, payload = self.hub("hecate", "POST", "api/gateway/email/headers", body={"ids": ids[i:i + 100]}, timeout=90)
            if not status or status >= 400 or not isinstance(payload, dict):
                return None
            good |= {m["id"] for m in payload.get("messages") or [] if m.get("id") and header_match(sub, m)}
        return [i for i in ids if i in good]

    def catch_up(self) -> int:
        """Past mails still owed to somebody (the mailbox was not linked, or Google was away, when they were asked): now it can be read."""
        owed = [s["id"] for s in self.list() if int(s.get("owed") or 0) > 0]
        for sid in owed:
            self.backfill(sid, int(self.subs[sid]["owed"]))
        return len(owed)


def _parse(value: Any) -> datetime:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return _now()
