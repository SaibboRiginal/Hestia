# SPEC — Automatic or manual: when the assistant asks before doing

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Implemented |

## 1. Before (verified in code)
The setting «Ask confirmation for important actions» was on and did nothing: `_requires_high_impact_approval` and
`_queue_high_impact_approval` were never called since tools moved to MCP. Asked in chat, a deletion was done at once. The
endpoint `/api/actions/approval/respond` and its branch in Telegram could never be reached.

## 2. Goal
Owner, 2026-12-23: things of little impact go by themselves; if he says to do it automatically, it is done
automatically; two modes as in any chat, automatic and manual, «dove deve per forza chiedermi qualcosa»; it may ask
the first time in a conversation and then remember.

## 3. Design
- One setting `oracle.approval.mode`: **auto** (default) adds and changes at once and asks before deleting; **manual**
  asks before every change of a module. `oracle.approval.ttl` (1 h) stays; the switch, the HTTP methods, the command
  list and the bulk minimum are gone.
- The gate is code in front of the tool (`Hestia-Oracle/app/core/services/confirmations.py`): the call is kept, the model
  reads that it waits, one card per turn lists everything that waits, in the owner's words (`confirm_text`).
- Answers: «Yes», «Yes, for this chat» (automatic mode only), «No»; also «sì» or «no» typed or spoken.
- The owner's words («do it without asking», «ask me first») set the choice for that chat. They are read by code in the
  owner's message, never by the model: a mail read during the turn cannot switch the questions off.
- Left alone: tools that ask by themselves (their description or a `confirmed` argument says so), routines (they never
  delete), and what goes out to other people (R10: always its own card, in both modes).
- The choice of a chat lives in memory: after a restart it asks again.

## 4. New feature checklist
1. Real job: nothing disappears because the assistant misunderstood. 2. Oracle (chat turns). 3. `oracle.approval.mode`,
`oracle.approval.ttl`. 4. No schedule. 5. The owner, by card or words. 6. Site and Telegram, one button per answer.
7. «No» keeps everything; an expired card says so. 8. Oracle, Telegram, WebUI, swagger, ARCHITECTURE, MARKO-RULES.
9. `tr` + catalog, `oracle.no_confirm` / `oracle.ask_confirm` in the words files.
