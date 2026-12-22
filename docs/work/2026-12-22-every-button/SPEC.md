# Every button, widget and setting of the site

| Version | Source | Status |
|---|---|---|
| 1.1 | User via external chat, 2026-12-22 («have you checked every widget, page, setting and single button?») | Implemented, waiting for CI |

## Goal
The acceptance run of the same day opened every page and pressed every Telegram action, but did not press every button of
the site. This one does: a program presses each thing that can be pressed, uses each widget in each size and changes each
setting, on desk and phone; what it finds is fixed.

## Scope
- `tools/cloud_test/flows_buttons.py`: areas `buttons`, `widgets`, `knobs` of `cloud_test.py flows` (asked by name only:
  long, and they change the data of the bench).
- Every bug found, everywhere the same cause appears, plus the ones seen by the bench session of the same day.
- Out: seasonal colours on buttons, the characters' strip, the new Today page (they wait for the owner's choice).

## Acceptance
- Each area ends without findings, or each finding is explained in PROGRESS.md.
- No new setting switch, no roadmap, texts through `tr`.
