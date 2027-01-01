# SPEC — What the assistant is doing in the background

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Done; the owner's real run pending |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)
- Every model call leaves a row in Archive (`llm_usage`): who asked, model, time, outcome. No words, and nothing says what is
  running now.
- `activity_log` keeps the chat turns only. A background job is invisible: the owner sees a model at work and not why.

## 2. Goal
The owner opens the assistant's space and sees the job running now, the latest ones, what was asked to the model and what it
answered, and which model it was. Chosen among three drawings: both the Diary and a page of its own.

## 3. Scope and design

### 3.1 Words (Oracle, `core/services/background_jobs.py`)
- An **exchange** = one question to the models, along the whole list (the models that failed before the one that answered
  are steps of it). It is opened where the calls already pass: `ChainAgent`, `llm_gateway.chat`, `external_agent.ask`,
  `claude_code_runner.run`.
- A **job** = the exchanges of one piece of work: same title and conversation, each less than three minutes after the other.
- Left out: the owner's own chat turns (they are in the chat) and the vectors of the memory. A call a module makes for the
  owner (a button, a tool of his chat) is there.
- While it runs the exchange is in memory, with its state (in line, running) and, when the service sends its answer in pieces
  (Ollama, Strata), the words as they come. Services that send the whole answer at once show it when it arrives.
- When it ends it goes to Archive, one insert, on the worker that already sends the usage rows.

### 3.2 Archive (`background_calls`, `/api/background-store`)
One row per exchange: uid, job, at, duration, module, use case, title, provider, model, outcome, reason, first words of the
answer, and `words` (question, reasoning, steps, answer). On each write the words older than `oracle.background.words_days`
(new setting, 7 days) are emptied and the rows older than `oracle.usage.retention_days` are removed. No timer. The table does
not trigger the safety copy (like `llm_usage`).

### 3.3 Reading
- `GET /api/ui/doing/now?job=` memory only, read every second and a half while something runs: the running jobs with the words
  so far, and a counter that says when the day must be read again.
- `GET /api/ui/doing?day=` the jobs of a day, newest first. `GET /api/ui/doing/{job}` the conversation of one job.
- A failed job says why, and, when the same work went well later, at what time.

### 3.4 Page «What I'm doing» (plugin of Oracle, assistant's space)
On top the day on one line per subject, one colour per model, failures red. Below the list of the jobs on the left and the
conversation of the chosen one on the right; on the phone the list, then the conversation full page with the way back. Earlier
days with two arrows. Three detail levels: simple, with the steps, everything.

### 3.5 Diary
Under her figure, what she is doing now, live. In the day, one line for each kind of job with «What I did», which opens the
same conversation in place. The conversation is one shared element of the kit (`hxk-doing`).

### 3.6 Telegram and chat
Tool `oracle.background_jobs`: what is running and the latest jobs, with the model and the outcome.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: understand what a model at work is being used for, and check what was said.
2. Owner module (R1): Oracle records (only it calls models), Archive keeps, Athena shows them in the Diary through the Hub.
3. Configuration: one tunable, the days the words are kept. No switch.
4. Push or poll; automatic and manual: recording is automatic; the page asks only while it is on screen.
5. Who confirms; what the assistant may do alone: nothing to confirm, it only reads.
6. WebUI (icons, no emoji) and Telegram (tool + display): both.
7. Stop, correct, undo: nothing is changed by this page.
8. Docs that change: Oracle, Archive, Athena, swagger, DESIGN-SYSTEM (kit), ARCHITECTURE.
9. Texts: English with `tr`, Italian catalog.

## 5. Acceptance criteria
- A background call shows while it runs, with model and elapsed time; its words grow when the service streams.
- After it ends the question, the steps and the answer can be read, on computer and phone, light and dark.
- A failed job says the reason in words.
- The owner's chat turns and the vectors are never there.
- With Archive off, what happened since Oracle started is still shown.
- Words older than the setting are gone; the fact stays.
