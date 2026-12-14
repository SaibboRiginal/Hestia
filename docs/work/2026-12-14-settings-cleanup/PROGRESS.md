# Progress

- [x] Review of all 363 settings with counter-proposals (doc shared with Marko, he agreed on everything)
- [x] SPEC v1.0
- [x] Go to develop from Marko (2026-12-14 13:11, all three steps)
- [x] Step 1: personal data in Personal (sections «You and the assistant», «Places and units», date picker)
- [x] Step 1: 49 setting texts without module names, English leftovers translated (also WebUI .NET settings), help on 19 base settings
- [x] Step 1: duration control (unit_id), sliders (ends), instructions autosave, push «Try again», «Advanced» count only while searching
- [x] Step 1: gate check_settings_texts.py (precheck + CI); WebUI interceptor no longer re-translates settings («Account»→«Conto»)
- [x] Step 1: bench screenshots, PR #153 merged
- [x] Step 2: `technical=True` level (settings_client + WebUI .NET user settings): ~140 knobs off the page, listed in Settings › Technical settings (`/settings?level=technical`, link in the panel and at the page bottom); log level technical everywhere
- [x] Step 2: duplicates — the second account check (System health) removed, the module that owns the accounts keeps it; calendar days back, notice cooldowns and tool caches technical
- [x] Step 2: reminders of every space in one table (Personal › Notifications and reminders), off the module chapters
- [x] Step 2: right controls — calendar picker (Hecate calendars options), voice uses as checkboxes (Echo usecases options), Home Wi-Fi offers the phone's network, external agent model with suggestions, empty live list shows «connect it first» → Connections, voice JSON → Voice page Engines tab; Themis accepts live enum values
- [x] Step 2: PR #154 merged
- [x] Step 3: System chapters by activity (`activities.ts`: Brain and models, Voice, Notifications and messages, Calendar and accounts, Thoughts and proposals, Maintenance and repairs, Development, Data and security); `?module=x` lands on the module inside its activity
- [x] Step 3: repairs as one three-way choice `argus.remediate.mode` (tell / ask / alone, default ask) replacing «Automatic repair» + «Simulation only»; Hephaestus treats auto_approve from the monitor as the owner's ok (never in production); its approval knobs technical
- [x] Step 3: presets — Thoughts (Discreet/Normal/Enterprising), System health checks (Calm/Normal/Watchful), Brain (Saving/Balanced/Best); preset choices translated by Themis
- [x] Step 3: Modules and Home = one row per module with a count, pages/widgets/quick actions only when opened
- [ ] Step 3: PR, merge
