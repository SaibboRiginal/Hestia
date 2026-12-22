# SPEC — Review of the connections: bugs and uniformity

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (project thread «Unificare i collegamenti dei moduli», 2026-12-22: «fare una review del codice per bug e vedere che effettivamente è tutto uniformato») |
| **Status** | Done |

## Scope
Read: `hestia_common.connections`, `env_keys`, Hephaestus `setup/secrets.py` + `service.py`, every card (Google, Outlook,
Garmin, phone, Gmail notices, external MCP, ComfyUI, Home Assistant), Hermes' VAPID keys, the kit element
`hxk-connections`, and every place that asks a person for a key.

## Bugs found and fixed
1. **Keys lost at a restart.** Docker reads `env_file` only when a container is created. Apollo, Lares and Hermes did not
   re-read their file at start: after a reboot ComfyUI's key and Home Assistant's token were gone, and Hermes made a new
   VAPID pair (browsers already subscribed stopped receiving). In Hecate a changed key went back to the old one, a
   removed one and emptied old lines came back. Now `Connections` reads the file at start and the file wins.
2. **Google token could be lost** (PR #156): with `data/` not writable the old `.env` line was emptied anyway. It stays.
3. **A program off at the first look stayed «not linked»** until «Test»: the answer is asked again after 60 s, waiting 2 s.
4. **Outlook**: changing the app kept the old app's secret.
5. **Google «Link again» while linked** did not show where to paste the code (from the phone it could not end).
6. A refused form forgot what was typed while still showing it: pressing again sent empty values. Now the texts stay
   and only passwords and codes are emptied, on the screen too.

## Not uniform, now the same
- Google had no «Unlink». «Change…» on Google/Outlook and Garmin's code had no «Cancel».
- «Remove» of an external MCP server asked no confirmation: every dangerous action does.
- Raw technical errors in English on the cards → sentences in the owner's language, the reason in the log.
- A key pasted with «Bearer » or with spaces is cleaned or explained, on every card.
- **Keys of model and speech providers** were to be written by hand in `.env`: typed on the provider's card, same road as
  the connection cards. The backup page links the setup step for the passphrase (`/setup?step=backup`).

## Acceptance
A regression test per bug (Hecate, Apollo, Hephaestus, Oracle); the plugin UIs, the SDK and the WebUI type-check.
