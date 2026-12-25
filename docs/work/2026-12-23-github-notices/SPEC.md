# SPEC — GitHub notices: every unread mail checked and solved

| | |
|---|---|
| **Version** | 1.6 |
| **Source** | user via external chat |
| **Status** | Done |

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
  depend on the processor. shellcheck runs only on Linux, version fixed (Homebrew builds it from source on Intel: over 10 minutes). Not `continue-on-error`: it would hide a real failure.
- All workflows: actions on their current major version (Node 24).
- `tests.yml`, `governance-checks.yml`: token read-only; only the test job may write check runs (its report).
- `images.yml` runs only on a tag: its new action versions are tried at the next release.

### Security notes on main (71: 29 high, 42 medium)

The list on GitHub is not readable by the assistant (403): the same analysis (CodeQL 2.27.7, `code-scanning` suites) run on
a copy of the repository gives the same notes at the same lines.

| High | How many | What was done |
|---|---|---|
| Slow regular expressions | 14 | linear patterns or plain string reading (Plutus, Hercules, Echo, the fake model of the test bench) |
| Clear-text logging | 3 | Hermes logs how many fields; the one in the test bench was a false alarm on a name, renamed |
| Clear-text storage | 1 | the client secret no longer goes into the Google token file, which only Hestia's account can read |
| Weak hashing | 2 | statement rows sha256 (old rows still recognised); MCP tokens are random, false alarm on a name, renamed |
| Path from a typed value | 1 | a catalog opens only an existing language |
| URL checks in tests | 4 | exact comparisons |
| Browser: tags removed by pattern, weak random ids | 4 | `DOMParser`, `crypto.getRandomValues` |

Medium notes:

| What | How many | Fix |
|---|---|---|
| Text of an exception in an answer | 29 | `hestia_common.errors.why`: message kept when raised on purpose, only the kind for library errors; the rest in the log |
| Value of a request written in the WebUI log | 13 | `LogText.Line`: one line only |

### Last note before 1.1.0 (#99, came in with PR #182)
The path of a folder of the documents (`Calliope.folder_by_path`) is split on the separator alone, then the pieces are stripped.
GitHub follows only some of the ways a text comes in, so every pattern of the Python code was also tried on long runs of the
characters it mentions: the slow ones on text from outside (listing pages and mails in Scout, PayPal, documents, chat, voice, notices)
start only at the beginning of the run (`(?<!\d)`, `(?<!\s)`) or have a bounded length. Same results as before on random texts,
except a year next to a price («in 2024 350.000 €»), which was read as one number.

No new setting or endpoint.

## 4. Acceptance criteria

- All checks green on the PR, Mac included, and no «Node.js 20» warning.
- Test reports still published by the test job.

### Analysis before 1.1.0 (2026-12-24, after the three review rounds)
Whole main analysed again (4 languages): one new medium note, the raw error in the answer of Oracle's document search. The same in the
answers GitHub does not list: two of Oracle, Microsoft link (Hecate), entity search (Archive, it could carry the SQL), start of the
tunnel (Hephaestus), list of the exportable sections (Shared). All with `hestia_common.errors.why`.
