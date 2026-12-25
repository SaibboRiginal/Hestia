# SPEC — A clear choice of the models

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat |
| **Status** | Built, the owner's own look is left |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)

- The pages of the brain (activity, usage, models) show ids: `claude_code`, `athena.recap`, chain names, session ids,
  `claude-opus-…`. Uses are labelled with module names.
- The Claude models are a list written in the code, so a new model shows only with a new Hestia; the way out offered is
  «write its name».
- With a Claude subscription the brain is external: what answers is `oracle.brain.model`, while the Models page shows the
  chains, which are then only the reserve. Nothing says so.

## 2. Goal

The owner finds where the models are chosen and understands each choice, with any number of services and computers.

## 3. Scope and design

**Part 1 — defects**
- The list of the Claude models is read from Anthropic: Models API with a key; with the subscription, the handshake of the
  `claude` program (no message, no tokens). The program knows only the models of its own version, so the image is built with
  the newest one and Oracle keeps a newer copy of it in its data folder (weekly at most, or «Update the list of models»).
- Every page shows names (`*_label` in the answers), never ids. A model that a service lists is chosen, never typed.
- Uses are named by area; the gate `check_module_names.py` now reads their labels too.

**Part 2 — the page** (drawing A, chosen by the owner on 2026-12-25 «if the list of the settings is complete», several
models from several services for each use, and each one can be configured, not only added; no wall of combo boxes):
- one page «Models» (Settings), one row per job: talking, thinking hard, code, photos and documents, background work,
  finding memories. Closed, a row says who answers and who comes next; open, its ordered list (add, move, remove, how much
  it thinks), the models of every connected service and the download of any local one;
- the uses of a list are shown there, and a single use can have a list of its own: nothing the old page could do is lost;
- services and computers below: key or code, name, address, try, disconnect, connect any other;
- a list written there decides alone, Claude's subscription included: the older «brain mode» no longer adds a model above
  what the page shows. Codex stays only behind that older setting;
- in words from any client: the assistant proposes the new list, the owner confirms on the card.

**Part 3 — the guided setup**: the same page inside the setup, instead of the steps Models and Memory. The owner connects
a service and the lists nobody touched fill themselves with a suited model per job; a list chosen before is never touched.
«Next» goes on when somebody can answer, and starts the missing downloads.

**Part 4 — after the owner's real run (2026-12-25)**
- Order, removal and settings of each model are always in sight on the list of its job; so are the settings and the cross of
  each connected service. Only «Add a model» opens something: the models to add never mix with the chosen ones.
- Words of every day for the jobs; in the guided setup only the jobs, without the single uses.
- The lists filled by Hestia never use Claude's biggest model: Sonnet, and Haiku for what runs in the background, where the
  graphics card and the services with a free part come first.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: choosing the models without knowing the names of the parts.
2. Owner module (R1): Oracle (models), Themis (settings).
3. Configuration: no new setting (marks `set` / `auto` inside `oracle.chains`); no new env (`CLAUDE_CODE_VERSION` is a build argument).
4. Push or poll; automatic and manual: checked when a list is opened, at most weekly; button to do it now.
5. Who confirms: the owner chooses the models; the program of the subscription renews itself.
6. WebUI and Telegram: WebUI pages; from Telegram in words, with the confirmation card.
7. Stop, correct, undo: a copy that does not start is thrown away and the one in use stays.
8. Docs that change: `hestia-oracle.md`, `hestia-webui.md`, `hestia-hephaestus.md`, `AI-GUIDE.md`, flow map, `swagger.yml`.
9. Texts: English via `tr`, Italian catalog.

## 5. Acceptance criteria
- [x] The newest models appear with the subscription without a release of Hestia.
- [x] No id of use, chain, session or Claude model on the pages of the brain.
- [x] Part 2: the page chosen by the owner; every use, model and service can be configured from it.
- [x] Real run: Claude first answers the chat, and when it is out the next model of the list does.
- [x] Part 3: on a new home, connecting a service is enough to go on.
