# SPEC — GitHub notices: every unread mail checked and solved

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Implemented |

## 1. Today (verified in code and on GitHub)

28 unread mail threads from GitHub (2026-11-27 → 2026-12-23):

| What | How many | State |
|---|---|---|
| Code security notes on PR #138, #142, #143 | 3 mails, 5 notes | already fixed in main: the texts, the regular expression and the log line they point at were changed |
| «Hestia Tests» failed | 16 | failures of commits still being worked on; the last commit of each PR is green |
| «Governance Checks» failed | 1 | docs missing in one commit, added in the next |
| «Installer» failed for a real reason | 2 | shellcheck SC2337 and the upgrade check: both fixed, later runs green |
| «Installer» failed with no error of ours | 6 | **open**: GitHub had no free Apple-silicon Mac for 15 minutes and closed the run as failed |

Every run also carries the warning «Node.js 20 is deprecated» for the actions used, and `tests.yml` /
`governance-checks.yml` do not limit the repository token (same note GitHub gave for `installer.yml` in PR #166).

## 2. Goal

No notice left open, and no more failure mails when nothing is broken.

## 3. Scope and design

- `installer.yml`: the Mac check runs on `macos-26-intel`. Same checks (bash 3.2, BSD tools); the script does not
  depend on the processor. Not `continue-on-error`: it would hide a real failure.
- All workflows: actions on their current major version (Node 24).
- `tests.yml`, `governance-checks.yml`: token read-only; only the test job may write check runs (its report).
- `images.yml` runs only on a tag: its new action versions are tried at the next release.

No change to the product: no module, setting, text or endpoint.

## 4. Acceptance criteria

- All checks green on the PR, Mac included, and no «Node.js 20» warning.
- Test reports still published by the test job.
