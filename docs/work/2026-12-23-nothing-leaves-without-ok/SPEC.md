# SPEC — Nothing leaves without the owner's yes

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Implemented |

## 1. Before (verified in code)
- `email_send` is a POST. The confirmation gate of Oracle covers DELETE, PUT, PATCH and bulk actions, and its list of
  commands to always confirm (`oracle.approval.commands`) was empty: one email could leave with no confirmation.
- The gate lives in one path of Oracle. The Telegram form, external AIs and any service calling Iris or Hecate skipped it.
- Other ways out checked: calendar events are created with no guests, linked external MCP servers are only listed and
  tested, notifications go to the owner only. Email was the only way to write to other people.

## 2. Goal
Owner, 2026-12-23: things that go outside «non può succedere in automatico per nulla al mondo, se non sotto mio conferma
esplicita, sempre». Impossible by construction, whoever asks.

## 3. Design
- The refusal is at the exit, not in the prompt: `Hestia-Iris/app/outbox.py` + Hecate's send (details in `hestia-iris.md`).
- Confirmation is always the Hermes card (Telegram and site), never a «yes» read by a model.
- The card shows the whole text; what is sent is that stored text.
- Rule R10 in `docs/MARKO-RULES.md`.

## 4. New feature checklist
1. Real job: nobody receives an email the owner did not read. 2. Owner module: Iris (text, state), Hecate (mailbox),
Hermes (card). 3. No setting on purpose. 4. Not applicable. 5. The owner, every time. 6. Both clients through Hermes.
7. «Don't send»; a sent email cannot be undone. 8. Iris, Hecate, swagger, ARCHITECTURE, MARKO-RULES. 9. `tr` + catalog.

## 5. Acceptance criteria
- Calling `email_send` or Hecate's send from anywhere sends nothing.
- One tap sends once, also after a restart; «Don't send» is final.

## 6. Limit
The code protects from the model, external AIs, routines and modules' mistakes. It is not a defence against somebody who
already controls the containers and can read the notifications in the database.
