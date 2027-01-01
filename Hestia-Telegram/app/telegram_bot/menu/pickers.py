"""What each value of an action is chosen from: data only, read by ``inputs`` and ``actions``.

The tools' schemas are written for the model («deadline: id or part of the title»). A person never types a code: a
value that names something of theirs is picked from the live list (``LISTS``), a value with a few words of its own is
picked from them (``CHOICES``), one that only matters to machines is never asked (``HIDDEN``). Keys are
``<tool>.<argument>`` first, then ``<service>:<argument>`` (every tool of that service).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from hestia_common.areas import module_label
from hestia_common.i18n import t as tr


@dataclass(frozen=True)
class Source:
    """A live list: a tool (``tool``) or a module's read route (``service`` + ``path``)."""
    value: tuple[str, ...] = ("id",)            # first filled one is the value sent
    label: tuple[str, ...] = ("title", "name")  # the filled ones, joined (first two)
    tool: str = ""
    args: dict = field(default_factory=dict)
    service: str = ""
    path: str = ""
    at: str = "items"                           # dotted place of the rows ("" = the payload); a dict = {value: label}
    where: dict = field(default_factory=dict)   # row field → allowed values
    having: str = ""                            # only the rows with this field filled
    fill: dict = field(default_factory=dict)    # other argument → row field, set with the choice
    words: str = ""                             # rows that are plain values: the catalog tag of their names
    typed: bool = False                         # the owner may also write it (free words, not a code)
    alert: bool = False                         # rows are automatic alerts: named like in their list
    part: bool = False                          # the label is a module's id: shown with its people name
    other_than: str = ""                        # an argument already chosen that can't be chosen again here
    search: str = ""                            # the tool's argument that filters: the owner writes words, picks a result


_AGENDA = Source(service="chronos", path="api/agenda/items", value=("key", "id"), typed=True,
                 where={"status": ("confirmed", "paused")})
_COACH = Source(tool="coach_week", at="days.*.items", value=("key", "id"), label=("title", "start_at"))
_EVENT = Source(tool="agenda", args={"days": 30}, where={"kind": ("event",)}, value=("external_id",),
                label=("title", "start_at"), fill={"provider": "source"})
_SERVICES = Source(service="themis", path="api/settings/modules", at="modules", value=("module",), label=("part",), part=True)
_FORGE = Source(service="hephaestus", path="api/hephaestus/forge/tasks", at="tasks", value=("task_id", "id"),
                label=("title", "request"))
_REPAIRS = Source(tool="hephaestus_tasks", at="tasks", value=("task_id",), label=("label",))
_DEVICES = Source(tool="home_devices", value=("entity_id", "id", "name"), label=("name",), typed=True)
_CHARACTER = Source(tool="look_characters", label=("name",))
_FAVORITES = Source(service="lares", path="api/home/favorites", label=("label", "name"))
_PEOPLE = Source(tool="people_list", label=("name",), typed=True)
_PRODUCT = Source(tool="selfcare_products", label=("name",), typed=True)
_ROUTINE = Source(service="hygieia", path="api/selfcare/routines", label=("name",), typed=True)
_DEADLINE = Source(tool="deadlines_list", label=("title", "due"), typed=True)
_SUPPLEMENT = Source(tool="food_supplements", label=("name", "dose"), typed=True)
_TEMPLATE = Source(tool="fitness_templates", label=("name",), typed=True)
_PIECE = Source(tool="wardrobe_search", args={"limit": 60}, label=("name",), typed=True)
_OUTFIT = Source(tool="wardrobe_outfits", label=("name",), typed=True)
_TRANSACTION = Source(tool="finance_search", args={"limit": 30}, label=("merchant", "amount", "date"))
_DATASET = Source(tool="metis_dataset_status", at="datasets", value=("name",), label=("name",), typed=True)
_PLAN = Source(tool="fitness_activities", at="intentions", value=("plan_id", "id"), label=("label", "kind"))

_ALERT = Source(service="archive", path="api/subscriptions/active", at="", value=("subscription_id",), label=("what",), alert=True)
_CLEANUP = Source(tool="memory_proposals", label=("why",))
_SETTING = Source(tool="settings_search", args={"limit": 48}, at="settings", value=("key",), label=("label",), search="query")


def _meta(service: str, path: str, at: str, value: str = "value", label: str = "label", **kw) -> Source:
    return Source(service=service, path=path, at=at, value=(value,), label=(label,), **kw)


_CARE = ("hygieia", "api/selfcare/meta")
_CLOTHES = ("wardrobe", "api/wardrobe/meta")
_BODY = ("hercules", "api/hercules/meta")

LISTS: dict[str, Source] = {
    # agenda
    "agenda_assistant_run.ref": replace(_AGENDA, having="action"), "chronos:ref": _AGENDA, "chronos:parent": replace(_AGENDA, other_than="ref"), "coach_move.ref": _COACH, "coach_skip.ref": _COACH,
    "calendar_delete_event.event_id": _EVENT, "calendar_update_event.event_id": _EVENT,
    "special_remove.key": Source(tool="special_list", value=("key",), label=("title", "next")),
    "planned_change.key": Source(tool="planned_list", value=("key",), label=("text",)),
    "routine_run.key": Source(tool="routine_list", value=("key", "id")),
    "routine_from_template.template_id": Source(tool="routine_templates", at="templates", label=("label",)),
    "agenda_assistant_from_template.template_id": Source(tool="agenda_assistant_templates", at="templates",
                                                         label=("label",), fill={"owner": "owner"}),
    "agenda_assistant_from_template.values.service": _SERVICES,
    "agenda_standard_restore.key": Source(tool="agenda_standard", at="activities", value=("key",), label=("title",)),
    "presence_set.state": Source(service="chronos", path="api/presence/states", at="states.*", value=("key",),
                                 label=("label",), where={"kind": ("base",)}),
    "chronos:person": _PEOPLE,
    # life
    "kairos:deadline": _DEADLINE, "hera:person": _PEOPLE,
    "demeter:meal": Source(tool="food_meals", label=("text", "date")), "demeter:supplement": _SUPPLEMENT,
    "food_supplement.supplement": _SUPPLEMENT,
    "mood_log.labels": _meta("psyche", "api/mood/options", "labels", words="mood::", typed=True),
    "mood_log.causes": _meta("psyche", "api/mood/options", "causes", words="cause::", typed=True),
    # self care
    "hygieia:product": _PRODUCT, "hygieia:routine": _ROUTINE, "hygieia:plan_with": _ROUTINE,
    "hygieia:area": _meta(*_CARE, "areas"), "hygieia:areas": _meta(*_CARE, "areas"),
    "hygieia:category": _meta(*_CARE, "categories"), "hygieia:active": _meta(*_CARE, "actives"),
    "hygieia:actives": _meta(*_CARE, "actives"), "hygieia:tags": _meta(*_CARE, "tags"),
    "selfcare_products.status": _meta(*_CARE, "statuses"), "selfcare_product_add.status": _meta(*_CARE, "statuses"),
    "selfcare_product_update.status": _meta(*_CARE, "statuses"), "hygieia:level": _meta(*_CARE, "levels"),
    "hygieia:verdict": _meta(*_CARE, "verdicts"), "hygieia:slot": _meta(*_CARE, "slots"),
    "hygieia:cadence_mode": _meta(*_CARE, "cadence_modes"),
    # training
    "hercules:template": _TEMPLATE, "hercules:plan_id": _PLAN,
    "hercules:exercise": Source(tool="fitness_search_exercises", label=("name",), typed=True),
    "hercules:muscle": _meta(*_BODY, "muscles"), "hercules:soreness": _meta(*_BODY, "muscles"),
    "hercules:pain_areas": _meta(*_BODY, "joints"),
    # clothes
    "wardrobe:piece": _PIECE, "wardrobe:pieces": _PIECE, "wardrobe:outfit": _OUTFIT,
    "wardrobe:category": _meta(*_CLOTHES, "vocabularies.category", "key"),
    "wardrobe:colors": _meta(*_CLOTHES, "vocabularies.color", "key"),
    "wardrobe:color": _meta(*_CLOTHES, "vocabularies.color", "key"),
    "wardrobe:occasion": _meta(*_CLOTHES, "vocabularies.occasion", "key", typed=True),
    "wardrobe:occasions": _meta(*_CLOTHES, "vocabularies.occasion", "key", typed=True),
    "wardrobe:styles": _meta(*_CLOTHES, "vocabularies.style", "key", typed=True),
    "wardrobe:location": _meta(*_CLOTHES, "vocabularies.location", "key", typed=True),
    "wardrobe:season": _meta(*_CLOTHES, "seasons"), "wardrobe:seasons": _meta(*_CLOTHES, "seasons"),
    "wardrobe:kind": _meta(*_CLOTHES, "kinds"), "wardrobe:status": _meta(*_CLOTHES, "statuses"),
    # money
    "plutus:category": _meta("plutus", "api/finance/meta", "categories", "id"),
    "finance_update.id": _TRANSACTION, "finance_delete.id": _TRANSACTION,
    # home
    "lares:device": _DEVICES, "lares:favorite": _FAVORITES,
    "lares:scene": Source(tool="home_devices", args={"domain": "scene"}, value=("entity_id", "id", "name"),
                          label=("name",), typed=True),
    # documents, mail, chat
    "calliope:document": Source(tool="document_created_list"),
    "document_pin.document_id": Source(service="archive", path="api/documents", at="", value=("document_id",),
                                       label=("filename", "title", "name")),
    "document_created_delete.document_id": Source(service="archive", path="api/documents", at="", value=("document_id",),
                                                  label=("filename", "title", "name")),
    "email_answer.id": Source(tool="email_waiting", at="waiting", label=("who", "subject")),
    "email_done.id": Source(tool="email_waiting", at="waiting", label=("who", "subject")),
    "scout_mark.house": Source(service="scout", path="api/ui/listings", args={"limit": 60}, label=("title", "address")),
    "email_thread.id": Source(tool="email_search", at="messages", value=("thread_id", "id"), label=("subject", "from")),
    # memory
    "memory_learning_undo.entry_id": Source(tool="memory_learning", label=("fact", "at"), where={"undone": ("",)}),
    "notification_disable.subscription_id": _ALERT, "notification_enable.subscription_id": replace(_ALERT, args={"state": "off"}),
    "athena_commitment_resolve.brief_id": Source(tool="athena_commitments", at="commitments", value=("brief_id",)),
    "memory_proposal_apply.pid": _CLEANUP, "memory_proposal_dismiss.pid": _CLEANUP,
    # development and system
    "forge_approve.task_id": replace(_FORGE, where={"state": ("proposed", "awaiting_review")}),
    "forge_reject.task_id": replace(_FORGE, where={"state": ("proposed", "scheduled", "waiting_limit", "awaiting_review", "failed",
                                                             "no_changes")}),
    "forge_rollback.task_id": replace(_FORGE, where={"state": ("merged", "deployed")}),
    "forge_submit_branch.task_id": replace(_FORGE, where={"state": ("proposed", "scheduled", "failed", "no_changes",
                                                                    "awaiting_review")}),
    "forge_dossier.name": Source(service="hephaestus", path="api/hephaestus/repo/dossiers", at="dossiers", value=("name",),
                                 label=("name",)),
    "hephaestus:task_id": _FORGE, "hephaestus_approve.task_id": _REPAIRS, "hephaestus_rollback.task_id": _REPAIRS,
    "machines_unlink.id": Source(tool="machines_list", at="nodes", value=("id", "node_id", "name"), label=("name", "address")),
    "hephaestus:service": _SERVICES, "hephaestus:services": _SERVICES, "argus:service": _SERVICES,
    "metis:dataset_name": _DATASET, "metis:name": _DATASET,
    "metis_review_decide.trace_id": Source(tool="metis_review", value=("trace_id", "id"), label=("question", "prompt")),
    "voice_word_remove.word": Source(tool="voice_dictionary", value=("word",), label=("word",), typed=True),
    "gateway_auth_poll.provider": Source(tool="gateway_auth_status", at="providers", value=("provider", "id"),
                                         label=("label", "provider")),
    "settings_undo.key": Source(service="themis", path="api/settings/history", value=("key",), label=("label",),
                                where={"proposable": (True,)}),
    "settings_get.key": _SETTING, "settings_propose.key": _SETTING,
    "look_choice.assistant": replace(_CHARACTER, where={"role": ("assistant",)}),
    "look_choice.pet": replace(_CHARACTER, where={"role": ("pet",)}),
    "aphrodite:character": _CHARACTER, "look_delete.character": replace(_CHARACTER, where={"builtin": (False,)}),
    "look_generate.profile": Source(service="aphrodite", path="api/appearance/profiles", label=("name",)),
    "image_status.job": Source(service="apollo", path="api/images/jobs", at="jobs", value=("id", "job"), label=("prompt",)),
}

CHOICES: dict[str, list[tuple[str, str]]] = {
    "agenda_assistant_add.type": [("event", "Event"), ("task", "alt::Task"), ("job", "Job of the assistant"), ("window", "Time window")],
    "agenda_assistant_move.status": [("confirmed", "Active"), ("paused", "Paused")],
    "chronos:recurrence": [("FREQ=DAILY", "Every day"), ("FREQ=WEEKLY", "Every week"),
                           ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "Weekdays"), ("FREQ=MONTHLY", "Every month"),
                           ("FREQ=YEARLY", "Every year")],
    "agenda.kind": [("event", "Event"), ("task", "alt::Task"), ("reminder", "Reminder")],
    "agenda.source": [("google", "Google"), ("outlook", "Outlook"), ("hestia", "{assistant}")],
    "chronos:provider": [("google", "Google"), ("outlook", "Outlook")],
    **{f"calendar_{x}_event.provider": [("local", "{assistant}"), ("google", "Google"), ("outlook", "Outlook")]
       for x in ("update", "delete")},
    "deadlines_list.status": [("open", "f.pl::Open"), ("done", "f.pl::Done"), ("all", "All")],
    "deadlines_add.recurrence": [("none", "Never"), ("monthly", "Every month"), ("bimonthly", "Every 2 months"),
                                 ("quarterly", "Every 3 months"), ("semiannual", "Every 6 months"), ("yearly", "Every year")],
    "hercules:kind": [("run", "Running"), ("bike", "Cycling"), ("walk", "Walk"), ("swim", "Swimming"), ("other", "Other")],
    "fitness_log_measurement.kind": [("weight", "Weight"), ("waist", "Waist"), ("chest", "Chest"), ("arm", "Arm"),
                                     ("thigh", "Thigh"), ("body_fat", "Body fat")],
    "hercules:outcome": [("done", "Done"), ("missed", "m::Skipped"), ("moved", "Moved")],
    "hercules:week": [("", "This week"), ("next", "Next week")],
    "hercules:per": [("day", "Day"), ("week", "Week"), ("month", "Month")],
    "hercules:scope": [("any", "Any workout"), ("template", "One workout plan"), ("muscle", "One muscle group")],
    "fitness_adapt_today.intent": [("lighter", "Lighter"), ("shorter", "Shorter"), ("harder", "Harder")],
    "fitness_feedback.tags": [("too_heavy", "Too heavy"), ("too_light", "Too light"), ("pain", "Pain"), ("great", "Great"),
                              ("tired", "Tired"), ("bored", "Bored"), ("short_time", "Little time"), ("technique", "Technique")],
    "selfcare_log.status": [("done", "Done"), ("partial", "Partly done"), ("skipped", "m::Skipped")],
    "hygieia:per": [("week", "Week"), ("month", "Month")], "hygieia:step_per": [("week", "Week"), ("month", "Month")],
    "hygieia:days": [("Mon", "Monday"), ("Tue", "Tuesday"), ("Wed", "Wednesday"), ("Thu", "Thursday"), ("Fri", "Friday"),
                     ("Sat", "Saturday"), ("Sun", "Sunday")],
    "demeter:days": [("Mon", "Monday"), ("Tue", "Tuesday"), ("Wed", "Wednesday"), ("Thu", "Thursday"), ("Fri", "Friday"),
                     ("Sat", "Saturday"), ("Sun", "Sunday")],
    "people_update.relation": [("family", "Family"), ("friend", "Friend"), ("partner", "Partner"), ("work", "Work"),
                               ("other", "Other")],
    "settings_proposals.status": [("pending", "To decide"), ("all", "All")],
    "forge_tasks.state": [("proposed", "To approve"), ("running", "In progress"), ("done", "Done"), ("failed", "Failed")],
    "hephaestus:engine": [("", "Default"), ("oracle", "Local models"), ("claude", "Claude")],
    "hephaestus:severity": [("warning", "Warning"), ("error", "Error"), ("critical", "Critical")],
    "system_log.level": [("ERROR", "Errors"), ("WARNING", "Warnings"), ("INFO", "Everything")],
    "system_log.since": [("1h", "Last hour"), ("24h", "Last day"), ("7d", "Last week")],
    "oracle.logs_query.level": [("ERROR", "Errors"), ("WARNING", "Warnings"), ("INFO", "Everything")],
}

# Optional arguments that only make sense for the model or another module: never a question for a person.
HIDDEN: dict[str, tuple[str, ...]] = {
    "chronos": ("calendar_id", "target_providers", "evidence", "precheck", "on", "source", "owner", "requested_action", "busy"),
    "hephaestus": ("approved_by", "requested_by", "requested_action", "environment", "source", "dry_run", "auto_approve",
                   "workdoc", "agenda_parent"),
    "iris": ("thread_id",), "hecate": ("calendar_id", "sources"), "plutus": ("import_id",), "metis": ("requested_by",),
    "hercules": ("changes", "adaptation_id"), "archive": ("domain",), "oracle": ("training_off",), "hygieia": ("position",),
    "aphrodite": ("client", "confirmed", "pose"),
}

# Optional arguments asked anyway (they can be skipped): without them the action has nothing to do.
ASK: dict[str, tuple[str, ...]] = {
    "scout_mark": ("mark", "visit_at"),
    "calendar_update_event": ("updates.title", "updates.start_datetime", "updates.end_datetime"),
    "agenda_assistant_move": ("start_at",), "agenda_assistant_move_occurrence": ("start_at",),
    "agenda_assistant_link": ("parent",), "create_event": ("end_datetime",),
    "deadlines_update": ("title", "due", "amount"), "deadlines_snooze": ("days",),
    "people_update": ("relation", "birthday"), "people_add": ("relation", "birthday"),
    "selfcare_log": ("routine",), "selfcare_check": ("routine",), "selfcare_product_update": ("status",),
    "selfcare_product_add": ("category",), "selfcare_routine_create": ("slot", "cadence_mode"),
    "selfcare_routine_edit": ("add_step",), "selfcare_journal_add": ("scores", "note"),
    "wardrobe_add": ("link", "name", "category"), "wardrobe_log_worn": ("outfit", "pieces"), "wardrobe_delete": ("piece", "outfit"),
    "wardrobe_update": ("status",), "wardrobe_washed": ("pieces", "all"), "wardrobe_suggest": ("occasion",),
    "fitness_log_activity": ("kind", "minutes"), "fitness_plan_activity": ("kind", "times"),
    "fitness_start_session": ("template",), "fitness_checkin": ("energy", "sleep"),
    "fitness_adapt_today": ("energy", "time_minutes", "intent"), "fitness_feedback": ("tags", "text"),
    "fitness_edit_template": ("remove_exercise", "add_exercise"), "fitness_activity_outcome": ("outcome",),
    "fitness_log_measurement": ("kind",), "fitness_finish_session": ("effort",),
    "food_supplement": ("name", "dose", "moments", "group"), "food_diet": ("kcal", "protein", "target_weight"),
    "mood_log": ("note",), "mood_delete": ("last",), "finance_add": ("merchant", "category"),
    "finance_update": ("category", "amount"), "finance_set_budget": ("category",),
    "routine_create": ("recurrence", "start_at"), "chat_tag": ("tags",), "home_command": ("command",), "home_favorite": ("command",),
    "models_download": (), "models_search": ("query",), "presence_dnd_on": ("minutes",), "presence_set": ("minutes",),
}

# Shape of an argument the schema leaves open (a plain string for the model): what the owner is asked for.
KINDS: dict[str, str] = {
    "chronos:occurrence": "datetime", "special_propose.day": "date", "presence_dnd_on.until": "datetime",
    "kairos:due": "date", "hera:birthday": "date", "hera:date_day": "date", "new_activity.due": "date",
    "fitness_postpone.to": "date", "fitness_activity_outcome.to": "datetime", "system_log.since": "text",
    "forge_set_claude_schedule.night": "text", "scout_mark.visit_at": "datetime",
}

# An object argument asked piece by piece: (name inside the object, argument name whose label and shape it takes).
PARTS: dict[str, tuple[str, ...]] = {
    "calendar_update_event.updates": ("title", "start_datetime", "end_datetime", "location", "description"),
    "wardrobe_update.changes": ("name", "category", "colors", "brand", "size", "price"),
}


def _find(table: dict, tool, name: str):
    return table.get(f"{tool.name}.{name}", table.get(f"{tool.service}:{name}"))


def source(tool, name: str) -> Source | None:
    return _find(LISTS, tool, name)


def filled_by_choice(tool, names) -> set[str]:
    """Arguments another choice brings with itself (the module of an agenda template): never asked."""
    return {arg for n in names if (s := source(tool, n)) for arg in s.fill if arg != n}


def choices(tool, name: str) -> list[tuple[str, str]]:
    return _find(CHOICES, tool, name) or []


def kind(tool, name: str) -> str:
    return _find(KINDS, tool, name) or ""


def hidden(tool, name: str) -> bool:
    return name in HIDDEN.get(tool.service, ()) and f"{tool.name}.{name}" not in CHOICES


def rows(payload, src: Source) -> list[dict]:
    """The rows of a list, whatever its shape: a list of objects, one object per key, or ``{value: label}``."""
    nodes = [payload]
    for part in [p for p in src.at.split(".") if p]:
        step: list = []
        for node in nodes:
            if part == "*":
                step += list(node.values()) if isinstance(node, dict) else list(node) if isinstance(node, list) else []
            elif isinstance(node, dict) and node.get(part) is not None:
                step.append(node[part])
        nodes = step
    if len(nodes) == 1 and isinstance(nodes[0], list):
        nodes = nodes[0]
    elif len(nodes) == 1 and isinstance(nodes[0], dict) and not any(isinstance(v, (dict, list)) for v in nodes[0].values()):
        nodes = [{src.value[0]: k, src.label[0]: v} for k, v in nodes[0].items()] if src.at else nodes
    elif src.at.endswith(".items"):
        nodes = [x for n in nodes if isinstance(n, list) for x in n]
    if src.words:
        nodes = [{src.value[0]: str(n), src.label[0]: tr(src.words + str(n))} for n in nodes if isinstance(n, str)]
    if src.part:
        nodes = [{**n, "part": tr(module_label(str(n.get("module") or "")))} for n in nodes if isinstance(n, dict)]
    if src.alert:
        from telegram_bot.views import alert_name, alert_when
        nodes = [{**n, "what": " · ".join([alert_name(n), *alert_when({**n, "is_active": True})])} for n in nodes
                 if isinstance(n, dict)]
    return [r for r in nodes if isinstance(r, dict)
            and all(str(r.get(k)) in map(str, allowed) for k, allowed in src.where.items() if r.get(k) is not None)
            and (not src.having or r.get(src.having))]


def first(row: dict, names: tuple[str, ...]) -> str:
    return next((str(row[n]) for n in names if str(row.get(n) if row.get(n) is not None else "").strip()), "")


def load(src: Source, chat_id, words: str = "") -> tuple[bool, list[dict]]:
    """``(reachable, rows)`` of a live list (``words``: only what matches them, for a list that can be searched)."""
    from telegram_bot import catalog
    if src.tool:
        tool = catalog.get(src.tool)
        ok, payload = catalog.run(tool, chat_id, {**src.args, **({src.search: words} if src.search and words else {})}, timeout=15) if tool else (False, None)
    else:
        ok, payload = catalog.route(src.service, src.path, query=dict(src.args), timeout=15)
    return ok, rows(payload, src) if ok else []


def dynamic_parts(tool, name: str, values: dict) -> list[tuple[str, dict]]:
    """Pieces of an object argument that depend on what was chosen before."""
    if name == "values" and values.get("template_id"):
        src = source(tool, "template_id")
        _, found = load(src, None) if src else (False, [])
        row = next((r for r in found if first(r, src.value) == str(values["template_id"])), {})
        need = row.get("required") if isinstance(row.get("required"), list) else []
        specs = row.get("fields") if isinstance(row.get("fields"), dict) else {}
        return [(k, {"type": "string", **s, "required": s.get("required") is True or k in need}) for k, s in specs.items()]
    if name == "scores" and values.get("area"):
        from telegram_bot import catalog
        _, meta = catalog.route("hygieia", "api/selfcare/meta", timeout=10)
        table = meta.get("metrics") if isinstance(meta, dict) and isinstance(meta.get("metrics"), dict) else {}
        found = table.get(str(values["area"])) or table.get("*") or []
        return [(m["value"], {"type": "integer", "minimum": 1, "maximum": 5, "label": m["label"]}) for m in found]
    return []
