"""MemoryService — preference and subscription extraction orchestrator.

Single responsibility: coordinate intent detection, LLM-driven parsing, and
Archive persistence for user preferences and alert subscriptions.

All text-analysis helpers live in *memory_intent*; all LLM-output parsers
live in *memory_parsers*.  This class only owns I/O and orchestration.
"""
from __future__ import annotations

import json
import logging
import time

import requests
from typing import Iterable
from urllib.parse import urlparse, parse_qs

from core.services.memory_intent import (
    has_notification_intent,
    has_deprecate_intent,
    is_memory_worthy,
    same_fact,
    _fact_tokens,
    asks_to_remember,
)
from core.services.memory_parsers import (
    parse_preference_actions,
    parse_subscription_actions,
)
from core.services import memory_relevance, prompt_config
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger(f"hestia_oracle.{__name__}")

# ── Memory taxonomy classes (P1-8) ──────────────────────────────────────────
# Keep these classes distinct in storage and retrieval to avoid state mixing.
MEMORY_CLASS_CONVERSATION = "conversational_history"
MEMORY_CLASS_PREFERENCE = "durable_user_preference"
MEMORY_CLASS_TASK = "task_goal_state"
MEMORY_CLASS_DOMAIN_FACT = "domain_fact_entity"
MEMORY_CLASS_COMMITMENT = "assistant_commitment"

# ── Notes from external AIs (docs/work/2026-10-20-memory-note) ───────────────
NOTE_MAX_FACTS = 10
NOTE_MAX_CHARS = 300
RECALL_MAX = 20
SIMILAR_MAX = 5000


def fact_key(text: str) -> str:
    """Comparison key: lower case, letters and digits only."""
    return " ".join("".join(c if c.isalnum() else " " for c in str(text or "").lower()).split())


def by_importance(prefs: list[dict]) -> list[dict]:
    """The most important first (Athena raises what comes back often, lowers what is not confirmed for months), then the
    newest."""
    return sorted(prefs, key=lambda p: (float(p["weight"]) if p.get("weight") is not None else 1.0,
                                        int(p["id"]) if str(p.get("id") or "").isdigit() else 0), reverse=True)


class MemoryUnavailable(RuntimeError):
    """The store of the memories did not answer: nothing can be said about what is known."""


class MemoryService:
    """Coordinate user-preference and alert-subscription lifecycle.

    Parameters
    ----------
    archive_url:
        Direct URL to Hestia-Archive (unused for routing; kept for compatibility).
    hub_api_url:
        Hestia-Hub base URL. All Archive requests are routed via Hub.
    scribe_agent:
        LLM agent with an ``ask(prompt) -> str`` interface (a use case chain: fallback is in the chain).
    context_builder:
        Object exposing ``max_history_messages``, ``max_history_chars``, and
        ``truncate(text, max_chars) -> str``.
    pref_domain_classifier:
        Optional PreferenceDomainClassifier for embedding-based domain assignment.
        When provided, ``save_memory`` auto-assigns domains via cosine similarity
        instead of trusting the LLM-supplied domain.
    embed_fn / query_fn:
        Vector of a memory (with its ``model``) / of a question for Archive's search (``query_vectors``). Without them
        memories are found by words only.
    """

    _embed = _query = _scales = None
    keeper = None      # memory_vectors.VectorKeeper, set by the engine

    def __init__(
        self,
        archive_url: str,
        hub_api_url: str,
        scribe_agent,
        context_builder,
        pref_domain_classifier=None,
        embed_fn=None,
        query_fn=None,
        scales=None,
    ) -> None:
        self.archive_url = archive_url
        self.hub_api_url = hub_api_url.rstrip("/")
        self.scribe = scribe_agent
        self.context_builder = context_builder
        self.pref_domain_classifier = pref_domain_classifier
        self._embed = embed_fn
        self._query = query_fn
        self._scales = scales

    # ── Private HTTP helpers ──────────────────────────────────────────────────

    def _route_archive(self, method: str, endpoint: str, body=None, query: dict | None = None, timeout: int = 6):
        """Route an HTTP request to Archive via Hub's routing envelope."""
        normalized = f"api{endpoint if endpoint.startswith('/') else '/' + endpoint}"
        try:
            resp = requests.post(
                f"{self.hub_api_url}/route/archive/{normalized}",
                json={
                    "method": method.upper(),
                    "query": query or {},
                    "headers": {},
                    "body": body,
                    "timeout_seconds": timeout,
                },
                timeout=timeout + 2,
            )
            if resp.status_code != 200:
                logger.warning("[🔄] event=memoryservice_hub_non200 method=%s endpoint=%s status=%s",
                               method, endpoint, resp.status_code)
                return None
            payload = resp.json() or {}
            if int(payload.get("status_code", 500)) < 400:
                return payload.get("payload")
            # Silent failure is forbidden (rule 7): memory writes were dropped unseen.
            logger.warning("[🔄] event=memoryservice_archive_rejected method=%s endpoint=%s status=%s detail=%s",
                           method, endpoint, payload.get("status_code"), str(payload.get("payload"))[:200])
            return None
        except Exception as exc:
            logger.warning(
                "[🔄] event=memoryservice_failed method=%s endpoint=%s error=%s", method, endpoint, exc)
            return None

    def _api_get(self, endpoint: str, default_val=None):
        """GET an Archive endpoint and return its payload or *default_val*."""
        parsed = urlparse(endpoint)
        path = parsed.path if parsed.path.startswith(
            "/") else f"/{parsed.path}"
        query = {
            k: v[0] if len(v) == 1 else v
            for k, v in parse_qs(parsed.query).items()
        }
        result = self._route_archive("GET", path, query=query)
        if result is None:
            return default_val if default_val is not None else []
        return result

    def _get_active_memory(self, domain: str | None = None, memory_class: str | None = None) -> list[dict]:
        """Active memory rows with optional class/domain filters. ``MemoryUnavailable`` when Archive does not answer:
        an empty list means «nothing known»."""
        query_parts = []
        if domain:
            query_parts.append(f"domain={domain}")
        if memory_class:
            query_parts.append(f"memory_class={memory_class}")
        query = "&".join(query_parts)
        endpoint = "/memory/active" + (f"?{query}" if query else "")
        parsed = urlparse(endpoint)
        rows = self._route_archive("GET", parsed.path, query={k: v[0] for k, v in parse_qs(parsed.query).items()})
        if not isinstance(rows, list):
            raise MemoryUnavailable("Archive did not answer")
        # The assistant's own settings («[CONTROL] {…}») live in the same table: they are not a memory of the owner.
        return [r for r in rows if not str(r.get("fact") or "").startswith("[CONTROL]")
                and (not memory_class or str(r.get("memory_class") or "").strip() == memory_class)]

    def _save_memory_fact(self, fact: str, domain: str, memory_class: str, extra_fields: dict | None = None) -> bool:
        """Persist a typed memory fact row."""
        payload = {
            "fact": fact,
            "domain": domain,
            "weight": 1.0,
            "memory_class": memory_class,
        }
        if extra_fields:
            payload.update(extra_fields)
        if memory_class == MEMORY_CLASS_PREFERENCE:
            self._add_meaning(payload)
        created = self._route_archive("POST", "/memory", body=payload)
        return created is not None

    def _add_meaning(self, payload: dict) -> None:
        """Vector and areas of a memory about to be saved. Without a model it is saved all the same: the keeper adds
        them later."""
        vector = self._embed(payload["fact"]) if self._embed else []
        if not vector:
            return
        payload["embedding"] = list(vector)
        payload["embedding_model"] = getattr(vector, "model", "") or None
        if not payload.get("domains") and self.pref_domain_classifier is not None:
            payload["domains"] = self._classify(payload["fact"], vector)
            payload["domain"] = payload["domains"][0]

    def _append_interaction_ledger(
        self,
        *,
        event_type: str,
        session_id: str,
        actor: str,
        domain: str,
        reference_id: str | None = None,
        payload: dict | None = None,
    ) -> None:
        """Best-effort write of a compact typed interaction record."""
        body = {
            "session_id": session_id,
            "actor": actor,
            "event_type": event_type,
            "domain": domain,
            "source_service": "oracle",
            "reference_id": reference_id,
            "payload": payload or {},
        }
        self._route_archive("POST", "/interaction-ledger", body=body)

    # ── LLM interaction helpers ───────────────────────────────────────────────

    def ask_scribe(self, prompt: str) -> str:
        """Query the scribe (its chain already falls back); raises when every step failed."""
        from core.services import background_jobs
        with background_jobs.about("memory"):
            return self.scribe.ask(prompt).strip()

    def _ask(self, prompt: str) -> str:
        """``ask_scribe``, "NONE" when every step failed."""
        try:
            return self.ask_scribe(prompt)
        except Exception:
            return "NONE"

    # ── Preference extraction ─────────────────────────────────────────────────

    def _build_conversation_context(self, session_id: str) -> tuple[list[dict], list[str], str]:
        """Fetch and return (active_prefs, domains, history_text) from Archive."""
        prefs: list[dict] = self._get_active_memory(
            memory_class=MEMORY_CLASS_PREFERENCE) or []
        domains: list[str] = self._api_get(
            "/domains", ["general"]) or ["general"]
        if "general" not in domains:
            domains.append("general")

        history_data = self._api_get(
            f"/chat/history/{session_id}?limit={self.context_builder.max_history_messages}"
        )
        history_text = ""
        if history_data:
            her = prompt_config.assistant_label()
            history_text = "\n".join(
                f"{'User' if m['role'] == 'user' else her}: "
                f"{self.context_builder.truncate(m['content'], self.context_builder.max_history_chars)}"
                for m in history_data       # Archive already gives them oldest first
            )
        return prefs, domains, history_text

    def _save_preferences(self, actions: list[dict], prefs_by_id: dict[int, dict]) -> list[dict]:
        """Persist validated preference actions; return emitted signals."""
        signals: list[dict] = []
        # «4 times a week» replaces «3 times a week»: the memory on its way out does not count as already known
        leaving = {str(a.get("id")) for a in actions if a.get("action") == "DEPRECATE"}
        for action in actions:
            if action.get("action") == "ADD" and action.get("fact"):
                if self.find_same(action["fact"], skip=leaving):
                    continue
                saved = self._save_memory_fact(
                    fact=action["fact"],
                    domain=action.get("domain", "general"),
                    memory_class=MEMORY_CLASS_PREFERENCE,
                )
                if saved:
                    signals.append({
                        "event": "memory.preference.added",
                        "message": tr("Preference saved: {0}", action['fact']),
                        "data": {"domain": action.get("domain", "general"), "fact": action["fact"]},
                    })

            elif action.get("action") == "DEPRECATE" and action.get("id") is not None:
                pref_id = action["id"]
                removed_pref = prefs_by_id.get(int(pref_id)) or {}
                removed_fact = str(removed_pref.get("fact", "")).strip()
                removed_domain = str(removed_pref.get(
                    "domain", "general")).strip() or "general"
                updated = self._route_archive(
                    "PATCH", f"/memory/{pref_id}", body={"is_active": False})
                if updated is not None:
                    message_text = tr("Preference removed: {0}", removed_fact) if removed_fact else tr("Preference removed.")
                    signals.append({
                        "event": "memory.preference.removed",
                        "message": message_text,
                        "data": {"id": pref_id, "domain": removed_domain, "fact": removed_fact},
                    })
        return signals

    def _save_subscriptions(
        self,
        subscriptions: list[dict],
        existing_map: dict[str, dict],
        session_id: str,
    ) -> list[dict]:
        """Persist validated subscription actions; return emitted signals."""
        signals: list[dict] = []

        def _normalize_signature(payload: dict) -> str:
            sig = {
                "domain": payload.get("domain"),
                "event_type": payload.get("event_type"),
                "filters": payload.get("filters") or {},
                "channels": payload.get("channels") or [],
                "is_active": bool(payload.get("is_active", True)),
            }
            return json.dumps(sig, sort_keys=True, ensure_ascii=False)

        for sub in subscriptions:
            action = str(sub.get("action", "UPSERT")).strip().upper()

            if action == "DEPRECATE":
                sub_id = str(sub.get("subscription_id", "")).strip()
                existing = existing_map.get(sub_id)
                if not sub_id or not existing:
                    continue
                disabled_payload = {
                    **existing,
                    "subscription_id": sub_id,
                    "owner": existing.get("owner", session_id),
                    "is_active": False,
                }
                updated = self._route_archive(
                    "POST", "/subscriptions", body=disabled_payload)
                if updated is not None:
                    signals.append({
                        "event": "subscription.removed",
                        "message": tr("Automatic notifications turned off."),
                        "data": {
                            "subscription_id": sub_id,
                            "domain": disabled_payload.get("domain"),
                            "filters": disabled_payload.get("filters") or {},
                            "channels": disabled_payload.get("channels") or [],
                        },
                    })
                    self._append_interaction_ledger(
                        event_type="assistant_commitment_completed",
                        session_id=session_id,
                        actor="assistant",
                        domain=str(disabled_payload.get(
                            "domain", "general")) or "general",
                        reference_id=sub_id,
                        payload={
                            "subscription_id": sub_id,
                            "event_type": disabled_payload.get("event_type"),
                            "filters": disabled_payload.get("filters") or {},
                            "reason": "subscription_deactivated",
                        },
                    )
                    # Track assistant-side commitment lifecycle in a dedicated class.
                    self._save_memory_fact(
                        fact=f"[COMMITMENT] subscription removed: {sub_id}",
                        domain=str(disabled_payload.get(
                            "domain", "general")) or "general",
                        memory_class=MEMORY_CLASS_COMMITMENT,
                    )
                continue

            sub_payload = {
                "subscription_id": sub.get("subscription_id"),
                "owner": sub.get("owner", session_id),
                "domain": sub.get("domain", "general"),
                "event_type": sub.get("event_type", "entity.upserted"),
                "filters": sub.get("filters") or {},
                "channels": sub.get("channels") or [],
                "is_active": bool(sub.get("is_active", True)),
            }
            sub_id = str(sub_payload.get("subscription_id", "")).strip()
            if not sub_id:
                continue

            previous = existing_map.get(sub_id)
            result = self._route_archive(
                "POST", "/subscriptions", body=sub_payload)
            if result is None:
                continue

            if not previous:
                signals.append({
                    "event": "subscription.added",
                    "message": tr("Automatic notification turned on."),
                    "data": {
                        "subscription_id": sub_id,
                        "domain": sub_payload.get("domain"),
                        "event_type": sub_payload.get("event_type"),
                        "filters": sub_payload.get("filters") or {},
                        "channels": sub_payload.get("channels") or [],
                    },
                })
                existing_map[sub_id] = sub_payload
                self._append_interaction_ledger(
                    event_type="assistant_commitment_created",
                    session_id=session_id,
                    actor="assistant",
                    domain=str(sub_payload.get(
                        "domain", "general")) or "general",
                    reference_id=sub_id,
                    payload={
                        "subscription_id": sub_id,
                        "event_type": sub_payload.get("event_type"),
                        "filters": sub_payload.get("filters") or {},
                        "channels": sub_payload.get("channels") or [],
                    },
                )
                self._save_memory_fact(
                    fact=f"[COMMITMENT] active subscription {sub_id} ({sub_payload.get('event_type')})",
                    domain=str(sub_payload.get(
                        "domain", "general")) or "general",
                    memory_class=MEMORY_CLASS_COMMITMENT,
                )
            elif _normalize_signature(previous) != _normalize_signature(sub_payload):
                signals.append({
                    "event": "subscription.changed",
                    "message": tr("Notification rules updated."),
                    "data": {
                        "subscription_id": sub_id,
                        "domain": sub_payload.get("domain"),
                        "event_type": sub_payload.get("event_type"),
                        "filters": sub_payload.get("filters") or {},
                        "channels": sub_payload.get("channels") or [],
                    },
                })
                existing_map[sub_id] = sub_payload
                self._append_interaction_ledger(
                    event_type="assistant_commitment_created",
                    session_id=session_id,
                    actor="assistant",
                    domain=str(sub_payload.get(
                        "domain", "general")) or "general",
                    reference_id=sub_id,
                    payload={
                        "subscription_id": sub_id,
                        "event_type": sub_payload.get("event_type"),
                        "filters": sub_payload.get("filters") or {},
                        "channels": sub_payload.get("channels") or [],
                        "reason": "subscription_updated",
                    },
                )
                self._save_memory_fact(
                    fact=f"[COMMITMENT] subscription updated: {sub_id}",
                    domain=str(sub_payload.get(
                        "domain", "general")) or "general",
                    memory_class=MEMORY_CLASS_COMMITMENT,
                )

        return signals

    # ── Agent-loop tool handlers (public, callable from ToolDefinition) ───────

    def find_same(self, fact: str, skip: set[str] | frozenset = frozenset()) -> dict | None:
        """The active memory that already says *fact* (other words count), or None. *skip*: ids left out."""
        for row in self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE) or []:
            if isinstance(row, dict) and str(row.get("id")) not in skip and same_fact(fact, str(row.get("fact") or "")):
                return row
        return None

    def save_memory(self, fact: str, domain: str = "general") -> tuple[bool, str]:
        """Save a durable memory fact. Usable as an agent loop tool handler.

        When *pref_domain_classifier* is configured, the LLM-supplied *domain*
        is ignored — domains are assigned via embedding cosine similarity
        against fixed domain descriptions (multi-domain, 0→N matches).

        Returns (ok, message).
        """
        clean_fact = str(fact or "").strip()
        if not clean_fact:
            return (False, "Cannot save empty memory fact.")
        try:
            known = self.find_same(clean_fact)
        except MemoryUnavailable as exc:     # not known whether it is there already: a second copy is worse
            return (False, f"Memory not saved: {exc}")
        if known:
            logger.info("event=memory_tool_already_known id=%s fact_preview=%s", known.get("id"), clean_fact[:120])
            return (True, {"already_known": True, "id": known.get("id"), "fact": known.get("fact"),
                           "note": "Already in memory: nothing saved, don't present it as new."})

        # ── Auto-classify domains via embedding (bypass LLM) ──────────────
        if self.pref_domain_classifier is not None:
            try:
                assigned_domains = self.pref_domain_classifier.classify(
                    clean_fact)
            except Exception as exc:
                logger.warning(
                    "event=pref_domain_classify_failed fact_preview=%s error=%s",
                    clean_fact[:100], exc,
                )
                assigned_domains = ["general"]
            primary_domain = assigned_domains[0] if assigned_domains else "general"
        else:
            clean_domain = str(domain or "general").strip() or "general"
            assigned_domains = [clean_domain]
            primary_domain = clean_domain

        try:
            saved = self._save_memory_fact(
                fact=clean_fact,
                domain=primary_domain,
                memory_class=MEMORY_CLASS_PREFERENCE,
                extra_fields={"domains": assigned_domains, "extra_data": {"source": "chat"}},
            )
            if saved:
                logger.info(
                    "event=memory_tool_saved primary_domain=%s domains=%s fact_preview=%s",
                    primary_domain, assigned_domains, clean_fact[:120],
                )
                return (True, f"Memory saved [{', '.join(assigned_domains)}]: {clean_fact}")
            return (False, "Failed to persist memory fact.")
        except Exception as exc:
            logger.warning(
                "event=memory_tool_save_failed error=%s", exc)
            return (False, f"Memory save error: {exc}")

    # ── Which memories count now (memory_relevance) ───────────────────────

    def _similar(self, question: str) -> tuple[list[dict], str]:
        """Every memory with how alike it is to *question*, and the model that read it. ([], "") = no model answers."""
        query = self._query(question) if self._query and question else {}
        vectors = query.get("query_vectors") or []
        if not vectors:
            return [], ""
        rows = self._route_archive("POST", "/memory/search/similar", body={
            **query, "memory_class": MEMORY_CLASS_PREFERENCE, "limit": SIMILAR_MAX})
        return (rows, str(vectors[0].get("model") or "")) if isinstance(rows, list) else ([], "")

    def choose(self, message: str, previous: str = "", areas: Iterable[str] = ()) -> memory_relevance.Chosen:
        """The memories for an answer to *message* (*previous*: the owner's message before it, *areas*: what Oracle
        saw it is about)."""
        try:
            rows = by_importance(self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE))
        except MemoryUnavailable as exc:
            logger.warning("[🔄] event=memories_unavailable error=%s fallback=none", exc)
            return memory_relevance.Chosen()
        if not rows:
            return memory_relevance.Chosen()
        question = memory_relevance.question_of(message, previous, areas)
        similar, tag = self._similar(question)
        if not similar:
            logger.warning("[🔄] event=memories_by_words memories=%d reason=%s", len(rows),
                           "no_vectors" if tag else "model_away")
        from core.services import oracle_settings  # lazy: settings import the provider registry
        chosen = memory_relevance.choose(
            rows, question, similar=similar, tag=tag, scale=self._scales.known(tag) if self._scales else None,
            limit=oracle_settings.get_int(oracle_settings.MEMORIES_PER_ANSWER, 1))
        if self.keeper is not None:
            self.keeper.look(rows)
        logger.info("event=memories_chosen general=%d fitting=%d others=%d model=%s", len(chosen.general),
                    len(chosen.fitting), chosen.others, tag)
        return chosen

    def general_facts(self) -> list[str]:
        """The memories that count in every answer."""
        try:
            rows = by_importance(self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE))
        except MemoryUnavailable:
            return []
        return [str(r.get("fact") or "") for r in rows if memory_relevance.is_general(r)][:memory_relevance.GENERAL_MAX]

    def search_memories(self, query: str) -> tuple[bool, list[dict]]:
        """Active memories that match *query*, the best first: by words and by meaning. Usable as an agent loop tool
        handler. Returns (ok, list_of_memory_dicts)."""
        clean_query = " ".join(str(query or "").split())
        try:
            rows = self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE) or []
            if not clean_query:
                return (True, rows[:20])
            similar, tag = self._similar(clean_query)
            by_id = {str(r.get("id")): r for r in rows}
            alike = {str(r.get("id")): float(r.get("_similarity") or 0) for r in similar
                     if r.get("embedding_model") == tag}
            wanted = memory_relevance.fitting_ids(alike, self._scales.known(tag) if self._scales else None, 10)
            wanted += [str(r.get("id")) for r in memory_relevance.by_words(clean_query, rows)]
            results = [by_id[i] for i in dict.fromkeys(wanted) if i in by_id][:15]
            logger.info("event=memory_tool_search query_len=%d results=%d by_meaning=%s", len(clean_query), len(results),
                        bool(alike))
            return (True, results)
        except Exception as exc:
            logger.warning(
                "event=memory_tool_search_failed error=%s", exc)
            return (False, f"Memory search error: {exc}")

    # ── Notes from external AIs (memory_note / memory_recall) ───────────────

    def _classify(self, fact: str, vector: list[float] | None = None) -> list[str]:
        if self.pref_domain_classifier is None:
            return ["general"]
        try:
            return self.pref_domain_classifier.classify(fact, vector) or ["general"]
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=memory_note_classify_failed error=%s", exc)
            return ["general"]

    def save_note(self, facts, topic: str = "", access: str = "") -> tuple[bool, dict | str]:
        """Save the durable facts an external AI distilled from a conversation (no LLM call).

        *facts*: list of sentences or one string with a fact per line. Duplicates of an active memory
        (same words, case/punctuation ignored) are skipped. Returns (ok, {saved, skipped}) or (False, reason)."""
        items = facts if isinstance(facts, list) else str(facts or "").splitlines()
        clean: list[str] = []
        for item in items:
            text = " ".join(str(item or "").split()).lstrip("-•* ").strip()
            if text and text not in clean:
                clean.append(text)
        if not clean:
            return (False, "No facts to save.")
        if len(clean) > NOTE_MAX_FACTS:
            return (False, f"Too many facts: max {NOTE_MAX_FACTS} per note.")
        too_long = [f for f in clean if len(f) > NOTE_MAX_CHARS]
        if too_long:
            return (False, f"Each fact must be at most {NOTE_MAX_CHARS} characters.")

        try:
            existing = {fact_key(str(m.get("fact") or "")): m for m in
                        self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE) or [] if isinstance(m, dict)}
        except MemoryUnavailable as exc:
            return (False, f"Note not saved: {exc}.")
        access = str(access or "").strip()
        origin = {"source": "external" if access else "chat", "access": access,
                  "topic": str(topic or "").strip()[:120],
                  "noted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        saved, skipped = [], []
        for fact in clean:
            same = existing.get(fact_key(fact))
            if same is not None:
                skipped.append({"fact": fact, "existing_id": same.get("id")})
                continue
            domains = self._classify(fact)
            ok = self._save_memory_fact(fact=fact, domain=domains[0], memory_class=MEMORY_CLASS_PREFERENCE,
                                        extra_fields={"domains": domains, "extra_data": origin})
            if not ok:
                return (False, f"Archive did not save the note (saved so far: {len(saved)}).")
            saved.append({"fact": fact, "domains": domains})
            existing[fact_key(fact)] = {"id": None, "fact": fact}
        logger.info("event=memory_note_saved access=%s saved=%d skipped=%d",
                    origin["access"], len(saved), len(skipped))
        return (True, {"saved": saved, "skipped": skipped})

    def recall(self, query: str = "") -> tuple[bool, list[dict] | str]:
        """What Hestia knows about the user on a topic, compact rows for an external AI."""
        ok, rows = self.search_memories(query)
        if not ok:
            return (False, rows)
        return (True, [{"fact": r.get("fact"), "domains": r.get("domains") or [r.get("domain")],
                        "since": str(r.get("created_at") or "")[:10]} for r in rows[:RECALL_MAX]])

    def list_memories(self) -> list[dict]:
        """Active user memories with their origin, newest first (Memory page)."""
        rows = self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE) or []
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            extra = r.get("extra_data") if isinstance(r.get("extra_data"), dict) else {}
            out.append({"id": r.get("id"), "fact": r.get("fact"), "domains": r.get("domains") or [r.get("domain")],
                        "source": extra.get("source") or "chat", "access": extra.get("access") or "",
                        "topic": extra.get("topic") or "", "created_at": r.get("created_at")})
        return out

    def correct(self, memory_id: int, fact: str) -> bool:
        """The owner's own words replace a memory: a new row (its embedding follows the words), the old one retired.
        ``LookupError`` = that memory is no longer there; False = not saved."""
        fact = " ".join(str(fact or "").split())[:NOTE_MAX_CHARS]
        old = next((r for r in self._get_active_memory(memory_class=MEMORY_CLASS_PREFERENCE) or []
                    if isinstance(r, dict) and r.get("id") == int(memory_id)), None)
        if old is None:
            raise LookupError(f"memory {memory_id}")
        if not fact:
            return False
        if fact == old.get("fact"):
            return True
        extra = old.get("extra_data") if isinstance(old.get("extra_data"), dict) else {}
        domains = self._classify(fact)
        if not self._save_memory_fact(fact=fact, domain=domains[0], memory_class=MEMORY_CLASS_PREFERENCE,
                                      extra_fields={"domains": domains, "extra_data": {**extra, "corrected": True}}):
            return False
        logger.info("event=memory_corrected id=%s", memory_id)
        if not self.forget(memory_id):
            logger.warning("[🔄] event=memory_corrected_old_kept id=%s fallback=both_active", memory_id)
        return True

    def forget(self, memory_id: int) -> bool:
        """Deactivate one memory (Archive keeps the row, Oracle stops using it)."""
        done = self._route_archive("PATCH", f"/memory/{int(memory_id)}", body={"is_active": False})
        if done is not None:
            logger.info("event=memory_forgotten id=%s", memory_id)
        return done is not None

    # ── Public API ────────────────────────────────────────────────────────────

    def extract_and_save_preferences(
        self,
        user_message: str,
        session_id: str,
        notify_target: str | None = None,
        force_notification_compiler: bool = False,
        memory_by_tool: bool = False,
        done_actions: list[str] | None = None,
    ) -> list[dict]:
        """Extract and persist user preferences and/or alert subscriptions.

        Runs LLM-driven extraction only when intent signals are detected (or forced).

        Parameters
        ----------
        user_message:
            The raw user message to analyse.
        session_id:
            Current conversation/session identifier, used as subscription owner.
        notify_target:
            Telegram chat-id or other delivery target for new subscriptions.
        force_notification_compiler:
            When True, subscription extraction runs regardless of intent signals.
        memory_by_tool:
            The chat already saved/forgot memories with its tools this turn: no preference extraction.
        done_actions:
            Titles of the writes this turn made (routine, event, person…): the extractor never saves them again.

        Returns
        -------
        list[dict]
            Emitted memory/subscription signals (e.g. ``{"event": "memory.preference.added", ...}``).
        """
        t0 = time.perf_counter()
        logger.info(
            "event=memory_extract_start session_id=%s force_notification=%s",
            session_id, bool(force_notification_compiler),
        )
        signals: list[dict] = []
        # Selective memory (like Claude): the LLM extractor runs only when the message
        # can carry a durable fact; greetings/tests/questions never touch memory.
        # A module already stored what the turn said (person, routine, expense…): no second copy as a memory unless
        # the user asked to remember it (small-model bench 2026-10-30: «my mum is called Laura» → person + memory).
        stored_by_action = bool(done_actions) and not asks_to_remember(user_message)
        should_extract_prefs = not memory_by_tool and not stored_by_action and is_memory_worthy(user_message)
        # The turn already made it («tell me when flats come up» → a routine): an alert compiled beside it is a twin the
        # owner did not ask for (2026-12-24).
        should_extract_subs = force_notification_compiler or (
            has_notification_intent(user_message) and not done_actions)

        if not should_extract_prefs and not should_extract_subs:
            return signals

        prefs, domains, history_text = self._build_conversation_context(
            session_id)
        prefs_by_id: dict[int, dict] = {
            int(p["id"]): p for p in prefs if p.get("id") is not None
        }
        pref_context = (
            "\n".join(f"ID: {p['id']} | Fact: {p['fact']}" for p in prefs)
            if prefs else "None."
        )

        if should_extract_prefs:
            allow_deprecate = has_deprecate_intent(user_message)
            pref_prompt = prompt_config.prompt(
                "memory_preferences_template",
                pref_context=pref_context,
                domains=", ".join(domains),
                user_message=user_message,
                history_text=history_text,
                done_actions=", ".join(done_actions or []) or "none",
            )
            raw_pref = self._ask(pref_prompt)
            pref_actions = parse_preference_actions(
                raw_pref, domains, prefs, user_message, allow_deprecate=allow_deprecate
            )
            try:
                signals.extend(self._save_preferences(
                    pref_actions, prefs_by_id))
            except Exception as exc:
                logger.warning(
                    "event=memoryservice_save_preferences_failed [MemoryService] save preferences failed: %s", exc)

        if not should_extract_subs:
            return signals

        sub_prompt = prompt_config.prompt(
            "memory_subscriptions_template",
            domains=", ".join(domains),
            user_message=user_message,
            history_text=history_text,
        )
        if force_notification_compiler:
            sub_prompt += prompt_config.prompt(
                "memory_subscriptions_forced_suffix")

        raw_sub = self._ask(sub_prompt)
        fallback_target = (notify_target or "").strip() or session_id
        subscriptions = parse_subscription_actions(
            raw_sub, domains, owner=session_id, default_target=fallback_target
        )

        if not subscriptions:
            total_ms = int((time.perf_counter() - t0) * 1000)
            logger.info(
                "event=memory_extract_done session_id=%s total_ms=%s signals=%s",
                session_id, total_ms, len(signals),
            )
            return signals

        existing_subs = self._api_get(
            f"/subscriptions/active?owner={session_id}", default_val=[]) or []
        existing_map: dict[str, dict] = {
            str(s["subscription_id"]): s
            for s in existing_subs
            if s.get("subscription_id")
        }

        try:
            signals.extend(self._save_subscriptions(
                subscriptions, existing_map, session_id))
        except Exception as exc:
            logger.warning(
                "event=memoryservice_save_subscriptions_failed [MemoryService] save subscriptions failed: %s", exc)

        total_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "event=memory_extract_done session_id=%s total_ms=%s signals=%s",
            session_id, total_ms, len(signals),
        )
        return signals
