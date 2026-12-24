# SPEC — Three review rounds before 1.1.0

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat |
| **Status** | In progress |

## 1. Today (verified in code)
The review of the same day (`docs/work/2026-12-23-full-review`) fixed more than fifty faults, but it did not keep a list of
what was read, so nobody could say what was left out.

## 2. Goal
Three rounds, each starting from the code as the previous one left it, with a list of what was covered and what was not.

## 3. Scope and design
1. **Reading**: every module, file by file (`COVERAGE.md`).
2. **Contracts and limits**: what a module calls and what the other answers, times and time zones, data, two things at once,
   errors, empty and very long values.
3. **Running**: the whole system switched on, site and Telegram used, installation and update from 1.0.3, things that break.

Every fault gets a regression test where a test can catch it. Changes of design are not made here: they are asked.

## 4. Faults found
Numbered by round in the table; the final report counts them.

| # | Where | Fault | Fix |
|---|---|---|---|
| 1.1 | Argus | A slow start of the computer gave one Forge task per service (24 on the owner's PC) | waits for the start, retires what recovered |
| 1.2 | Argus UI | «1 h 60 min», days in English, module ids in a confirmation | texts through `tr`, rounding |
| 1.3 | Hephaestus | A repair could run twice, and held the lock while it ran | outside the lock, once |
| 1.4 | Hephaestus | Notices of a repair with ids and module names | plain words |
| 1.5 | Hephaestus | Rollback that clashes = error page; automatic one refused = wrong state | 409 with the reason, owner told |
| 1.6 | Hephaestus | Offered an older version as an update | compared with the tag installed |
| 1.7 | Hephaestus | `.env` with a key written twice: the wrong line was changed | the last active line |
| 1.8 | Hephaestus | Tunnel switched off while starting opened the door anyway | generation counter |
| 1.9 | Hephaestus | Forge tools could read `.env.*`; a pattern starting with «-» broke the search | closed, `-e` |
| 1.10 | Hephaestus | A window of Claude kept open after its hours were removed | withdrawn, and it can come back |
| 1.11 | Hub | Names with spaces or `#` cut in the routed address | encoded again |
| 1.12 | Hub | Invalid envelope = 500; a service off slowed everybody's tools | 422, short wait and pause |
| 1.13 | Shared | Big tool answers with nested lists were lost to the model (IndexError) | rewritten shortening |
| 1.14 | Shared | A tool over REST turned every refusal of its module into a 500 | status kept |
| 1.15 | Shared | A cut download counted as complete; a change during an evaluation lost | checked |
| 1.16 | MCP | Token checks stopped the other calls; failures not marked | thread pool, `isError` |
| 1.17 | Atlas | Did not start from its folder; port of Metis; browser closed before the page; address encoded; any scheme opened | see `hestia-atlas.md` |
| 1.18 | Atlas | `atlas_recipe` without a name gave 404 instead of the list | `POST /api/recipes/run` |
| 1.19 | Telegram | The button beside the message box was never set | right call |
| 1.20 | Kairos | «Review» shown for the car inspection | label |
| 1.21 | Every module | Wrong date or enormous number = 500, counted as a fault of the module | `input_errors.accept` |
| 1.22 | Every module | A file that does not exist = 500 | 404 |
| 1.23 | Hercules | A run with a wrong date was saved and then failed; an unknown file = error without a reason | checked before saving |
| 1.24 | Chronos | A paused rule ran at once when switched on again | `resumed_at` |
| 1.25 | Chronos | A one-off run by hand ran again at its time | done |
| 1.26 | Chronos | Taking back the skip of a one-off left it cancelled | back on |
| 1.27 | Chronos | A withdrawn rule never came back; an occurrence moved over 8 days vanished; impossible repetitions saved | fixed, refused |
| 1.28 | Archive | A message taken by a drain that stopped waited for ever | offered again |
| 1.29 | Archive | `DELETE /api/documents/prune` never reached; two drains could win the same message | order, compare-and-set |
| 1.30 | Archive | «Cheapest first» started from the houses without a price; «85 m2» read as 852 | unknown last, first number |
| 1.31 | Archive | Usage per day in UTC; reminders reset at every sync for times without a zone | local day, UTC |
| 1.32 | Hecate | Weather: error page without network, one candidate instead of five, every Japanese or Cyrillic place the same | fixed |
| 1.33 | Hecate | The hour of an event in UTC read as local time; after midnight «today» was yesterday | zone of the place |
| 1.34 | Gates | `check_english` read the packages of a started Atlas | `.venv` left out |
| 1.35 | Chronos, Archive | An event of several days was only on its first days; a whole-day one also on the day after | `ongoing`, midnight to midnight |
| 1.36 | Chronos | «In 2 hours» and «in 30 minutes» for a whole-day event, in the middle of the night | told the day before only |
| 1.37 | Chronos | «Tomorrow» for an event of the same evening; «in 30 minutes» when 10 were left | real distance |
| 1.38 | Chronos | Every day the events that entered the 120-day window were announced as new; also all of them when the calendar was unreachable at the start | `_seen_until` per provider |
| 1.39 | Chronos | The notice of a new event had the month in English and names with `<` broke it | shared format, escaped |
| 1.40 | Chronos | An event asked in chat was missing from the agenda until the next sync, then announced as new | sync at once, known |
| 1.41 | Chronos | The gap proposed for an overlap could end over the next event | rounded while searching |
| 1.42 | Chronos | The weekly message, moved to another day, was about the week almost over | the coming week |
| 1.43 | Chronos | Two changes within 5 seconds: only the first one's week was planned again | every week touched |
| 1.44 | Chronos | The notice before a birthday lost when the computer was off that day | `special_told` |
| 1.45 | Chronos | The mail of a routine lost when the assistant could not answer | tried again by the agenda |
| 1.46 | Chronos | Results of routines after midnight in the recap of the day before; kinds of special days and templates in English | local day, `tr` |
| 1.47 | Archive | Two writes at once could hide a row from the mirror of its module | one writer per store |
| 1.48 | Archive | A backup cut by a stop would have been uploaded as the newest one | written outside «pending» |
| 1.49 | Archive | Restoring an old copy refused when a migration changes the number of rows | compared before |
| 1.50 | Archive | A good copy marked as bad when Google did not answer | not marked |
| 1.51 | Every module | A list read while another request wrote could fail | copy of the rows |

## 5. Acceptance criteria
- Three rounds done, each with its fixes merged and the automatic checks green.
- `COVERAGE.md` says for every module what was read, what was run and what was not.
