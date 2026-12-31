# SPEC — Faults of 1.2.0, first group

| | |
|---|---|
| **Version** | 1.2 |
| **Source** | user via external chat (test of 1.2.0 from zero, go given 2026-12-31) |
| **Status** | In progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code on 6cccc79)

| Point | Cause |
|---|---|
| 8 | `llm_setup._run_pull` uses `llm_providers` without importing it: the model is there, the check after it breaks, the page says the download failed. Every user of 1.2.0 |
| 12 | `google_oauth.parse_code_input` takes any text holding `://` for a full address: Google's `scope` holds `https://`, so the whole query is sent as the code. `state` is None there, and `complete` skips the check. Every user with a Web client |
| 9, 11, 17 | the page never says what to do when Google refuses the return address; «waiting» does not say who must act; a failed link leaves the card waiting; the return page has a background only in its middle column |
| 23, 23b | Iris uses `host.navigate('/connections')` (stays inside the module) and turns every `action_required` into «not linked», also when Gmail is only switched off in the owner's Google project |
| 37, 62a | `prepare()` leaves at once outside the phone app, so the site keeps only opened pages; no module keeps its detail pages; an answer that failed becomes an empty list |
| 2 | nine places empty the secret field at the press, whatever the answer |
| 4, 13, 25 | unknown errors told as «try again in a minute»; eight size formatters; a long job tells neither step nor numbers |

## 2. Goal

What worked is told as working, what did not says why and offers the button that solves it. A secret never leaves its
field. Without network the pages show the last copy, and never call «empty» what they could not read.

## 3. Scope and design

- **Models**: missing import, a test that takes a pull to `success`, ruff `F821` as a CI gate over all Python.
- **Google**: an address is one only when it starts with `http(s)://`; the automatic return needs `state`; the hand
  paste may be a bare code. Return address with a copy button and why it is that one; what to do if Google refuses it,
  told BEFORE Google opens; the waiting card says what the owner must do; a failure takes the card back with its error.
  After linking, mail, calendar and Drive are tried one by one; each one switched off has its direct link.
- **Email**: the reason travels from Hecate to the page (`api_off`, `scope`, not linked); the button goes to the
  Google connection; a gate checks that every page a button opens exists.
- **Offline**: a complete sync on the site too, detail pages declared by the module (`each`), pictures kept; the copy
  shows its date; a missing answer is told as missing by the shared empty state, on every page.
- **Secret fields**: one shared field (dots, eye, result beside it, last 4 characters once saved, emptied only by
  «Remove»), a gate against raw password inputs.
- **Errors and long jobs**: one helper that explains a failure and says whether waiting helps; one formatter; one
  component for a long job, with steps, numbers, last and next run.

Out of scope: how pages look beyond the fix; web chat; the houses (another thread).

## 4. New feature checklist
1. Real job for the owner: a page that tells the truth.
2. Owner module (R1): Oracle (models), Hecate (Google), the shared kit (fields, empty states, jobs), WebUI (offline).
3. Configuration: none added.
4. Push or poll: unchanged; the pages re-read by themselves where waiting helps.
5. Who confirms: unchanged.
6. WebUI and Telegram: same causes in words on both.
7. Stop, correct, undo: «Remove» on a secret, «Try again» on a download.
8. Docs that change: ARCHITECTURE, module docs, SDK README, DESIGN-SYSTEM, swagger.
9. Texts: English via `tr`, Italian in the catalog.

## 5. Acceptance criteria
- A pull reaches «done» in a test and on the bench.
- A real-shaped Google answer gives the code; without `state`, or with a wrong one, the automatic return is refused.
- With Gmail switched off the Email page says so and links to the page that switches it on.
- Without network: a wardrobe outfit never opened before opens, with its pictures; no page says «empty» for a failure.
- Every secret field seen full after a success and after a failure, in a real run.
- No text «try again in a minute» for an unknown cause.
