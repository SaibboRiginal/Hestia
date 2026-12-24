"""Export / import of the user's own agenda (hestia_common.transfer, dossier 2026-10-20-import-export).

What travels: items the user created, and module rules the user changed (moved, edited, paused, cancelled) —
the user's decisions. Module defaults left as they are do not travel: every Hestia registers its own.
Run state (last run, attempts, run log) stays where it happened.

The appointments and reminders that live only here (no calendar linked, source ``local``) are a section of their own:
the linked calendars come back by themselves, these exist nowhere else.
"""
from __future__ import annotations

from hestia_common.transfer import Section

from core import archive_client
from services import agenda
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

FIELDS = ("type", "owner", "title", "description", "start_at", "end_at", "recurrence", "tz", "status", "action",
          "params", "skips", "overrides", "parent", "created_by", "user_modified")
LOCAL = "local"
TYPE_LABELS = {"event": "Event", "task": "Activity", "job": "Recurring rule", "window": "Window"}


def _mine(item: dict) -> bool:
    return item.get("created_by") == "user" or bool(item.get("user_modified"))


class AgendaSection(Section):
    def __init__(self):
        super().__init__("agenda", tr("Agenda"), icon="calendar",
                         help=tr("The items you created and the module rules you changed (times, pauses, cancelled)."))

    def records(self, *, deleted: bool = False) -> list[dict]:
        out = []
        for row in agenda._raw_items():
            item = agenda._to_item(row)
            if not item.get("key") or not _mine(item):
                continue
            out.append({"key": item["key"], **{f: item.get(f) for f in FIELDS},
                        "updated_at": row.get("updated_at") or row.get("created_at")})
        return out

    def refs(self, rec: dict) -> set[str]:
        return set()

    def title(self, rec: dict) -> str:
        return str(rec.get("title") or rec["key"])

    def subtitle(self, rec: dict) -> str:
        parts = [tr(TYPE_LABELS.get(rec.get("type") or "", "")), str(rec.get("start_at") or "")[:16]]
        if rec.get("status") == "cancelled":
            parts.append(tr("cancelled"))
        return " · ".join(p for p in parts if p)

    def same(self, a: dict, b: dict) -> bool:
        return all(a.get(f) == b.get(f) for f in FIELDS)

    def write(self, records: list[dict], deletes: list[dict], *, mode: str) -> None:
        current = {i["key"]: i for i in agenda.list_items(include_cancelled=True)}
        with agenda._lock:
            for r in records:
                item = dict(current.get(r["key"]) or {"last_fired": None, "last_result": None, "runs": [],
                                                      "attempts": 0})
                item.update({f: r.get(f) for f in FIELDS})
                item["key"] = r["key"]
                if item.get("created_by") != "user":
                    item["user_modified"] = True     # a module must not overwrite what came from the user
                agenda._save(item)
        for d in deletes:
            if d.get("created_by") == "user" and d.get("status") != "cancelled":
                agenda.cancel(d["key"], by="import")


KEPT_FIELDS = ("kind", "title", "description", "start_at", "end_at", "all_day", "location", "attendees", "recurrence",
               "status", "nag_enabled")


class KeptHereSection(Section):
    """What the owner wrote in the calendar without a linked one."""

    def __init__(self):
        super().__init__("kept_here", "Appointments and reminders", icon="calendar",
                         help="The ones written here: those of a linked calendar come back by themselves.")

    def records(self, *, deleted: bool = False) -> list[dict]:
        rows = archive_client.list_items(source=LOCAL, limit=agenda._RAW_LIMIT)
        return [{"key": str(r["external_id"]), **{f: r.get(f) for f in KEPT_FIELDS},
                 "updated_at": r.get("updated_at") or r.get("created_at")} for r in rows if r.get("external_id")]

    def refs(self, rec: dict) -> set[str]:
        return set()

    def title(self, rec: dict) -> str:
        return str(rec.get("title") or rec["key"])

    def subtitle(self, rec: dict) -> str:
        return str(rec.get("start_at") or "")[:10 if rec.get("all_day") else 16].replace("T", " ")

    def same(self, a: dict, b: dict) -> bool:
        return all(a.get(f) == b.get(f) for f in KEPT_FIELDS)

    def write(self, records: list[dict], deletes: list[dict], *, mode: str) -> None:
        for r in records:
            if archive_client.upsert_calendar_item(
                    external_id=r["key"], source=LOCAL, **{f: r[f] for f in KEPT_FIELDS if r.get(f) is not None}) is None:
                raise archive_client.ArchiveDown("calendar items")
        for d in deletes:
            if not archive_client.delete_calendar_item_by_external(LOCAL, d["key"]):
                raise archive_client.ArchiveDown("calendar items")
