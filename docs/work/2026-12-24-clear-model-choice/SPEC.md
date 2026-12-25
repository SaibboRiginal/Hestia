# SPEC — A clear choice of the models

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Part 1 (defects) done · part 2 (the page) waits for the owner's choice between the drawings |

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

**Part 2 — the page** (drawings first, code after the owner's choice): one row per use (talking, thinking hard, code,
photos and documents, background work, finding memories), each with its ordered list of models from any service or computer;
the same chooser in the guided setup.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: choosing the models without knowing the names of the parts.
2. Owner module (R1): Oracle (models), Themis (settings).
3. Configuration: no new setting; no new env (`CLAUDE_CODE_VERSION` is a build argument).
4. Push or poll; automatic and manual: checked when a list is opened, at most weekly; button to do it now.
5. Who confirms: the owner chooses the models; the program of the subscription renews itself.
6. WebUI and Telegram: WebUI pages; Telegram unchanged.
7. Stop, correct, undo: a copy that does not start is thrown away and the one in use stays.
8. Docs that change: `hestia-oracle.md`, `hestia-shared.md`, `swagger.yml`.
9. Texts: English via `tr`, Italian catalog.

## 5. Acceptance criteria
- [x] The newest models appear with the subscription without a release of Hestia.
- [x] No id of use, chain, session or Claude model on the pages of the brain.
- [ ] Part 2: the page chosen by the owner, the same chooser in the setup.
