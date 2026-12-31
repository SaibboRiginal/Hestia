import requests
import os
import logging


logger = logging.getLogger("hestia_scout.archive_client")


class ArchiveDown(RuntimeError):
    """Archive did not answer: «no houses» and «I cannot read them» are two different things."""


class ArchiveClient:
    """Handles communication between the AI Worker and the Vault."""

    def __init__(self, api_url: str, hub_api_url: str | None = None):
        self.api_url = api_url
        self.hub_api_url = (hub_api_url or os.getenv(
            "HUB_API_URL", "http://hestia_hub:19001/api")).rstrip("/")

    def _route_archive(self, method: str, endpoint: str, body=None, query=None, timeout: int = 8):
        normalized = endpoint.lstrip("/")
        response = requests.post(
            f"{self.hub_api_url}/route/archive/{normalized}",
            json={
                "method": method.upper(),
                "headers": {},
                "query": query or {},
                "body": body,
                "timeout_seconds": timeout,
            },
            timeout=timeout + 1,
        )
        if response.status_code != 200:
            return None
        routed = response.json() or {}
        if int(routed.get("status_code", 500)) >= 400:
            return None
        return routed.get("payload")

    def get_unevaluated(self, domain: str) -> list:
        """Asks the Vault for homework. ``ArchiveDown`` when it does not answer (the caller plans another try)."""
        try:
            payload = self._route_archive(
                "GET", f"api/archive/{domain}/unevaluated", query={})
            if isinstance(payload, list):
                return payload
        except Exception as e:
            logger.warning("event=vault_connection_failed Vault connection failed: %s", e)
        raise ArchiveDown("waiting emails not readable")

    def read_again(self, domain: str, reader: int) -> int:
        """Puts the emails an older reader went through back in the queue. ``ArchiveDown`` when it does not answer."""
        answer = self._route_archive("POST", f"api/archive/{domain}/read-again", query={"reader": reader})
        if not isinstance(answer, dict) or "reopened" not in answer:
            raise ArchiveDown("old emails not reopened")
        return int(answer["reopened"])

    def save_evaluation(self, record_id: int, evaluation: dict) -> bool:
        """Sends the graded homework back to the Vault."""
        payload = {"evaluation": evaluation}

        try:
            routed_payload = self._route_archive(
                "PATCH", f"api/archive/{record_id}", body=payload)
            if routed_payload is not None:
                logger.info("event=vault_updated_record_record_id Vault updated record | record_id=%s", record_id)
                return True
            logger.warning("event=vault_rejected_update_record_id Vault rejected update | record_id=%s", record_id)
        except Exception as e:
            logger.warning("event=failed_update_vault Failed to update Vault: %s", e)
        return False

    def upsert_entity(self, entity_data: dict) -> bool:
        """
        Upsert entity to Archive: creates new or updates existing.
        Archive merges data intelligently, preferring longer/more complete values.
        No duplicates will be created - entity_id is unique.
        """
        try:
            routed_payload = self._route_archive(
                "POST", "api/entities", body=entity_data)
            if routed_payload is not None:
                logger.info("event=vault_upserted_entity_entity_id Vault upserted entity | entity_id=%s",
                            entity_data.get("entity_id"))
                return True
            logger.warning("event=vault_rejected_entity_payload Vault rejected entity payload")
        except Exception as e:
            logger.warning("event=failed_route_entity_vault Failed to route entity to Vault: %s", e)
        return False

    def upsert_subscription(self, body: dict) -> bool:
        """Create or change one alert of the owner (its ``subscription_id`` is the key)."""
        try:
            return self._route_archive("POST", "api/subscriptions", body=body) is not None
        except Exception as e:
            logger.warning("[🔄] event=subscription_upsert_failed id=%s error=%s", body.get("subscription_id"), e)
        return False

    def get_entity_records(self, domain: str, status: str = "active", limit: int = 1000,
                           include_embedding: bool = True, strict: bool = False) -> list:
        """The records of a domain; when Archive does not answer ``[]``, or ``ArchiveDown`` with ``strict``."""
        try:
            query = {"domain": domain, "status": status, "limit": limit}
            if not include_embedding:
                query["include_embedding"] = "false"
            payload = self._route_archive("GET", "api/entities/records", query=query, timeout=8)
            if isinstance(payload, list):
                return payload
            logger.warning("event=vault_rejected_entity_records_request Vault rejected entity records request")
        except Exception as e:
            logger.warning("event=failed_fetch_entity_records Failed to fetch entity records: %s", e)
        if strict:
            raise ArchiveDown("listings not readable")
        return []

    def get_all_entity_ids(self, domain: str, status: str = "active", limit: int = 5000) -> set[str]:
        """Return a set of all known entity_ids for a domain from Archive.

        Used for pre-parse deduplication: the result is a local cache that
        avoids per-URL round trips to Archive during the classification phase.
        """
        return set(self.get_entity_map(domain=domain, status=status, limit=limit))

    def get_entity_map(self, domain: str, status: str = "active", limit: int = 5000) -> dict[str, dict]:
        """``entity_id → record`` of a domain (one call; Archive has no route to read one entity by id).
        ``ArchiveDown`` when it does not answer: an empty map would make every known house a new one."""
        records = self.get_entity_records(domain=domain, status=status, limit=limit, include_embedding=False, strict=True)
        return {str(r["entity_id"]): r for r in records if isinstance(r, dict) and r.get("entity_id")}

    def cleanup_entities(self, domain: str, required_fields: list[str], require_created_at: bool = True, dry_run: bool = False) -> dict:
        payload = {
            "domain": domain,
            "required_fields": required_fields,
            "require_created_at": require_created_at,
            "delete_limit": 2000,
            "dry_run": dry_run,
        }
        try:
            routed_payload = self._route_archive(
                "POST", "api/entities/cleanup", body=payload, timeout=10)
            if isinstance(routed_payload, dict):
                return routed_payload
            logger.warning("event=vault_cleanup_request_failed Vault cleanup request failed")
        except Exception as e:
            logger.warning("event=failed_cleanup_call Failed cleanup call: %s", e)
        return {}
