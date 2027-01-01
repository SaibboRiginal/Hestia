# SPEC — Automatic work that used up every model

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Done |

## 1. Today (read on a real installation of 1.2.0, and in the code)
- The thoughts (`athena.strategy`) ask a model every 5 minutes, day and night, also when nothing changed: about 240 calls a
  day. They used up the free calls of every Gemini model (20 a day each) and then the limit of the Claude subscription.
- With nothing left the loop went on at the same pace: 369 empty attempts in three days. No pause after a failure.
- It waited 20 seconds: 180 good answers out of 400 arrived later, paid and read by nobody.
- «No model answered» was an error of the last hour, so it came back into the next thought.
- Already on main: the thoughts use the list of the background (#240), limits per service (#245), a computer that is off is
  skipped after a few seconds (#237). The pace and the missing pause were still there.

Same fault elsewhere: memory of the night and life reflection (again every 5 minutes inside their window; the memory also
had only 8 seconds, the Hub's default, whatever its setting said), expenses (every waiting mail asked on its own when no
model answers), notices about the system (178 model calls in four days to tell again the same troubles), and any list of
models (after the caller had given up the next model was still asked).
Checked and fine: house hunting (stops at the first failure, doubling pause), first messages to the owner (30 minutes),
sentence of the day, recap, email sorting, memory vectors.

## 2. Goal
Automatic work uses a model only when there is something new, and steps back when no model answers.

## 3. Scope and design
- `hestia_common/model_pause.py`: doubling pause, one per kind of automatic work, in memory.
- `Hestia-Athena/app/core/situation.py`: facts already thought about today; kept across restarts with the day state.
- Waits of 120 seconds; the memory sends its wait in the envelope.
- Oracle: between two models of a list, stop when the caller's deadline has passed.
- Argus: the same trouble is written by the model once a day, then told with the same words. The pace of the notices does not change.
- Rule in `docs/ARCHITECTURE.md` «Automatic work and models».
- What the owner asks for («Think now») is always tried.

## 5. Acceptance criteria
- Same situation: one model call a day; a new fact: one more; facts that come and go: none.
- No model: pauses of 10, 20, 40, 80, 120 minutes.
