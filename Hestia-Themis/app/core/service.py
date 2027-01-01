"""Themis core: values, scopes, state, history/undo, presets, proposals.

Archive stores (``/api/settings-store/*`` via Hub), modules declare (registry), Hermes
delivers anything addressed to the user. Themis never applies an assistant's
proposal by itself: only an answer from the user (any client) does.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, quote

from .hub import Hub, HubError
from .registry import Registry
from .validation import SettingValueError, validate
from hestia_common import failures
from hestia_common.search import closest
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_themis.service")

USER_SCOPES = ("session", "client", "profile")          # resolution order for scope=user definitions
ACTORS_ASSISTANT = {"oracle", "athena"}
HISTORY_KEEP = 10
HISTORY_KEEP_SCAN = 500                                   # Log page: newest changes read from Archive (max)
PROPOSAL_TTL_HOURS = 24
PROFILE_ID = "owner"
PERSONAL_SECONDS = 10.0                                   # how long the personal values are kept in memory
SELF_OWNER = "themis"                                     # Themis' own settings (personal ones): nothing to reload


class ThemisError(Exception):
    def __init__(self, message: str, status: int = 400, detail: Any = None):
        super().__init__(message)
        self.status = status
        self.detail = detail


def _short(value: Any, limit: int = 80) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# User-scope settings owned by a client (its own UI config, e.g. webui.dashboards): a proposal targets that
# client's layer, otherwise the client value would keep hiding the approved one.
CLIENT_MODULES = {"webui", "telegram"}


def _describe(value: Any, d: dict | None = None) -> str:
    """Readable preview for a confirmation card: lists of titled objects become «A» (3), «B» (5); a choice
    shows its label («Direct», not «direct»)."""
    for option in (d or {}).get("options") or []:
        if isinstance(option, dict) and option.get("value") == value and option.get("label"):
            return tr(str(option["label"]))   # declared labels are plain English, translated at the edge
    if isinstance(value, dict) and len(value) == 1 and isinstance(next(iter(value.values())), list):
        value = next(iter(value.values()))
    if isinstance(value, list) and value and all(isinstance(v, dict) and v.get("title") for v in value):
        parts = []
        for v in value[:6]:
            items = v.get("items")
            parts.append(f"«{v['title']}»" + (tr(" ({0} items)", len(items)) if isinstance(items, list) else ""))
        return ", ".join(parts) + (tr("alt:: and {0} more", len(value) - 6) if len(value) > 6 else "")
    return _short(value, 160)


def _change(value: Any, current: Any, d: dict, reason: str) -> tuple[str, str]:
    """``(the change, the reason)`` for a card. A value made of parts (the lists of models) reads as raw data: then the
    proposer's own words say the change, and nothing is repeated as a reason."""
    if isinstance(value, dict) and value and all(isinstance(v, dict) for v in value.values()) and reason:
        return reason, ""
    return f"{_describe(current, d)} → {_describe(value, d)}", reason


class Themis:
    def __init__(self, hub: Hub, registry: Registry):
        self.hub = hub
        self.registry = registry
        self._boot = int(time.time())
        self._counter = 0
        self._lock = threading.Lock()
        self._personal: tuple[str, float, dict[str, Any]] | None = None   # (revision, valid until, values)

    # ── revision ────────────────────────────────────────────────────────────
    @property
    def revision(self) -> str:
        return f"{self._boot}-{self._counter}"

    def _bump(self, reason: str) -> str:
        with self._lock:
            self._counter += 1
        logger.info("event=themis_revision revision=%s reason=%s", self.revision, reason)
        return self.revision

    # ── storage (Archive) ───────────────────────────────────────────────────
    def _stored(self, *, key: str | None = None, prefix: str | None = None, scope: str | None = None,
                scope_id: str | None = None) -> list[dict]:
        rows = self.hub.ok("archive", "GET", "api/settings-store/values",
                           query={"key": key, "prefix": prefix, "scope": scope, "scope_id": scope_id})
        return [r for r in rows if self._still_valid(r)] if isinstance(rows, list) else []

    def _still_valid(self, row: dict) -> bool:
        """False for a choice that an update took away or renamed: the setting goes back to its default instead of
        handing the module a value it no longer knows. The row stays in Archive (going back a version finds it)."""
        d = self.registry.definition(row.get("key") or "")
        if not d or d.get("type") != "enum" or not d.get("options"):
            return True
        # Compared here and not with ``validate``: its message is translated, and the language is a setting itself.
        if str(row.get("value")) in {str(o.get("value")) for o in d["options"]}:
            return True
        logger.info("[🔄] event=themis_stored_choice_unknown key=%s fallback=default", row.get("key"))
        return False

    def system_values(self, owner: str) -> dict[str, Any]:
        return {r["key"]: r.get("value") for r in self._stored(prefix=f"{owner}.", scope="system")}

    # ── registration ────────────────────────────────────────────────────────
    def shared_values(self, owner: str) -> dict[str, Any]:
        """Other owners' settings that ``owner`` follows (the personal ones…): stored value or default."""
        out: dict[str, Any] = {}
        for key in self.registry.follows(owner):
            d = self.registry.definition(key)
            if not d:
                continue
            rows = self._stored(key=key, scope="system")
            out[key] = rows[0].get("value") if rows else d.get("default")
        return out

    # ── registration ────────────────────────────────────────────────────────
    def register(self, owner: str, definitions: list[dict], presets: list[dict] | None,
                 effective: dict | None, follows: list | None = None) -> dict:
        if not owner or not isinstance(definitions, list):
            raise ThemisError(tr("owner and definitions are required"))
        if self.registry.register(owner, definitions, presets, effective, follows):
            self._bump(f"schema:{owner}")
        try:
            values = self.system_values(owner)
            shared = self.shared_values(owner)
        except Exception as exc:
            logger.warning("[🔄] event=themis_archive_unreachable owner=%s error=%s", owner, exc)
            raise ThemisError(failures.why(exc, archive=True).text, 503)
        return {"owner": owner, "values": values, "shared": shared, "revision": self.revision}

    # ── module state ────────────────────────────────────────────────────────
    def _effective(self, owner: str) -> dict | None:
        try:
            status, payload = self.hub.call(owner, "GET", "api/settings/effective", timeout=3)
            if status < 400 and isinstance(payload, dict):
                self.registry.set_effective(owner, payload.get("values") or {})
                return payload
        except Exception:
            pass
        return None

    def _effective_many(self, owners: list[str]) -> dict[str, dict | None]:
        if not owners:
            return {}
        with ThreadPoolExecutor(max_workers=min(8, len(owners))) as pool:
            return dict(zip(owners, pool.map(self._effective, owners)))

    def _notify_reload(self, owner: str, key: str = "") -> None:
        """Push the owner's stored system values (and the ones it follows); it applies live ones at once.
        A change of ``key`` also reaches every module that follows it (personal settings)."""
        targets = [o for o in dict.fromkeys([owner, *(self.registry.followers(key) if key else [])])
                   if o != SELF_OWNER]

        def _run(target: str):
            try:
                self.hub.call(target, "POST", "api/settings/reload",
                              body={"values": self.system_values(target), "shared": self.shared_values(target)},
                              timeout=5)
            except Exception as exc:
                logger.warning("[🔄] event=themis_reload_failed owner=%s error=%s "
                               "fallback=module_reregisters", target, exc)
        for target in targets:
            threading.Thread(target=_run, args=(target,), daemon=True, name=f"themis-reload-{target}").start()

    # ── listing ─────────────────────────────────────────────────────────────
    def _user_layers(self, keys: set[str], client: str, session: str) -> dict[str, dict[str, Any]]:
        layers: dict[str, dict[str, Any]] = {s: {} for s in USER_SCOPES}
        wanted = {"profile": PROFILE_ID, "client": client, "session": session}
        for scope, scope_id in wanted.items():
            if not scope_id:
                continue
            for row in self._stored(scope=scope, scope_id=scope_id):
                if row["key"] in keys:
                    layers[scope][row["key"]] = row.get("value")
        return layers

    def owner_language(self) -> str:
        """``themis.personal.language`` as a code, read without translating (it decides the translation)."""
        from hestia_common import identity
        return identity.language_code(self.personal(identity.LANGUAGE))

    def personal(self, key: str) -> Any:
        """The current value of one personal setting, read without translating (``None`` when not declared): the
        reader of Themis's own fixed texts (language, assistant's name and gender).

        Each text asks for five of them, so they are read together and kept until a setting changes (the revision) or
        ``PERSONAL_SECONDS`` pass (a backup put back writes in Archive without passing here)."""
        revision, now = self.revision, time.monotonic()
        kept = self._personal
        if kept is None or kept[0] != revision or now >= kept[1]:
            items = self.list(module=SELF_OWNER, include_status=False, translate=False)["items"]
            kept = self._personal = (revision, now + PERSONAL_SECONDS, {i["key"]: i.get("value") for i in items})
        return kept[2].get(key)

    def search(self, q: str, module: str | None = None, limit: int = 15) -> list[dict]:
        """For a query written by a model: every word first, like the page; else the settings that share most words
        with it, in the module asked and then in all of them. It writes «automatic themes by date» and guesses the
        module: with every word needed it found nothing and asked seven times (2026-12-24)."""
        items = self.list(module=module, q=q, include_status=False)["items"][:limit]
        for where in dict.fromkeys((module, None)) if q and not items else ():
            english = {d["key"]: d for d in self.registry.definitions(where)}

            def texts(i: dict) -> tuple:
                d = english.get(i["key"], {})
                return (f"{i.get('label')} {d.get('label')} {i['key'].replace('.', ' ')}", i.get("group"), i.get("help"), d.get("help"),
                        *(o.get("label") for o in i.get("options") or [] if isinstance(o, dict)))
            items = closest(q, self.list(module=where, include_status=False)["items"], texts, limit)
            if items:
                break
        return items

    def list(self, *, module: str | None = None, q: str = "", client: str = "", session: str = "",
             include_status: bool = True, translate: bool = True) -> dict:
        """Settings with their current value, where it comes from and its state. Labels, help, groups and option
        labels are in the owner's language (``translate``); keys and values never change."""
        defs = self.registry.definitions(module, q, self.owner_language() if q else "")
        system_rows = {r["key"]: r for r in self._stored(scope="system")}
        user_keys = {d["key"] for d in defs if d.get("scope") == "user"}
        layers = self._user_layers(user_keys, client, session) if user_keys else {}
        owners = sorted({d["module"] for d in defs if d.get("scope") != "user"})
        effective = self._effective_many(owners) if include_status else {}
        items = []
        for d in defs:
            item = dict(d)
            if d.get("scope") == "user":
                source, value = "default", d.get("default")
                for scope in ("profile", "client", "session")[::-1]:
                    if d["key"] in layers.get(scope, {}):
                        source, value = scope, layers[scope][d["key"]]
                        break
                item.update(value=value, source=source, status="ok")
            else:
                row = system_rows.get(d["key"])
                value = row.get("value") if row else d.get("default")
                item.update(value=value, source="stored" if row else "default",
                            updated_by=(row or {}).get("updated_by"), updated_at=(row or {}).get("updated_at"))
                if include_status:
                    eff = effective.get(d["module"])
                    if eff is None:
                        item["status"] = "offline"
                    elif d.get("apply") == "restart" and (eff.get("values") or {}).get(d["key"]) != value:
                        item["status"] = "restart_required"
                    else:
                        item["status"] = "ok"
            items.append(item)
        presets = self.preset_states(module, items)
        if translate:
            from hestia_common.settings_client import translated
            lang = self.owner_language()
            items = [translated(i, lang) for i in items]
            # the group and each choice of it (label, help): «Calm» is read in the owner's language too
            presets = [dict(translated(p, lang), presets=[translated(x, lang) for x in p.get("presets") or []])
                       for p in presets]
        return {"revision": self.revision, "items": items, "presets": presets}

    def preset_states(self, module: str | None, items: list[dict]) -> list[dict]:
        """Presets per group with the one matching the current values (else ``custom``)."""
        current = {i["key"]: i.get("value") for i in items}
        out = []
        for owner in ([module] if module else self.registry.modules()):
            by_group: dict[str, list[dict]] = {}
            for p in self.registry.presets(owner):
                by_group.setdefault(p.get("group", ""), []).append(p)
            for group, presets in by_group.items():
                active = next((p["id"] for p in presets
                               if all(current.get(k, object()) == v for k, v in (p.get("values") or {}).items())),
                              "custom")
                out.append({"module": owner, "group": group, "active": active,
                            "presets": [{k: p.get(k) for k in ("id", "label", "help", "values")} for p in presets]})
        return out

    def get(self, key: str, *, client: str = "", session: str = "", include_status: bool = True) -> dict:
        d = self.registry.definition(key)
        if not d:
            raise ThemisError(tr("unknown setting {0}", key), 404)
        found = [i for i in self.list(module=d["module"], client=client, session=session,
                                      include_status=include_status)["items"] if i["key"] == key]
        return found[0] if found else dict(d, value=d.get("default"), source="default")

    def options(self, key: str, *, client: str = "", session: str = "") -> dict:
        """Choices for a setting: static ``options`` or the owning module's ``options_source``
        (``{other.key}`` placeholders filled with current values), so every client gets the same list."""
        d = self.registry.definition(key)
        if not d:
            raise ThemisError(tr("unknown setting {0}", key), 404)
        if d.get("options"):
            from hestia_common.settings_client import translated
            return {"key": key, "options": translated(d, self.owner_language())["options"], "source": "static"}
        source = str(d.get("options_source") or "")
        if not source:
            return {"key": key, "options": [], "source": "none"}
        values: dict[str, Any] = {}
        for ref in re.findall(r"\{([^{}]+)\}", source):
            if ref not in values:
                values[ref] = self.get(ref, client=client, session=session, include_status=False).get("value") \
                    if self.registry.definition(ref) else ""
        path = re.sub(r"\{([^{}]+)\}", lambda m: quote(str(values.get(m.group(1), "")), safe=""), source)
        module = d["module"]
        if not path.startswith("/") and ":" in path:   # «<module>:/path»: a personal setting resolved by another module
            module, _, path = path.partition(":")
        path, _, qs = path.partition("?")
        try:
            status, payload = self.hub.call(module, "GET", path, query=dict(parse_qsl(qs)), timeout=6)
        except Exception as exc:
            logger.warning("[🔄] event=themis_options_failed key=%s error=%s", key, exc)
            return {"key": key, "options": [], "source": "offline"}
        opts = (payload or {}).get("options") if isinstance(payload, dict) else payload
        if status >= 400 or not isinstance(opts, list):
            return {"key": key, "options": [], "source": "error"}
        return {"key": key, "source": "module", "options": [
            o if isinstance(o, dict) else {"value": o, "label": str(o)} for o in opts]}

    # ── writing ─────────────────────────────────────────────────────────────
    def _target(self, d: dict, scope: str | None, scope_id: str | None) -> tuple[str, str]:
        if d.get("scope") == "user":
            scope = scope or "profile"
            if scope not in USER_SCOPES:
                raise ThemisError(tr("allowed scopes: profile, client, session"))
            scope_id = PROFILE_ID if scope == "profile" else (scope_id or "")
            if not scope_id:
                raise ThemisError(tr("scope_id required for scope {0}", scope))
            return scope, scope_id
        if scope not in (None, "", "system"):
            raise ThemisError(tr("this setting applies to the whole system (scope system)"))
        return "system", ""

    def set(self, key: str, value: Any, *, scope: str | None = None, scope_id: str | None = None,
            actor: str = "user", reason: str = "") -> dict:
        d = self.registry.definition(key)
        if not d:
            raise ThemisError(tr("unknown setting {0}", key), 404)
        if actor in ACTORS_ASSISTANT:
            raise ThemisError(tr("the assistant can only propose changes"), 403)
        try:
            value = validate(d, value)
        except SettingValueError as exc:
            raise ThemisError(f"{tr(str(d.get('label') or key))}: {exc}", 422)
        scope, scope_id = self._target(d, scope, scope_id)
        self.hub.ok("archive", "PUT", "api/settings-store/values", body={
            "key": key, "scope": scope, "scope_id": scope_id, "value": value, "actor": actor,
            "reason": reason or None, "history_keep": HISTORY_KEEP})
        logger.info("event=themis_setting_set key=%s scope=%s actor=%s", key, scope, actor)
        if scope == "system":
            self._notify_reload(d["module"], key)
        self._bump(f"set:{key}")
        return {"key": key, "scope": scope, "scope_id": scope_id, "value": value, "revision": self.revision}

    def reset(self, key: str, *, scope: str | None = None, scope_id: str | None = None,
              actor: str = "user") -> dict:
        d = self.registry.definition(key)
        if not d:
            raise ThemisError(tr("unknown setting {0}", key), 404)
        scope, scope_id = self._target(d, scope, scope_id)
        self.hub.ok("archive", "DELETE", "api/settings-store/values", query={
            "key": key, "scope": scope, "scope_id": scope_id, "actor": actor, "history_keep": HISTORY_KEEP})
        if scope == "system":
            self._notify_reload(d["module"], key)
        self._bump(f"reset:{key}")
        return {"key": key, "scope": scope, "value": d.get("default"), "revision": self.revision}

    def history(self, key: str, *, scope: str = "system", scope_id: str = "", limit: int = HISTORY_KEEP) -> list:
        rows = self.hub.ok("archive", "GET", "api/settings-store/history",
                           query={"key": key, "scope": scope, "scope_id": scope_id, "limit": limit})
        return rows if isinstance(rows, list) else []

    def history_all(self, *, limit: int = 50, offset: int = 0, module: str = "", actor: str = "", key: str = "",
                    sessions: bool = False) -> dict:
        """Every recorded change (all keys, newest first, paged) for the Log page. Archive keeps the last
        ``HISTORY_KEEP`` changes per key; ``undoable`` marks the latest change of its key/scope (the one the
        existing ``undo`` restores). Session copies (new chat = profile values copied) are hidden by default."""
        limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
        rows = self.hub.ok("archive", "GET", "api/settings-store/history",
                           query={"key": key or None, "limit": HISTORY_KEEP_SCAN})
        rows = rows if isinstance(rows, list) else []
        actors = [a.strip() for a in actor.split(",") if a.strip()]
        seen: set[tuple] = set()
        out: list[dict] = []
        for r in rows:
            ident = (r.get("key"), r.get("scope"), r.get("scope_id") or "")
            latest = ident not in seen
            seen.add(ident)
            if r.get("scope") == "session" and not sessions:
                continue
            d = self.registry.definition(str(r.get("key") or "")) or {}
            row_module = d.get("module") or str(r.get("key") or "").split(".", 1)[0]
            if module and row_module != module:
                continue
            who = str(r.get("actor") or "")
            if actors and not any(who == a or who.startswith(f"{a}:") for a in actors):
                continue
            reason = str(r.get("reason") or "")
            kind = ("undo" if reason == "cancel" else "reset" if r.get("new_value") is None
                    else "approved" if reason.startswith("proposal approved") else
                    "preset" if reason.startswith("preset ") else "change")
            out.append({**r, "label": d.get("label") or r.get("key"), "module": row_module, "type": d.get("type"),
                        "kind": kind, "latest": latest,
                        "undoable": latest and bool(d) and r.get("scope") != "session",
                        # what the assistant may touch: the choices of «undo» outside the site, where it asks for it
                        "proposable": latest and bool(d) and r.get("scope") != "session"
                        and d.get("oracle", "propose") == "propose"})
        page = out[offset: offset + limit]
        return {"items": page, "total": len(out), "offset": offset,
                "next_offset": offset + limit if offset + limit < len(out) else None,
                "scanned": len(rows), "keep_per_key": HISTORY_KEEP}

    def owner_target(self, key: str) -> tuple[str, str]:
        """Where the owner's choice for this setting lives: the system, a client's own layer, or his profile."""
        d = self.registry.definition(key) or {}
        if d.get("scope") != "user":
            return "system", ""
        return ("client", d["module"]) if d.get("module") in CLIENT_MODULES else ("profile", PROFILE_ID)

    def undo(self, key: str, *, scope: str = "system", scope_id: str = "", actor: str = "user") -> dict:
        """Restore the value before the last change (as a new change, so undo is undoable)."""
        rows = self.history(key, scope=scope, scope_id=scope_id, limit=1)
        if not rows:
            raise ThemisError(tr("nothing to undo"), 404)
        old = rows[0].get("old_value")
        if old is None:
            return self.reset(key, scope=scope, scope_id=scope_id, actor=actor)
        return self.set(key, old, scope=scope, scope_id=scope_id, actor=actor, reason="cancel")

    def apply_preset(self, module: str, preset_id: str, *, actor: str = "user") -> dict:
        preset = next((p for p in self.registry.presets(module) if p.get("id") == preset_id), None)
        if not preset:
            raise ThemisError(tr("unknown preset"), 404)
        applied = {}
        for key, value in (preset.get("values") or {}).items():
            applied[key] = self.set(key, value, actor=actor, reason=f"preset {preset.get('label')}")["value"]
        return {"module": module, "preset": preset_id, "applied": applied, "revision": self.revision}

    def init_session(self, session: str, client: str) -> dict:
        """New chat session: copy profile (+client) values of user settings into the session."""
        keys = {d["key"] for d in self.registry.definitions() if d.get("scope") == "user"}
        layers = self._user_layers(keys, client, "")
        merged = {**layers.get("profile", {}), **layers.get("client", {})}
        for key, value in merged.items():
            self.hub.ok("archive", "PUT", "api/settings-store/values", body={
                "key": key, "scope": "session", "scope_id": session, "value": value,
                "actor": client or "user", "reason": tr("new session"), "history_keep": 1})
        if merged:
            self._bump(f"session:{session}")
        return {"session": session, "copied": sorted(merged), "revision": self.revision}

    # ── proposals (assistant → user's confirmation via Hermes) ─────────────
    def _unknown_key_hint(self, key: str) -> str:
        """A model guessing a key (``response_style``) gets the real candidates to retry with (bench 2026-10-30)."""
        words = [w for w in re.split(r"[^a-zà-ù0-9]+", key.lower()) if len(w) > 3]
        found: list[str] = []
        for word in words:
            try:
                items = self.list(q=word, include_status=False)["items"]
            except Exception:  # noqa: BLE001 — a hint must never break the error
                items = []
            found += [i["key"] for i in items if i["key"] not in found]
        if not found:   # English guess, Italian labels: the personal settings are what a chat usually means
            found = sorted((d["key"] for d in self.registry.definitions(None, "") if d.get("scope") == "user"),
                           key=lambda k: ".chat." not in k)
        tail = f" Nearby keys: {', '.join(found[:8])}." if found else ""
        return f"unknown setting {key}: find the exact key with settings_search.{tail}"

    def propose(self, key: str, value: Any, *, proposer: str, reason: str = "",
                scope: str | None = None, scope_id: str | None = None, origin: dict | None = None) -> dict:
        """``origin`` = ``{client, session_id}`` when the proposal is born in a chat: the answer is a
        confirmation card in that same chat (``confirm`` in the result, Oracle emits it as a ``question``);
        Hermes keeps it only as a quiet inbox copy."""
        d = self.registry.definition(key)
        if not d:
            raise ThemisError(self._unknown_key_hint(key), 404)
        if d.get("oracle", "propose") != "propose":
            raise ThemisError(tr("only the user can change this setting"), 403)
        try:
            value = validate(d, value)
        except SettingValueError as exc:
            raise ThemisError(f"{tr(str(d.get('label') or key))}: {exc}", 422)
        if not scope and d.get("scope") == "user" and d.get("module") in CLIENT_MODULES:
            scope, scope_id = "client", d["module"]
        scope, scope_id = self._target(d, scope, scope_id)
        current = self.get(key, client=scope_id if scope == "client" else "").get("value")
        if current == value:
            return {"status": "unchanged", "key": key, "value": value}
        for p in self.proposals(status="pending"):
            if p.get("key") == key and p.get("value") == value:
                return {**p, "status": "already_pending",
                        **({"confirm": self._confirm(d, p, current)} if origin else {})}
        proposal_id = uuid.uuid4().hex[:12]
        row = self.hub.ok("archive", "POST", "api/settings-store/proposals", body={
            "proposal_id": proposal_id, "key": key, "scope": scope, "scope_id": scope_id, "value": value,
            "reason": (reason or "")[:500], "proposer": proposer,
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=PROPOSAL_TTL_HOURS)).isoformat()})
        self._bump(f"proposal:{proposal_id}")
        self._notify_proposal(d, row or {}, current, origin)
        logger.info("event=themis_proposal_created id=%s key=%s proposer=%s origin=%s", proposal_id, key, proposer,
                    (origin or {}).get("client", "-"))
        result = {"status": "pending", **(row or {}), "label": d.get("label"), "current": current}
        if origin:
            result["confirm"] = self._confirm(d, row or {"proposal_id": proposal_id, "value": value, "reason": reason},
                                              current)
        return result

    def _proposal_text(self, d: dict, row: dict, current: Any) -> str:
        # The owner reads it: never a module name (R5). Athena's own proposals are the assistant's.
        proposer = str(row.get("proposer") or "")
        if proposer.startswith("external:"):   # an external AI through the Hestia-MCP door
            who = tr("{0} (external AI)", proposer[len('external:'):])
        else:
            who = tr("{assistant} (chat)") if proposer == "oracle" else tr("{assistant}")
        change, reason = _change(row.get("value"), current, d, str(row.get("reason") or ""))
        text = tr("⚙️ {0} proposes to change «{1}»: {2}.", who, tr(d.get('label') or d.get('key')), change)
        if reason:
            text += tr("\nReason: {0}", reason)
        return text

    @staticmethod
    def _decision_actions(pid: str) -> list[dict]:
        return [
            {"id": "approve", "label": tr("Approve"), "text": "✅ " + tr("Approve"), "style": "primary", "service": "themis",
             "method": "POST", "path": f"/api/settings/proposals/{pid}/approve", "body": {"by": "<client>"}},
            {"id": "reject", "label": tr("Reject"), "text": "❌ " + tr("Reject"), "style": "danger", "service": "themis",
             "method": "POST", "path": f"/api/settings/proposals/{pid}/reject", "body": {"by": "<client>"}},
        ]

    def _confirm(self, d: dict, row: dict, current: Any) -> dict:
        """Card for the chat that asked (Oracle ``question`` packet, kind confirm). Answer = one action id,
        routed by Oracle through Hub with ``<client>`` replaced by the answering client."""
        pid = str(row.get("proposal_id") or "")
        change, reason = _change(row.get("value"), current, d, str(row.get("reason") or ""))
        prompt = f"«{tr(d.get('label') or d.get('key'))}»: {change}"
        if reason:
            prompt += f"\n{reason}"
        actions = self._decision_actions(pid)
        return {"question_id": f"themis:{pid}", "header": tr("Do you confirm the change?"), "prompt": prompt,
                "options": [{"label": a["label"], "value": a["id"]} for a in actions],
                "actions": {a["id"]: {k: a[k] for k in ("service", "method", "path", "body")} for a in actions}}

    def proposals(self, status: str | None = None, proposal_id: str | None = None) -> list[dict]:
        """Proposals (newest 200), or the one ``proposal_id`` whatever its age (an answer must always find it)."""
        rows = self.hub.ok("archive", "GET", "api/settings-store/proposals",
                           query={"status": status, "proposal_id": proposal_id, "limit": 200})
        rows = rows if isinstance(rows, list) else []
        now = datetime.now(timezone.utc)
        out = []
        for p in rows:   # lazy expiry: no timers
            exp = p.get("expires_at")
            if p.get("status") == "pending" and exp:
                try:
                    if datetime.fromisoformat(str(exp).replace("Z", "+00:00")) < now:
                        self._close(p, "expired", "themis", notify=True)
                        p = dict(p, status="expired")
                except (ValueError, ThemisError, HubError):
                    pass
            if status is None or p.get("status") == status:
                d = self.registry.definition(str(p.get("key") or ""))
                out.append(dict(p, label=d.get("label")) if d else p)
        return out

    def _close(self, proposal: dict, status: str, by: str, notify: bool) -> dict:
        try:
            row = self.hub.ok("archive", "PATCH", f"api/settings-store/proposals/{proposal['proposal_id']}",
                              body={"status": status, "decided_by": by, "only_if_status": "pending"})
        except HubError as exc:
            if exc.status == 409:
                raise ThemisError(tr("proposal already handled"), 409, {"status": "already_decided"})
            raise
        self._bump(f"proposal_{status}:{proposal['proposal_id']}")
        if notify:
            self._tell_closed(proposal, status, by)
        return row or {}

    def _tell_closed(self, proposal: dict, status: str, by: str) -> None:
        outcome = {"approved": tr("alt::Approved"), "rejected": tr("alt::Rejected"), "expired": tr("alt::Expired")}.get(status, status)
        self._emit("settings.proposal_closed", f"settings.proposal_closed:{proposal['proposal_id']}",
                   {"proposal_id": proposal["proposal_id"], "decision": status, "key": proposal.get("key"),
                    "closes": f"settings.proposal:{proposal['proposal_id']}",
                    "outcome_text": f"{outcome} ({by})" if by != "themis" else outcome})

    def decide(self, proposal_id: str, approve: bool, *, by: str = "user") -> dict:
        found = [p for p in self.proposals(proposal_id=proposal_id) if p.get("proposal_id") == proposal_id]
        if not found:
            raise ThemisError(tr("unknown proposal"), 404)
        proposal = found[0]
        if proposal.get("status") != "pending":
            raise ThemisError(tr("proposal already {0}", proposal.get('status')), 409,
                              {"status": "already_decided", "decision": proposal.get("status")})
        if not approve:
            self._close(proposal, "rejected", by, notify=True)
            return {"status": "rejected", "proposal_id": proposal_id}
        if not self.registry.definition(str(proposal.get("key") or "")):
            raise ThemisError(tr("unknown setting {0}", proposal.get("key")), 404)
        self._close(proposal, "approved", by, notify=False)
        try:
            result = self._apply_approved(proposal, by)
        except Exception as exc:              # «approved» but not written: it waits again, so the tap can be repeated
            logger.warning("[🔄] event=themis_proposal_not_applied id=%s error=%s fallback=pending", proposal_id, exc)
            try:
                self.hub.ok("archive", "PATCH", f"api/settings-store/proposals/{proposal_id}",
                            body={"status": "pending", "decided_by": None, "only_if_status": "approved"})
            except Exception as again:
                logger.warning("[🔄] event=themis_proposal_not_reopened id=%s error=%s", proposal_id, again)
            raise
        self._tell_closed(proposal, "approved", by)
        return {"status": "approved", "proposal_id": proposal_id, **result}

    def _apply_approved(self, proposal: dict, by: str) -> dict:
        """Write an approved proposal (actor = proposer, so history shows who suggested it)."""
        d = self.registry.definition(proposal["key"]) or {}
        self.hub.ok("archive", "PUT", "api/settings-store/values", body={
            "key": proposal["key"], "scope": proposal.get("scope") or "system",
            "scope_id": proposal.get("scope_id") or "", "value": proposal.get("value"),
            "actor": proposal.get("proposer") or "assistant",
            "reason": f"proposal approved ({by}): {proposal.get('reason') or ''}"[:500],
            "history_keep": HISTORY_KEEP})
        if (proposal.get("scope") or "system") == "system" and d.get("module"):
            self._notify_reload(d["module"], proposal["key"])
        self._bump(f"approved:{proposal['key']}")
        self._emit("settings.changed", f"settings.changed:{proposal['proposal_id']}",
                   {"key": proposal["key"], "label": d.get("label"), "value": proposal.get("value"),
                    "title": tr("Setting changed"), "level": "success",
                    "_message": tr("✅ Setting changed: {0} → {1}", tr(d.get('label') or proposal['key']), _describe(proposal.get('value'), d))})
        return {"key": proposal["key"], "value": proposal.get("value"), "revision": self.revision}

    # ── outbound: always through Hermes ─────────────────────────────────────
    def _emit(self, kind: str, entity_id: str, payload: dict) -> None:
        def _run():
            try:
                self.hub.call("hermes", "POST", "api/events/ingest", body={
                    "event_type": "service.action_required" if kind == "settings.proposal" else kind,
                    "domain": "system", "entity_id": entity_id,
                    "payload": {"kind": kind, "service": "themis", "source": "themis", "domain": "settings",
                                "_source": "themis", "_title": payload.get("title") or tr("Settings"),
                                "target": "owner", "dedupe_key": entity_id, **payload}}, timeout=8)
            except Exception as exc:
                logger.warning("[🔄] event=themis_hermes_emit_failed kind=%s error=%s "
                               "fallback=panel_banner", kind, exc)
        threading.Thread(target=_run, daemon=True, name="themis-hermes").start()

    def _notify_proposal(self, d: dict, row: dict, current: Any, origin: dict | None = None) -> None:
        pid = row.get("proposal_id", "")
        payload = {"proposal_id": pid, "key": d.get("key"), "title": tr("Setting change proposal"),
                   "level": "warning", "_message": self._proposal_text(d, row, current),
                   "_actions": self._decision_actions(pid)}
        if origin:   # asked in a chat: the card is there; Hermes keeps a quiet inbox copy (no push)
            payload.update({"_origin": origin, "_quiet": True})
        self._emit("settings.proposal", f"settings.proposal:{pid}", payload)
