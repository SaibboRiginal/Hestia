# PROGRESS

- [x] Gemini on a fresh image: the library's new default version does not know the «…-latest» models of the default chains (PR #168)
- [x] Every button of every page (desk): 80 pages, about 2,300 things pressed, dialogs and menus included
- [x] Every button can be touched on the phone: 79 pages, nothing covered or outside the screen
- [x] Every widget in every size: 37
- [x] Every setting changed by hand, read back, put back: 185 normal, 147 technical
- [x] Bugs found fixed and tried again
- [ ] CI green, merged

## Bugs fixed (the ones that matter)
| What the owner saw | Cause | Where |
|---|---|---|
| Everything «not available» for 30–60 s when many calls arrive together | threads and database connections waiting for each other | Archive `database.py` |
| A house without an address placed near Turin, and left there | the missing value looked up as the word «None» | Scout `worker/extractor.py` |
| Settings and pages slow for seconds | every translated text read all the stored values five times | Themis `service.py` |
| «What do I have to do today» says nothing with a workout planned | only the calendar events were read | Chronos `agenda_today` |
| The live workout stopped on a warm-up set | a set without a load | Hercules `ui/today.ts` |
| «Download» of the training data always failed | choices passed by position | Metis `main.py` |
| Typing a note marked the routine | keys of the menu reached the chip under it | SDK `quicklog.ts`, Home strip |
| Raw English errors in the notices | message of the HTTP library passed on | WebUI controllers, Archive, Iris |
| Two development proposals for one trouble | area looked up per service | Argus |
| Widgets could not be moved on the phone | drag only | `dashboard-page` |

## Findings that are not bugs
- Microphone: the test browser has none; the page says so.
- «Already marked» for another day, an amount in letters, broken JSON: refused with the reason.
- Go over the emails, link Drive: no Google account on the bench; the page says what to do.

## To know for the next run
- On the first run the crawler pressed «Turn on» of the page Machines, which starts the public tunnel. Cloudflare refused it
  (no address was ever given) and the container was removed. Those calls are now stopped in the browser (`NEVER_SENT`).
- Not tried on the bench: a real mailbox, real Telegram, voice in and out, Home Assistant, Garmin, a real answer of the model.
