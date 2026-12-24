# SPEC — Nothing lost, nothing without an answer

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat |
| **Status** | Done |

## 1. Today (verified in code)
The three review rounds (`docs/work/2026-12-23-three-review-rounds`) left points told to the owner as open. He wants them
closed in 1.1.0:
- the commitments the assistant takes lived in Athena's memory: a restart lost them, and so did the day's counters and thoughts;
- expenses in other currencies were added to the totals as if they were euros;
- in a statement with the balance after every movement, the balance was read as the amount;
- a position, a contact, a sticker, a poll sent on Telegram got no answer;
- «Preference forgetting» never touched a memory that had never been changed (`updated_at` empty), and the importance it
  lowered was read by nobody;
- Oracle's «user controls» (quiet hours, topics, how insistent) were extracted with a model call and saved, and read by nobody.

## 2. Design
| Point | Decision |
|---|---|
| Commitments | `Hestia-Athena/app/core/kept.py`: rows in Archive (`api/athena-store/records`, kinds `commitment` and `state`) through the Hub. What could not be written is tried again; a storage that does not answer is a 502, never an empty list. They last 7 days if nobody closes them (`athena.commitments.ttl`, before 1) |
| State of the day | Daily limits, consolidation, skills and reflection of today are read back before the first cycle; the last thoughts come from the Archive |
| Currencies | A total holds only the owner's currency. The others are summed apart, one figure per currency (`other_currencies`), on the page, in chat, on Telegram and in the recap. A subscription in another currency is found and shown with its currency, never taken off the month. No exchange rates |
| Balance column | When a row ends with two numbers, the last one is the balance if previous balance + movement = this balance, or if the title of the column says so and every row has two numbers. The same sum gives the sign where the bank writes none |
| Telegram | Position, place, contact, sticker, poll, dice become a sentence of the owner and go to the chat; a GIF goes like a video; what a bot cannot read gets a line that says so. An update the library cannot read no longer stops the bot |
| Forgetting | A preference not confirmed for the set days loses importance down to 0.2 and stays: it is never taken away by itself. Oracle gives the model the most important first |
| User controls | Taken away (service, prompt, endpoints `/api/user/controls`): a second place for things that have their real one, «Do not disturb» and the assistant's agenda, both usable by asking in chat. Old rows stay out of the memories |

## 3. Acceptance criteria
- a commitment is still there after a real restart of Athena;
- a payment in dollars never changes the euro total;
- a statement with the balance gives the movements, signs included;
- everything a person can send on Telegram gets an answer.
