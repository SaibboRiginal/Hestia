# CHANGELOG — Hestia inside Claude

- v1.0 — 2026-10-30 — plugin `hestia` (MCP + skills + commands) + `hestia-dev` + marketplace — first request — ext-chat
- v2.0 — 2026-10-30 — main piece becomes a Claude Code mod like Ponytail v5: band, modes, persona only when on, near-zero context off, profile served by Oracle, shared memory, icon — Marko's screenshot and follow-up — ext-chat
- v2.1 — 2026-10-30 — three modes, default off, memory import on command with preview; implementation notes (setting key, OAuth only, plugin tests instead of check.py) — Marko's cards — ext-chat
- v2.2 — 2026-12-22 — mod in English with translated band (language from assistant_profile), install lines fixed everywhere — make the bar testable, English rule — ext-chat
- v2.3 — 2026-12-22 — new look of the band and explanations of modes and buttons — Marko found it ugly, then approved the preview but did not understand the modes — ext-chat
- v2.4 — 2026-12-22 — labels that say who answers, the assistant's own name, confirmation on every button, state summary, Claude repairs or starts Hestia — Marko: the options do not say how they differ, «Hestia» is the app and the assistant can have another name, a press by mistake must do nothing, a summary of the services instead of the list, and Claude able to fix and start Hestia — ext-chat
- v2.5 — 2026-12-22 — band redrawn with the app's own buttons, one word per mode, no explaining text — Marko's screenshot of the real desktop app: the chosen mode empty, the other two one grey square block, a frame inside the app's frame, too much text — ext-chat
- v2.6 — 2026-12-22 — A Hestia that is on but not allowed yet shows «To connect» and a *Connect* button that opens the consent page (`claude mcp login`), instead of «Stopped» with *Start* — Marko: connecting is far too complicated; pressing the band never opened the consent page, the engine does not dial a server that waits on sign-in — ext-chat
- v2.7 — 2026-12-23 — calling the assistant by name in a new chat switches Hestia on, `/hestia` alone toggles, every choice listed while typing — Marko: simpler than on/off, with autocompletion, automatic but not in every session — ext-chat
