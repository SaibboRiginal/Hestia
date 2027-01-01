# SPEC — Strata as a program for local models

| | |
|---|---|
| **Version** | 1.11 |
| **Source** | user via external chat (Marko 2026-12-31: Strata, on his PC, in place of Ollama on the Raspberry, and offered everywhere a program for the models can be chosen, guided setup included) |
| **Status** | In progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code, main `40837b1`)
- Models can come from Ollama, LM Studio, Jan, llama.cpp and vLLM, found on their usual port here or on another computer.
- Strata speaks the same OpenAI standard (chat, tools, stream, pictures, model list), so it can already be typed by hand,
  but: it is not found; a program that wants a key is invisible; its context window is not read when it has a key;
  without a level it thinks at the highest at every answer.
- A computer that is off can hold the next model of a list for the whole timeout (180 seconds).

## 2. Goal
Strata on the PC with the graphics card works for a Hestia on another computer (Raspberry) like any other program.

## 3. Scope and design
- **No new provider type**: a Strata block is type `openai`. `llm_providers.is_strata` knows it by name or port.
- **Found by itself** (`llm_setup.RUNTIMES`): app 47831, shared on the network 47832, terminal 8080. Port 8080 is also
  llama.cpp's: `/health` with `max_context` = Strata. More ports, one row.
- **Key**: a program answering 401 is shown («It wants its key»); any local service has an optional key field; the page says
  whether the key is missing, wrong, or the program is off.
- **No key needed at home**: the owner chose none; what protects Strata is a firewall rule on the PC that lets in only the
  Hestia computer. The key stays optional.
- **Thinking**: chat mode → `reasoning_effort` (`none`, `low`, `high`), sent to Strata only.
- **Off = passed over**: 5 seconds to connect, for every program at home and Ollama; the answer keeps its own timeout.
- **Memory search** stays on Ollama: Strata has no embeddings.
- **One page**: the guided setup shows the page Models itself, so both have it.
- **Choice of the model**: `tools/model_bench`, 20 Italian requests with Oracle's real tools plus a list of 12 houses to be
  told in full. No tool is executed.
- **Whole conversations** (1.2): the first choice of a tool says too little. `test_copy.py` starts a second Hestia of the
  current code (own names, ports and volumes, no Docker socket, invented data, a tunnel that is always on) and `chats.py`
  talks to its real chat in every area, up to the final answer; what had to be written is asked back to the module.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: answers from his own graphics card, without a cloud service.
2. Owner module (R1): Oracle (models).
3. Configuration: none new.
4. Push or poll; automatic and manual: looked for when «Connect» is opened, or by address.
5. Who confirms: the owner connects it and orders the lists.
6. WebUI and Telegram: page Models; the tool `models_choose` already covers connected services.
7. Stop, correct, undo: «Remove this service».
8. Docs that change: `hestia-oracle.md`, `docs/SETUP.md`, swagger, `TESTING.md`.
9. Texts: English + `tr`, Italian in the catalog.

## 5. Acceptance criteria
- [ ] The Raspberry's Hestia finds Strata on the PC, connects without a key (or asks for it when one is set) and answers with it.
- [ ] The three downloaded models compared, one recommended with its numbers.
- [ ] With the PC off the next model answers within seconds.
- [ ] With the graphics card taken by another program the next model answers, instead of three minutes of silence.
- [ ] Memory search still works on the Raspberry.
