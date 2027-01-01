# SPEC — The chat starts from the page you are on

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (2027-01-01) |
| **Status** | Built |

## 1. Today (verified in code)
The assistant's figure opened the last conversation without knowing the page; the round button opened a menu, whose «Write here» was a
side panel with another bar. Only what was written in the box of a page (`hxk-say`) carried what was open there.

## 2. Goal
One press and he can begin to talk. What he is looking at is already attached, like a file; if he wants to start from nothing he takes it off.

## 3. Scope and design
- Every page: figure, round button and Ctrl+J open the same small chat on a new conversation, with the page as a chip in the writing bar.
- X on the chip = nothing attached; «Attach» → «This page» = back. No choice to make before talking.
- Same page, an answer being written or a question open: the conversation goes on. Page changed with the chat open: same
  conversation, chip of the new page. «Go on with «…»» = the conversation before.
- «Talk» shows and uses the same chip, at every sentence.
- **One way to say what is open**: `hxk-say` (`.hints`, `about`) or `host.here(about, hints)`; nothing said = title, address, parameters.
- The assistant is told «the owner is looking at this page», to read what is open with the tools and to ignore the page if he asks something else.

## 4. New feature checklist
1. Real job: ask about what he sees without explaining it. 2. Owner module: WebUI. 3. Configuration: none. 4. Push or poll: no.
5. Who confirms: unchanged. 6. Stroke icons; Telegram has no pages. 7. Undo: the X, «This page», «Go on with».
8. Docs: webui, shared, SDK readme, DESIGN-SYSTEM. 9. Texts through `tr` with Italian.

## 5. Acceptance criteria
- On a garment, an email, a day of the calendar the chip has its name, and the assistant receives its id.
- Without the chip nothing of the page is sent.
- Computer and phone, figure on screen or not.
