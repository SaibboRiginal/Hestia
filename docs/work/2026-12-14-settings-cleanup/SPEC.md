# SPEC — Settings: fewer, clearer, in the right place

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (Marko, 2026-12-14: «hai ricontrollato tutte le pagine di settings… criticali sempre e trova controproposte» → review doc; 13:08 «concordo con tutto») |
| **Status** | Done (PRs #153, #154, #155; final check handed to the whole-system test thread) |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified on the bench, 363 settings)

- 198 base + 165 advanced settings in 31 chapters; Oracle 84 (73 advanced), Athena 51, Argus 33.
- `themis.personal.*` (name, call, assistant name, she/he, language, currency, week start, places, birthday) have
  scope `system`, so they show under System › Settings, not under Personal.
- About 120 settings are developer knobs (HTTP methods to confirm, llama-server slots, prompt experiments, schema
  caches, OAuth token life, urgency boosts, log buffer sizes).
- Duplicates: account check (Argus 2 settings + Hecate 1), calendar days back (Chronos 1 day vs Hecate 7 days),
  «pause between equal notices» (Argus, Hecate, Hermes), tool cache (MCP, Oracle), reminders on/max/voice repeated in
  6 spaces, log level in 10 modules.
- 60 people texts name a module (Forge, Athena, Oracle, Iris, Archive…); 11 labels still English; group «Account»
  translated «Conto»; option «friendly» and badge «active» untranslated; 28 settings without help.
- 15 long times in seconds (86400 s…); 11 values 0–1 without a reference.
- Whole-feature switches (Athena active, ideas with the model, fix proposals, automatic repair, presence state, agenda
  in context); «Simulation only» on by default, so automatic repair never repairs.
- Wrong controls: free-text model name, empty enums (external voice engine, you in Home Assistant), one-per-line
  lists for Wi-Fi/apps/voice uses with internal codes, calendar id «primary».
- Personal instructions need a «Save» button (everything else saves by itself); «Notifications on this device» is a
  dead text; «Advanced (165)» shows a useless number; no module declares presets.

## 2. Goal

The owner finds what he wants to set in a few seconds, every text is in his words, and only what a person really
chooses is on the page.

## 3. Scope and design (three steps, one PR each)

**Step 1 — cleanup (no behaviour change in modules)**
- Personal: chapters «You and the assistant» (names, she/he, language) and «Places and units» (places, currency,
  week start, birthday with a date picker); the System chapter «Settings» disappears.
- All 60 texts rewritten without module names; all English leftovers and «Conto» translated; help for the 28.
- Control «duration»: number + unit (min/h/days) shown in the most readable unit, stored in the declared unit.
- 0–1 values: slider with words at both ends (declared per setting), the number as a hint.
- Personal instructions save by themselves after a pause (with «Saved» and undo); device notifications get an action;
  «Advanced» without a number.
- Gates: module names, English and missing help also on settings labels/help declared by modules.

**Step 2 — fewer and better**
- New level `technical` in `settings_client.setting` (besides `advanced`): not on the Settings page, reachable from
  System › Development (a «Technical settings» list with the same rows and search) and by the assistant.
  About 120 settings move there, the log level of every module too (also shown next to the logs in Log).
- Duplicates removed: one setting per thing, in the module that does it (account check in Hecate, calendar window in
  Chronos, one «repeat equal notices after» in Hermes, one tool cache).
- Reminders: one table in Personal › Notifications and reminders, one row per space (on/off, per week, voice).
- Right controls: model of the external agent from the agent's list, calendars from the account, voice uses by name,
  Wi-Fi «use the phone's current network», empty enum → «Connect … first» with a link to Connections.

**Step 3 — order**
- System chapters by activity: Brain and models · Voice · Notifications and reminders · Calendar and accounts ·
  Thoughts and proposals · Maintenance and repairs · Development · Data and security. Spaces stay one per space.
- Choices instead of switches: repairs «Only tell me / Repair asking me / Repair alone»; thoughts «Discreet / Normal /
  Enterprising» (sets cycles, threshold and messages per day).
- Presets: Thoughts (Discreet/Normal/Enterprising), Service health (Calm/Watchful), Brain (Saving/Balanced/Best).
- Modules and Home: one row per module with one toggle, pages and widgets only when opened, no status badges.

## 4. New feature checklist
1. Real job for the owner: set Hestia without reading 363 knobs.
2. Owner module: Themis (catalog, levels), WebUI (page), each module for its declarations.
3. Configuration: no new env; settings keys keep their meaning; duplicates migrated to the kept key.
4. Push or poll: unchanged.
5. Who confirms: unchanged (assistant proposes, owner confirms).
6. WebUI: same components; Telegram settings menu follows the same levels (technical not listed).
7. Stop, correct, undo: every change keeps history and undo.
8. Docs: hestia-webui.md, hestia-themis.md, hestia-shared.md, module docs whose settings change, ARCHITECTURE,
   DESIGN-SYSTEM (duration and slider controls), CHANGELOG.
9. Texts: English sources, Italian in the catalog; no module names.

## 5. Acceptance criteria
- Base settings on the page ≤ 80; no technical setting on the page; personal data under Personal.
- Zero module names, zero English labels in Italian, zero base settings without help (gates green).
- No duplicate setting for the same behaviour.
- Bench screenshots at 1366/820/390 for every chapter.
