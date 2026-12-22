# SPEC — Hestia ready for daily use: full acceptance run

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (project thread «Collaudare Hestia per l'uso quotidiano», 2026-12-22) |
| **Status** | In progress |

## 1. Goal
Marko starts using Hestia for real, the house hunt first. Every feature, API, page and button of every client is
exercised on the running stack; what breaks is fixed at once, with a regression test, and merged.

## 2. Scope
1. **House hunt** (Scout, with Iris, Atlas, Archive, Hermes, Oracle): the whole path from the alert email to the
   notification, search, page, statistics, corrections, maintenance, every endpoint.
2. **WebUI**: every page of the catalogue at several sizes, light and dark, and the actions of each page.
3. **Telegram**: every command, menu, action and button, against a stand-in Bot API that applies Telegram's rules.
4. **Other clients**: the Hestia MCP and the Claude plugins.

Out of scope (need Marko's devices or accounts): real mailbox, real Telegram, the portals' live pages, voice in
the room, Home Assistant, Garmin.

## 3. Design decisions
- Bug fixes only: no new feature, no new setting.
- The bench gains what was missing to test for real: `tools/cloud_test/fake_telegram.py` (Bot API with Telegram's own
  limits: HTML, 4096 characters, 64-byte callback data, «not modified») and a stand-in for the mailbox and the portals.
- Telegram's API address is infrastructure (`TELEGRAM_API_URL`, empty = the official one), the same variable a
  self-hosted Bot API server needs.

## 4. Acceptance criteria
- Every tool of every module answers without a server error; every page opens without console errors, failed calls or
  horizontal overflow; every Telegram button leads somewhere and no message is refused.
- An alert email with N houses gives N houses, also when the model forgets one or invents a link.
- A price drop on a known house is seen and told; a mail that arrives during a check is not left behind.
- Each bug fixed has a regression test. CI green.
