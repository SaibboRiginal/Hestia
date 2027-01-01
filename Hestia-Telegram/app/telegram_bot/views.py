"""Cards of the tools whose answer is written for the model: the same payload, told to a person.

A tool that returns its own ``display`` never comes here. The others go through the generic card (``render``), which
shows only the fields it has a word for; where that says too little, or too much, a view below picks what matters.
A view gets the payload and returns a ``display`` block (``hestia_common.display``), or ``None`` for the generic card.
"""
from __future__ import annotations

from typing import Any, Callable

from hestia_common.areas import area, module_label
from hestia_common.display import action, display, item, localized
from hestia_common.i18n import t as tr

VIEWS: dict[str, Callable[[dict], dict | None]] = {}

_STATES = {"up": ("success", "Works"), "down": ("danger", "Doesn't answer"), "degraded": ("warning", "Works badly")}
_JOB = {"proposed": ("info", "To approve"), "queued": ("info", "In the queue"), "running": ("info", "In progress"),
        "testing": ("info", "Testing"), "awaiting_review": ("warning", "To check"),
        "scheduled": ("info", "Waiting for its time"), "waiting_limit": ("info", "Waiting for its time"), "merged": ("success", "Released"),
        "done": ("success", "Done"), "deployed": ("success", "Released"), "failed": ("danger", "Failed"),
        "rejected": (None, "Rejected"), "no_changes": (None, "No changes needed"), "rolled_back": ("warning", "Taken back"),
        "pending_approval": ("warning", "To approve"), "completed": ("success", "Done"), "cancelled": (None, "Cancelled")}


def view(*names: str):
    def add(fn):
        VIEWS.update({n: fn for n in names})
        return fn
    return add


def _money(value: Any, currency: str = "EUR") -> str:
    text = localized(f"{float(value or 0):,.2f}")
    return f"{text} {'€' if currency == 'EUR' else currency}"


def _part(name: str) -> str:
    return tr(module_label(name))


def _time_left(seconds: Any) -> str:
    minutes = int(float(seconds or 0) // 60)
    return tr("{0} h {1} min", minutes // 60, minutes % 60) if minutes >= 60 else tr("{0} min", minutes)


# ── agenda and state ─────────────────────────────────────────────────────────

@view("agenda_assistant")
def _agenda_assistant(p: dict) -> dict:
    """One line per activity (the next time and how often), not one per repetition."""
    rows: dict[str, dict] = {}
    for occ in p.get("occurrences") or []:
        row = rows.setdefault(str(occ.get("item_id") or occ.get("key")), {**occ, "n": 0})
        row["n"] += int(occ.get("times") or 1)
    own = [r for r in rows.values() if r.get("created_by") == "user"]
    rest = [r for r in rows.values() if r.get("created_by") != "user"]

    def line(r: dict) -> dict:
        return item(r.get("title") or "", [r.get("start"), tr("{0} times", r["n"]) if r["n"] > 1 else "",
                                           tr("Paused") if r.get("status") == "paused" else ""])
    return display(tr("The assistant's agenda"), subtitle=tr("Next {0} days", p.get("days") or 7),
                   items=[line(r) for r in [*own, *rest][:20]], lines=[] if rows else [tr("Nothing scheduled.")],
                   actions=[action(tr("Schedule"), "agenda_assistant_add"), action(tr("Move an item"), "agenda_assistant_move")])


@view("agenda_assistant_templates", "routine_templates")
def _templates(p: dict) -> dict:
    routine = any("instruction" in t for t in p.get("templates") or [])
    return display(tr("Ready-made routines") if routine else tr("Ready-made activities"),
                   items=[item(t.get("label") or t.get("title") or "", [t.get("help") or t.get("description") or ""])
                          for t in p.get("templates") or []],
                   actions=[action(tr("Use one"), "routine_from_template" if routine else "agenda_assistant_from_template",
                                   style="primary")])


@view("agenda_standard")
def _standard(p: dict) -> dict:
    rows = p.get("activities") or []
    off = [r for r in rows if r.get("state") != "active"]
    return display(tr("The assistant's own activities"), subtitle=tr("{0} active, {1} stopped", len(rows) - len(off), len(off)),
                   items=[item(r.get("title") or "", [tr("Stopped") if r in off else "", r.get("description") or ""])
                          for r in [*off, *[r for r in rows if r not in off]][:20]],
                   actions=[action(tr("Restore one"), "agenda_standard_restore")] if any(r.get("can_restore") for r in rows) else [])


@view("coach_week", "coach_replan")
def _week(p: dict) -> dict:
    lines: list = []
    items = []
    for d in p.get("days") or []:
        for i in d.get("items") or []:
            items.append(item(i.get("title") or "", [i.get("start_at") or d.get("date"),
                                                     {"done": tr("Done"), "skipped": tr("m::Skipped")}.get(i.get("status"), "")],
                              tone={"done": "success"}.get(i.get("status"))))
    for s in p.get("states") or []:
        if s.get("ok") is False:
            lines.append(tr("{0}: I can't read it right now", s.get("label") or ""))
    if not items:
        lines.append(tr("Nothing in the plan for this week."))
    return display(tr("Plan of the week"), lines=lines, items=items[:25],
                   actions=[action(tr("Redo the plan"), "coach_replan"), action(tr("I have a commitment"), "coach_add_busy")])


@view("coach_review")
def _review(p: dict) -> dict:
    rows = [m for m in p.get("modules") or [] if m.get("done") or m.get("notes")]
    return display(tr("How last week went"),
                   items=[item(m.get("label") or "", [tr("pl::{0} done", m.get("done") or 0),
                                                      *(m.get("notes") or [])[:1]]) for m in rows],
                   lines=[] if rows else [tr("Nothing written down.")])


@view("calendar_check")
def _overlaps(p: dict) -> dict:
    rows = p.get("proposals") or []
    return display(tr("Overlaps"), items=[item(r.get("title") or r.get("summary") or "", [r.get("reason") or ""]) for r in rows],
                   lines=[tr("{0} appointments checked.", p.get("checked") or 0), "" if rows else tr("No overlap.")])


@view("special_list")
def _special(p: dict) -> dict:
    rows = p.get("items") or []
    return display(tr("Special moments"),
                   items=[item(r.get("title") or "", [r.get("next"), r.get("kind_label") or "", tr("every year") if r.get("yearly") else ""])
                          for r in rows], lines=[] if rows else [tr("No special moment saved.")],
                   actions=[action(tr("Add"), "special_add", style="primary")])


@view("special_add", "special_propose")
def _special_saved(p: dict) -> dict | None:
    row = p.get("item") if isinstance(p.get("item"), dict) else p
    return display(tr("Saved"), tone="success", items=[item(row["title"], [row.get("next") or row.get("start_at")])],
                   actions=[action(tr("Special moments"), "special_list")]) if row.get("title") else None


@view("routine_list")
def _routines(p: dict) -> dict:
    rows = p.get("items") or []
    return display(tr("Routine"), items=[item(r.get("title") or "", [r.get("next") or "", tr("Paused") if r.get("status") == "paused" else ""])
                                         for r in rows], lines=[] if rows else [tr("No routine yet.")],
                   actions=[action(tr("From a ready-made one"), "routine_from_template", style="primary"),
                            action(tr("New routine"), "routine_create")])


@view("agenda_assistant_add", "agenda_assistant_move", "agenda_assistant_move_occurrence", "agenda_assistant_from_template",
      "agenda_assistant_link", "agenda_assistant_skip", "agenda_assistant_restore", "agenda_assistant_cancel",
      "agenda_assistant_run", "agenda_standard_restore", "routine_create", "routine_from_template", "routine_run", "coach_move",
      "coach_skip", "coach_add_busy", "special_remove", "create_event", "calendar_update_event", "calendar_delete_event")
def _agenda_done(p: dict) -> dict | None:
    row = next((p[k] for k in ("item", "event", "occurrence") if isinstance(p.get(k), dict)), p)
    title = row.get("title") or row.get("summary")
    return display(tr("Done"), tone="success", items=[item(str(title), [row.get("start") or row.get("start_at") or ""])] if title else [],
                   actions=[action(tr("Agenda"), "agenda")])


@view("presence_status", "presence_set", "presence_clear", "presence_dnd_on", "presence_dnd_off")
def _presence(p: dict) -> dict | None:
    if not p.get("label"):
        return None
    quiet = p.get("base") == "dnd"
    return display(p["label"], tone=p.get("tone") if p.get("tone") in ("success", "warning", "danger") else None,
                   lines=[p.get("help") or "", (p.get("effects") or {}).get("chat.notice") or ""],
                   footer=tr("Since {0}", p["since"]) if p.get("since") else "",
                   actions=[action(tr("Stop «do not disturb»"), "presence_dnd_off", style="primary") if quiet
                            else action(tr("Do not disturb"), "presence_dnd_on"), action(tr("alt::State history"), "presence_history")])


@view("presence_history")
def _presence_history(p: dict) -> dict:
    return display(tr("State history"), items=[item(r.get("label") or "", [r.get("at")]) for r in p.get("items") or []])


# ── health, repairs, development ─────────────────────────────────────────────

@view("system_status")
def _health(p: dict) -> dict:
    rows = p.get("services") if isinstance(p.get("services"), dict) else {}
    bad = [(n, s) for n, s in rows.items() if s.get("status") != "up"]
    return display(tr("How the system is"), tone="warning" if bad else "success",
                   lines=[tr("{0} parts work.", len(rows) - len(bad)), "" if bad else tr("Everything is fine.")],
                   items=[item(_part(n), [tr(_STATES.get(s.get("status"), (None, "Doesn't answer"))[1])], tone="danger") for n, s in bad],
                   actions=[action(tr("What happened"), "system_incidents"), action(tr("Repairs"), "hephaestus_tasks")])


@view("system_incidents")
def _incidents(p: dict) -> dict:
    now, past = p.get("open") or [], p.get("recent") or []
    from datetime import datetime, timezone

    def when(r: dict) -> str:
        return datetime.fromtimestamp(float(r.get("opened_at") or 0), timezone.utc).isoformat()
    return display(tr("What happened"), items=[
        *[item(_part(r.get("service")), [tr("still stopped"), when(r)], tone="danger") for r in now],
        *[item(_part(r.get("service")), [when(r), tr("back after {0}", _time_left(r.get("duration_seconds")))], tone="success")
          for r in past if r not in now]][:15], lines=[] if now or past else [tr("Nothing stopped lately.")])


@view("system_performance")
def _speed(p: dict) -> dict:
    rows = [(n, s) for n, s in (p.get("services") or {}).items() if isinstance(s, dict) and s.get("status") == "up"]
    slow = sorted(rows, key=lambda x: -(x[1].get("ms") or 0))[:5]
    memory = sum(s.get("mem_mb") or 0 for _, s in rows)
    return display(tr("How fast it is"), lines=[tr("Memory in use: {0} GB", localized(f"{memory / 1024:.1f}")), tr("The slowest to answer:")],
                   items=[item(_part(n), [f"{s.get('ms') or 0} ms"]) for n, s in slow], footer=tr("Measured {0}", p.get("at") or ""))


@view("hephaestus_tasks")
def _repairs(p: dict) -> dict:
    rows = p.get("tasks") or []
    return display(tr("Repairs"), items=[
        item(t.get("label") or _part(t.get("service")), [tr(_JOB.get(t.get("state"), (None, "In progress"))[1]), t.get("created_at")],
             tone=_JOB.get(t.get("state"), (None, ""))[0]) for t in rows[:15]], lines=[] if rows else [tr("No repair.")],
        actions=[action(tr("Approve one"), "hephaestus_approve", style="primary")] if any(t.get("state") == "pending_approval" for t in rows) else [])


@view("hephaestus_status")
def _repairs_state(p: dict) -> dict:
    return display(tr("Repairs"), lines=[tr("I ask you before repairing anything.") if not p.get("production_execution_allowed")
                                         else tr("I repair by myself when it is safe.")],
                   actions=[action(tr("Repairs"), "hephaestus_tasks")])


@view("hephaestus_approve", "hephaestus_remediate", "hephaestus_rollback")
def _repair_done(p: dict) -> dict | None:
    t = p.get("task") if isinstance(p.get("task"), dict) else p
    return display(tr("Repair"), tone=_JOB.get(t.get("state"), (None, ""))[0],
                   items=[item(t.get("label") or _part(t.get("service")), [tr(_JOB.get(t.get("state"), (None, "In progress"))[1])])],
                   actions=[action(tr("Repairs"), "hephaestus_tasks")]) if t.get("service") else None


def _job(t: dict) -> dict:
    tone, word = _JOB.get(str(t.get("state") or ""), (None, "In progress"))
    return item(str(t.get("title") or t.get("request") or "")[:120], [tr(word)], tone=tone)


@view("forge_status")
def _forge(p: dict) -> dict:
    queue = p.get("queue") or []
    lines = [tr("Development is paused.") if p.get("paused") else tr("Development is on.") if p.get("enabled") else tr("Development is off.")]
    if not any((e or {}).get("available") for e in (p.get("engines") or {}).values()):
        lines.append(tr("No engine is ready to write code."))
    return display(tr("Development"), tone="warning" if p.get("paused") else "success", lines=lines,
                   items=[_job(t) for t in queue[:8] if isinstance(t, dict)],
                   actions=[action(tr("Jobs"), "forge_tasks"),
                            action(tr("Resume") if p.get("paused") else tr("Pause"), "forge_pause", {"paused": not p.get("paused")})])


@view("forge_task", "forge_approve", "forge_reject", "forge_develop", "forge_task_note", "forge_rollback", "forge_submit_branch")
def _forge_job(p: dict) -> dict | None:
    t = p.get("task") if isinstance(p.get("task"), dict) else p
    if not t.get("id"):
        return None
    tone, word = _JOB.get(str(t.get("state") or ""), (None, "In progress"))
    tid = {"task_id": t["id"]}
    acts = []
    if t.get("state") in ("proposed", "awaiting_review"):
        acts = [action(tr("Approve"), "forge_approve", tid, style="success"), action(tr("Reject"), "forge_reject", tid, style="danger")]
    acts.append(action(tr("Differences"), "forge_task_diff", tid))
    return display(str(t.get("title") or t.get("request") or "")[:120], tone=tone, subtitle=tr(word),
                   lines=[str(t.get("summary") or "")[:600] if t.get("summary") != t.get("error") else ""],
                   footer=tr("Updated {0}", t["updated_at"]) if t.get("updated_at") else "", actions=acts)


@view("forge_task_diff")
def _forge_diff(p: dict) -> dict:
    raw = str(p.get("raw") or p.get("diff") or "").strip()
    return display(tr("Differences"), lines=[raw[:3000]] if raw else [tr("No change yet.")])


@view("forge_pause")
def _forge_pause(p: dict) -> dict:
    return display(tr("Development is paused.") if p.get("paused") else tr("Development is on."), tone="success",
                   actions=[action(tr("Development"), "forge_status")])


@view("forge_settings", "forge_set_claude_schedule")
def _forge_settings(p: dict) -> dict:
    b = p.get("claude_budget") if isinstance(p.get("claude_budget"), dict) else p
    plan = b.get("schedule") or {}
    return display(tr("When Claude can work"), lines=[
        tr("Now it can work.") if b.get("allowed") else tr("Now it waits: {0}", b.get("reason") or ""),
        tr("Night hours: {0}", plan["night"]) if plan.get("night") else "",
        tr("At most {0} jobs a night", plan["night_max_tasks"]) if plan.get("night_max_tasks") else ""],
        footer=tr("Next reset: {0}", b["next_reset"]) if b.get("next_reset") else "",
        actions=[action(tr("Change"), "forge_set_claude_schedule")])


@view("updates_status")
def _updates(p: dict) -> dict:
    new = p.get("available") or {}
    lines = [tr("Installed: {0}", (p.get("installed") or {}).get("label") or "—"),
             tr("New version: {0}", new["label"]) if new.get("label") else tr("You have the latest version."),
             str(p.get("blocked") or "")]
    return display(tr("Updates"), lines=[*lines, *[f"– {n}" for n in (new.get("notes") or [])[:6]]],
                   actions=[action(tr("Install"), "updates_install", style="primary")] if new.get("label") and not p.get("blocked") else [])


@view("machines_list")
def _machines(p: dict) -> dict:
    rows = p.get("nodes") or []
    return display(tr("Computers"), items=[item(n.get("name") or n.get("address") or "", [tr("On") if n.get("online") else tr("Off")])
                                          for n in rows], lines=[] if rows else [tr("Everything runs on this computer.")],
                   actions=[action(tr("Link another one"), "machines_code", style="primary")])


@view("machines_code")
def _machine_code(p: dict) -> dict | None:
    return display(tr("Code to link a computer"), lines=[str(p["code"]), tr("On that computer open the page /link of the site and write it there."),
                                                       tr("It is valid for {0}.", _time_left(p.get("expires_in")))]) \
        if p.get("code") else None


@view("away_status", "away_enable")
def _away(p: dict) -> dict:
    on = bool(p.get("on"))
    ready = str(p.get("url") or "")
    return display(tr("From outside home"), tone="success" if ready else None, lines=[
        ready or str(p.get("detail") or "") or (tr("It is starting: ask me again in a minute.") if on else tr("Off: the site is reachable only at home."))],
        actions=[action(tr("alt::Turn it off") if on else tr("alt::Turn it on"), "away_enable", {"on": not on})])


@view("voice_downloads", "models_downloads")
def _downloads(p: dict) -> dict:
    rows = p.get("downloads") or []
    return display(tr("Downloads"), items=[item(d.get("label") or d.get("title") or d.get("what") or "", [
        f"{round(100 * (d.get('done') or 0) / d['size'])}%" if d.get("size") else "", str(d.get("error") or "")[:80]]) for d in rows],
        lines=[] if rows else [tr("Nothing is downloading.")])


@view("oracle.context_stats")
def _context(p: dict) -> dict:
    return display(tr("How full the chat is"), lines=[tr("{0}% of what I can keep in mind", round(p.get("context_used_pct") or 0))],
                   items=[item(b.get("label") or "", [tr("{0} tokens", b.get("tokens") or 0)]) for b in p.get("breakdown") or []],
                   actions=[action(tr("Compact the chat"), "oracle.compact")] if p.get("compaction_available") else [])


@view("oracle.session_info")
def _models(p: dict) -> dict:
    models = (p.get("oracle") or {}).get("models") or {}
    names = {"generic": tr("To talk"), "reasoning": tr("To reason"), "code": tr("To write code")}
    return display(tr("Models in use"), items=[item(names[k], [str(v)]) for k, v in models.items() if k in names])


# ── accounts, voice, settings ────────────────────────────────────────────────

@view("gateway_auth_status", "gateway_auth_verify")
def _accounts(p: dict) -> dict:
    rows = [r for r in p.get("providers") or [] if isinstance(r, dict)]
    return display(tr("Linked accounts"), items=[item(str(r.get("label") or r.get("provider") or "").capitalize(), [r.get("email") or ""],
                                                      tone="success") for r in rows],
                   lines=[] if rows else [tr("No account linked yet: link Google or Outlook from the Connections page of the site.")])


@view("garmin_status")
def _garmin(p: dict) -> dict:
    return display("Garmin", tone="success" if p.get("connected") else None,
                   lines=[tr("Linked.") if p.get("connected") else tr("Not linked: link it from the Connections page of the site.")],
                   actions=[action(tr("Read Garmin now"), "garmin_sync")] if p.get("connected") else [])


@view("phone_status")
def _phone(p: dict) -> dict:
    last = p.get("last") or {}
    return display(tr("Phone"), lines=[tr("Linked.") if p.get("configured") else tr("Not linked: link it from the Connections page of the site.")],
                   footer=tr("Last seen {0}", last["at"]) if last.get("at") else "")


@view("voiceprint")
def _voiceprint(p: dict) -> dict:
    return display(tr("Your voice"), lines=[tr("I recognise you by your voice.") if p.get("enrolled")
                                            else tr("I don't know your voice yet: record it once and I will answer only you.")],
                   actions=[action(tr("Record it again") if p.get("enrolled") else tr("Record it"), "voiceprint_record", style="primary")])


@view("email_subscriptions")
def _mail_rules(p: dict) -> dict:
    return display(tr("Mail I read for you"), items=[item(s.get("title") or "", [s.get("description") or ""]) for s in p.get("subscriptions") or []])


@view("settings_get")
def _setting(p: dict) -> dict | None:
    if not p.get("key"):
        return None
    names = {str(o.get("value")): o.get("label") for o in p.get("options") or [] if isinstance(o, dict)}
    value = p.get("value")
    shown = names.get(str(value)) or (tr("Yes") if value is True else tr("No") if value is False else str(value if value not in (None, "") else "—"))
    unit = tr(str(p.get("unit") or ""))
    return display(p.get("label") or p["key"], lines=[tr("Now: {0}", f"{shown} {unit}".strip()), p.get("help") or ""],
                   actions=[action(tr("Change"), "settings_propose", {"key": p["key"]}, style="primary")])


@view("settings_search")
def _settings(p: dict) -> dict:
    rows = p.get("settings") or []
    return display(tr("Settings"), items=[item(s.get("label") or "", [(s.get("help") or "")[:90]]) for s in rows],
                   lines=[] if rows else [tr("I found no setting with these words.")],
                   actions=[action(s.get("label") or "", "settings_get", {"key": s.get("key")}) for s in rows[:8]])


@view("settings_proposals")
def _proposals(p: dict) -> dict:
    rows = p.get("proposals") or []
    return display(tr("Proposed changes"), items=[item(r.get("label") or "", [r.get("reason") or ""]) for r in rows],
                   lines=[] if rows else [tr("No change waiting for you.")])


# ── life ─────────────────────────────────────────────────────────────────────

@view("notifications_active", "notification_disable", "notification_enable", "calendar_subscribe", "calendar_unsubscribe",
      "system_subscribe", "system_unsubscribe")
def _alerts(p: Any) -> dict:
    rows = p if isinstance(p, list) else [p]
    return display(tr("Automatic alerts"), items=[item(alert_name(r), alert_when(r), tone="success" if r.get("is_active", True) else None)
                                                  for r in rows if isinstance(r, dict)],
                   lines=[] if rows else [tr("No automatic alert.")],
                   actions=[action(tr("New alert"), "new_alert", style="primary")])


_ALERTS = {("real_estate", "entity.upserted"): "New houses", ("system", "service.action_required"): "Something of mine needs you",
           ("system", "service.health"): "A part stops or comes back", ("calendar", "calendar.reminder"): "Appointments about to start"}


def alert_name(row: dict) -> str:
    known = _ALERTS.get((str(row.get("domain")), str(row.get("event_type"))))
    return tr(known) if known else tr(area(str(row.get("domain") or "")).get("label") or "Other")


def alert_when(row: dict) -> list[str]:
    f = row.get("filters") if isinstance(row.get("filters"), dict) else {}
    words = {"max_price": tr("up to {0}"), "min_price": tr("from {0}"), "city": "{0}", "min_rooms": tr("at least {0} rooms"),
             "max_rooms": tr("at most {0} rooms"), "min_surface": tr("at least {0} m²"), "zone": "{0}", "rooms": tr("{0} rooms")}
    out = []
    for key, value in f.items():
        if key in words and value not in (None, ""):
            shown = _money(value).replace(",00", "") if "price" in key else ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            out.append(words[key].format(shown))
    if row.get("is_active") is False:
        out.append(tr("Off"))
    return out


@view("selfcare_shopping")
def _shopping(p: dict) -> dict:
    names = {"restock": tr("Running out"), "repurchase": tr("To buy again"), "wishlist": tr("Wishes")}
    items = [item(r.get("name") or "", [names[k]]) for k in names for r in p.get(k) or [] if isinstance(r, dict)]
    return display(tr("Shopping list"), items=items, lines=[] if items else [tr("Nothing to buy.")])


@view("selfcare_stats")
def _care_stats(p: dict) -> dict:
    w = p.get("week") or {}
    return display(tr("Self care, how it goes"), lines=[tr("Goals reached this week: {0} of {1}", w.get("goals_met") or 0, w.get("goals") or 0)],
                   items=[item(r.get("name") or "", [r.get("cadence") or "", tr("Once") if r.get("total") == 1 else tr("{0} times", r.get("total") or 0)]) for r in p.get("routines") or []])


@view("selfcare_summary")
def _care(p: dict) -> dict:
    return display(tr("Self care"), tone="warning" if p.get("alerts") else "",
                   lines=[*(p.get("alerts") or []), *[_first_up(x) for x in str(p.get("text") or "").split(" · ")]],
                   actions=[action(tr("Today"), "selfcare_today", style="primary"), action(tr("Products"), "selfcare_products"),
                            action(tr("Statistics"), "selfcare_stats")])


def _first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


@view("fitness_activities")
def _outdoor(p: dict) -> dict:
    plans, done = p.get("intentions") or [], p.get("done") or []
    return display(tr("Activities of the week"),
                   items=[*[item(i.get("label") or "", [f"{i.get('done') or 0}/{i.get('times') or 1}", i.get("hint") or ""]) for i in plans],
                          *[item(d.get("label") or "", [d.get("date"), tr("{0} min", d["minutes"]) if d.get("minutes") else "",
                                                        localized(f"{d['km']:g} km") if d.get("km") else ""], tone="success") for d in done]],
                   lines=[] if plans or done else [tr("Nothing planned.")],
                   actions=[action(tr("I did one"), "fitness_log_activity", style="primary"), action(tr("Plan one"), "fitness_plan_activity")])


@view("fitness_plan_activity")
def _outdoor_plan(p: dict) -> dict:
    slots = p.get("slots") or []
    times = p.get("times") or 1
    actions = [action(tr("Put in the calendar"), "fitness_confirm_activity", {"plan_id": p.get("plan_id")}, style="primary")] if slots else []
    return display(str(p.get("kind") or tr("Activities of the week")),
                   subtitle=" · ".join(x for x in (tr("{0} times", times) if times > 1 else tr("Once"), str(p.get("place") or "")) if x),
                   items=[item(s.get("when") or "", [s.get("why") or ""]) for s in slots],
                   lines=[p["hint"]] if p.get("hint") else [] if slots else [tr("No good moment found this week.")],
                   actions=[*actions, action(tr("Activities of the week"), "fitness_activities")])


@view("fitness_adapt_today")
def _adapted(p: dict) -> dict:
    before, after = p.get("minutes_before"), p.get("minutes_after")
    trace = p.get("trace")
    lines = [str(t) for t in trace] if isinstance(trace, list) else [str(trace)] if trace else []
    if before and after and before != after:
        lines.append(tr("From {0} to {1} minutes", before, after))
    return display(tr(p.get("name") or "Training"), lines=[*lines, *[str(w) for w in p.get("warnings") or []]][:8],
                   actions=[action(tr("Use it today"), "fitness_apply_adaptation", {"adaptation_id": p.get("adaptation_id")}, style="primary")]
                   if p.get("adaptation_id") else [])


@view("fitness_history")
def _workouts(p: dict) -> dict:
    rows = p.get("sessions") or []
    return display(tr("Workouts done"), items=[item(tr(s.get("name") or ""), [s.get("started_at"), tr("{0} min", s["duration_min"]) if s.get("duration_min") else "",
                                                                          tr("{0} sets", s["sets"]) if s.get("sets") else ""]) for s in rows],
                   lines=[] if rows else [tr("No workout yet.")])


@view("fitness_exercise_stats")
def _exercise(p: dict) -> dict:
    r = p.get("records") or {}
    best = {"heaviest": tr("Heaviest weight"), "best_e1rm": tr("Estimated maximum"), "most_reps": tr("Most repetitions")}

    def value(v: Any) -> str:
        v = v.get("value") if isinstance(v, dict) else v
        return localized(f"{v:g}") if isinstance(v, (int, float)) else str(v or "")
    items = [item(name, [value(r[k])]) for k, name in best.items() if r.get(k)]
    return display(str(p.get("exercise") or tr("Exercise")), items=items, lines=[] if items else [tr("No sets logged for this exercise yet.")])


@view("fitness_finish_session")
def _finished(p: dict) -> dict:
    s = p.get("summary") if isinstance(p.get("summary"), dict) else p
    records = p.get("records") or s.get("records") or []
    return display(tr("Workout finished"), tone="success", items=[item(f"{r.get('exercise') or ''}".strip() or str(r.get("label") or ""), [
        str(r.get("label") or "") if r.get("exercise") else "", localized(str(r.get("value") or ""))]) for r in records if isinstance(r, dict)][:8],
        lines=[tr("New records:")] if records else [], actions=[action(tr("Workouts done"), "fitness_history")])


@view("finance_budget", "finance_set_budget")
def _budget(p: dict) -> dict | None:
    if "categories" not in p:
        return None
    cur = p.get("currency") or "EUR"
    lines = [tr("Spent {0} of {1}", _money(p.get("spent"), cur), _money(p["total"], cur)) if p.get("total")
             else tr("Spent {0}, no budget set", _money(p.get("spent"), cur))]
    return display(tr("Budget · {0}", p.get("month") or ""), lines=lines, items=[_figures(c) for c in p.get("categories") or []],
                   actions=[action(tr("Set the budget"), "finance_set_budget", style="primary")])


@view("finance_stats")
def _spending(p: dict) -> dict:
    return display(tr("Spending over time"), lines=[tr("On average {0} a month", _money(p.get("avg_spent"), p.get("currency") or "EUR"))],
                   items=[_figures(c) for c in [*(p.get("months") or []), *(p.get("categories") or [])]])


def _figures(text: Any) -> dict:
    """«Bars: 12.50» → «Bars: 12,50» (the module's compact line for the model)."""
    import re
    return item(re.sub(r"(\d)\.(\d{2})\b", r"\1,\2", str(text)), [])


@view("finance_categories")
def _categories(p: dict) -> dict:
    return display(tr("Categories"), items=[item(str(c).split("=", 1)[-1].rsplit("(", 1)[0].strip(), []) for c in p.get("items") or []])


@view("wardrobe_stats")
def _clothes(p: dict) -> dict:
    t = p.get("totals") or {}
    return display(tr("Your wardrobe in numbers"), lines=[
        tr("{0} garments, {1} shoes, {2} accessories, {3} outfits", *(t.get(k) or 0 for k in ("garments", "shoes", "accessories", "outfits")))],
        items=[item(s.get("label") or "", [str(s.get("count") or 0)]) for s in p.get("by_season") or [] if s.get("count")])


@view("deadlines_add", "deadlines_update", "deadlines_done", "deadlines_snooze")
def _deadline_saved(p: dict) -> dict | None:
    return display(tr("Saved"), tone="success", items=[item(p["title"], [p.get("due"), p.get("next_due") or ""])] if p.get("title") else [],
                   actions=[action(tr("Deadlines"), "deadlines_list")]) if p.get("saved") or p.get("done") else None


@view("webui_dashboards")
def _pages(p: dict) -> dict:
    rows = ((p.get("value") or {}).get("dashboards") if isinstance(p.get("value"), dict) else None) or []
    return display(tr("Your pages of the site"), items=[item(d.get("title") or "", []) for d in rows],
                   lines=[] if rows else [tr("You have not made any page yet.")])


@view("sync_calendar", "chronos_reconcile", "iris_reconcile", "scout_reconcile", "archive_reconcile")
def _maintenance(p: dict) -> dict:
    n = p.get("mutation_count") or p.get("total_archived") or 0
    return display(tr("alt::Checked"), tone="success", lines=[tr("{0} things put right.", n) if n else tr("Everything was already right.")])
