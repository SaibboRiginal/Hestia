# Hestia — Master Test Index

> Each service owns its test plan at `Hestia-<name>/tests/TESTING.md`.
> This file is the cross-service index and execution order reference.

## Test Marker Reference

```
pytest -m unit          Fast mocked tests (no LLM, no network)
pytest -m llm_live --run-live   Real-model tests, not deterministic (local Ollama, or Gemini with ORACLE_KEY_GEMINI)
pytest -m api           FastAPI TestClient endpoint tests (no LLM)
pytest -m integration   Cross-service integration (Ollama + mocked Hub/Archive)
pytest -m format        Message formatting and output contract tests
```

Run everything: `pytest --tb=short -v` or `run-tests.bat`
Run critical only: `pytest -m "unit or api or format" --tb=short -v`

## Per-Service Test Plans

| Service | Test Plan | Priority |
|---------|-----------|----------|
| Oracle | [Hestia-Oracle/tests/TESTING.md](Hestia-Oracle/tests/TESTING.md) | 🔴 CRITICAL |
| Telegram | [Hestia-Telegram/tests/TESTING.md](Hestia-Telegram/tests/TESTING.md) | 🔴 CRITICAL |
| Athena | [Hestia-Athena/tests/TESTING.md](Hestia-Athena/tests/TESTING.md) | 🔴 CRITICAL |
| Hub | [Hestia-Hub/tests/TESTING.md](Hestia-Hub/tests/TESTING.md) | 🟡 HIGH |
| Archive | [Hestia-Archive/tests/TESTING.md](Hestia-Archive/tests/TESTING.md) | 🟡 HIGH |
| Hermes | [Hestia-Hermes/tests/TESTING.md](Hestia-Hermes/tests/TESTING.md) | 🟡 HIGH |
| Hecate | [Hestia-Hecate/tests/TESTING.md](Hestia-Hecate/tests/TESTING.md) | 🟡 HIGH |
| Chronos | [Hestia-Chronos/tests/TESTING.md](Hestia-Chronos/tests/TESTING.md) | 🟡 HIGH |
| Iris | [Hestia-Iris/tests/TESTING.md](Hestia-Iris/tests/TESTING.md) | 🟡 HIGH |
| Argus | [Hestia-Argus/tests/TESTING.md](Hestia-Argus/tests/TESTING.md) | 🟢 NORMAL |
| Hephaestus | [Hestia-Hephaestus/tests/TESTING.md](Hestia-Hephaestus/tests/TESTING.md) | 🟢 NORMAL |
| Scout | [Hestia-Scout/tests/TESTING.md](Hestia-Scout/tests/TESTING.md) | 🟢 NORMAL |
| Atlas | [Hestia-Atlas/tests/TESTING.md](Hestia-Atlas/tests/TESTING.md) | 🟢 NORMAL |
| Dummy | [Hestia-Dummy/tests/TESTING.md](Hestia-Dummy/tests/TESTING.md) | 🟢 NORMAL |
| Metis | [Hestia-Metis/tests/TESTING.md](Hestia-Metis/tests/TESTING.md) | 🟢 NORMAL |

## Installer (one-click setup)

CI `.github/workflows/installer.yml` on every change to the installers: shellcheck + `--dry-run` on Ubuntu and
macOS (Intel runner; also macOS's bash 3.2), Windows PowerShell 5.1 parse (file and as downloaded text; the script must stay ASCII) + `-DryRun`, also through
`irm | iex` (`HESTIA_INSTALL_DRY_RUN=1`, since iex takes no arguments; no `[ValidateSet]` in `param`, it breaks iex),
both in English (default) and Italian (`--lang it` / `HESTIA_LANG=it`),
`docker-compose.images.yml` in step with compose, generated secrets idempotent. A real install of the whole stack
runs by hand: Actions → Installer → Run workflow → «real_run» (builds main) or «published» (the latest release with its
ready-made images, like a new user: run it after every release) or «upgrade» (before a release: the published
version filled with data moves to the branch with images built from scratch; `from` = an older release to start from; also lists the libraries that changed and, in a browser, opens every page on
computer and phone, looks at the characters (they leave «Send» free) and lets an external AI in, `flows release`) or «raspberry» (the branch as the always-on home on an ARM machine without Docker and Ollama: the guided setup in a browser, every step once, the power cut twice; every
module but training on, Claude starts, it fits in 4 GB of memory, disk it takes; at the same time, on another machine, «reinstall»: removed with its data and installed again, nothing downloaded twice; it can also be started alone). Actions → Release images → «try» builds
every image for both architectures and publishes nothing; «test» with a branch publishes it as `<service>-test` (ARM only, no release), and
`install.sh --test BRANCH` installs it on a real Raspberry before the release. Actions → Update button: a home on a published version,
with data, updated only with its own button to the newest build, and back, on an ARM machine. Windows end to end (Docker Desktop, WSL2 reboot):
Marko. Satellites: Hub unit/api tests (`Hestia-Hub/tests/test_hub_nodes.py`: pairing, token, address check, relay
rewrite, satellite-first routing); a two-machine run (central + PC with `--join`) is Marko's. «Aggiorna Hestia»:
`Hestia-Hephaestus/tests/test_updater.py` (real git repos with tags, fake Docker: notes, restart only what changed,
way back on a failed health check, local work refused); a real update needs a first tag `v1.0.0`. Dossier:
`docs/work/2026-10-30-one-click-setup/`.

## The site alone, and how heavy it is (no Docker)

`tools/webui_bench/server.py` serves the built site (`npx ng build` in `Hestia-WebUI/frontend`) with made-up answers, on
http://127.0.0.1:8123: enough for the home, the characters and the effects (`EFFECT=snow TOPPING=snow GARLAND=lights PET=0`).
`node tools/webui_bench/speed.js [nobody|assistant|pet|both|falling|leaves|garland|snow]` measures it as a phone with a processor six times
slower: how busy the page is at rest, scrolling and writing, and the late frames. About a minute; run nothing else meanwhile.

`node tools/webui_bench/board.js [folder]` moves and resizes the blocks of the home and of the widgets page by mouse and by finger, reloads, and
says «ok» or what is wrong (half a minute; with a folder it leaves the pictures there).

## Cloud test bench (whole stack, no local PC)

Runs every service for real (WebUI .NET + Angular included) in a **Claude cloud session** or a **GitHub Codespace**,
then checks it like a user. Dossier: `docs/work/2026-10-19-cloud-test-bench/`.

```
python tools/cloud_test.py          # no argument: starts Hestia if it is off, prints the login link + a short Italian guide (also `help`)
python tools/cloud_test.py all      # prepare (Docker, base images, .env) + up (build, start) + check
python tools/cloud_test.py check    # again: health, Hub registry, smoke calls, WebUI screenshots
python tools/cloud_test.py start    # up + login link in .cloud-test/login.txt (Codespaces: automatic on every start)
python tools/cloud_test.py token    # login link (Codespaces forwards the port through a proxy → token needed)
python tools/cloud_test.py logs oracle · down
python tools/cloud_test.py flows [area…]   # real user flows end to end (after `all`)
```

- Output: `.cloud-test/report.md` + `.cloud-test/screens/*.png` (git-ignored).
- `flows` (`tools/cloud_test/flows.py`, dossier `docs/work/2026-10-19-bench-real-runs/`): areas hercules, hygieia, wardrobe,
  agenda, presence, settings, plugins, mcp, webui, transfer, life (new modules), house (the house hunt from the alert email to the notification, stand-in portals), telegram (every door, area and action of the bot against `tools/cloud_test/fake_telegram.py`), shell (Adesso, Scopri, chats, push), mail (an invented mailbox read by the real modules: the first month, purchases, expenses, read/archive/bin, pages on computer, tablet, phone), release (what a new version must show: every page on computer and phone, the characters drawn, an external AI allowed from the consent page) (none = all); report `.cloud-test/flows.md`, screenshots `.cloud-test/flows/`.
  Three areas run only when named, because they are long and change the data of the bench (run them last, with the fake
  model): `widgets` (every widget of Home added, saved and drawn in every size), `buttons` (everything that can be
  pressed on every page, in dialogs and menus too, for real; then on the phone, that each thing can be touched;
  `BUTTONS_PAGES="/home /p/scout/houses"` for some pages, `BUTTONS_MODE=press|reach`), `knobs` (every setting changed
  by hand, read back, put back). What they find: `.cloud-test/flows/buttons.json`, `knobs.json`.
  `telegram` needs the bot on the stand-in: `python tools/cloud_test/fake_telegram.py &` (port 18081), then the telegram
  service started with `TELEGRAM_BOT_TOKEN=123456:FAKE ALLOWED_USER_ID=4242 TELEGRAM_API_URL=http://<docker gateway>:18081`. `TELEGRAM_ONLY="words of the button"` presses only those actions. `KNOBS_UNSEEN=1 … flows knobs` changes only the settings the last run did not reach.
- `flows mail` (`fake_gmail.py`, `mail_samples.py`) needs Hecate started with `GOOGLE_API_URL=http://<docker gateway>:18082/`; the area starts the invented Gmail itself. The models are the fake one for the time of the flow, which answers as a good one: it tells nothing about the judgement of a real one (`MAIL_MODEL=real` keeps the stack's own).
  Chat steps use the fake LLM's scripted tools: a message with `#tool <name> {json}` makes it call that tool once.
- Brain: `GEMINI_API_KEY` (or `ORACLE_KEY_GEMINI`) in the environment (cloud environment variable / Codespaces secret,
  never in the repo) → every Oracle chain except `embedding` becomes a Gemini chain of four models (Flash-Lite
  first; the free tier gives each model about 20 requests a day, the chain moves on when one is out); otherwise
  `tools/cloud_test/fake_ollama.py` answers «[fake LLM] …». Same key, no stack needed: the real-model tests
  `python -m pytest Hestia-Oracle/tests -m llm_live --run-live -s` (`tests/live_llm.py`: provider, model list,
  pacing; `HESTIA_LIVE_PROVIDER`, `HESTIA_LIVE_MODEL`, `HESTIA_LIVE_PAUSE_SEC`).
  The bench overlay passes it to Oracle as `ORACLE_KEY_GEMINI` (Oracle reads only `ORACLE_KEY_<NAME>`): on the bench
  the secret keeps the name `GEMINI_API_KEY`; on the real stack the key goes in `Hestia-Oracle/app/.env` as `ORACLE_KEY_GEMINI`.
- Telegram starts only with a (test) `TELEGRAM_BOT_TOKEN`; Google/Microsoft OAuth needs a person in a browser.
- Claude cloud network: Docker Hub rate-limits (429) and Debian's apt servers are blocked, Ubuntu's are allowed.
  The script takes images from `mirror.gcr.io`, builds Ubuntu 24.04 stand-ins for `python:3.12-slim` and
  `dotnet/aspnet:9.0` (same Python 3.12, same .NET runtime) and layers the session's interception CAs
  (`/root/.ccr/ca-bundle.crt`) into the base images. Codespaces: official images, untouched.
- Start a Codespace: *Code → Codespaces → «…» → New with options* (4-core, `.devcontainer/devcontainer.json`); the
  page asks for the optional test secrets `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN` + `ALLOWED_USER_ID`, `GOOGLE_CLIENT_ID` +
  `GOOGLE_CLIENT_SECRET` (or set them once on GitHub → *Settings → Codespaces → Secrets*). Every start runs
  `cloud_test.py start` (output in `.cloud-test/start.log`, it waits up to 120 s for Docker); open the link in
  `.cloud-test/login.txt`. Ports stay private. «Docker is not installed» = the container was not built from
  the devcontainer: *Ctrl+Shift+P → Codespaces: Full Rebuild Container*. «Recovery mode» = the devcontainer failed to build
  (until 2026-10-22: the base image moved to Debian 13, where docker-in-docker does not install; now pinned to bookworm). No `.cloud-test` folder = the setup failed: see *Ctrl+Shift+P → Codespaces: View Creation Log*,
  or run `python tools/cloud_test.py start` in the terminal.
  Browser «ERR_INVALID_RESPONSE» on the link = the forwarded port talks HTTPS to the WebUI (plain HTTP): *Ports* tab →
  row 19015 → right click → *Change Port Protocol → HTTP* (the devcontainer now sets HTTP for 19015/19000).

## Setups that need Marko's devices (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`)

- **Garmin** (W4 B10): `pip` gets `garminconnect` with the Hecate image (`up-all.bat --build`). WebUI → Connections →
  Garmin (or Telegram «Link Garmin») → email + password (+ the code Garmin mails). Then
  «Read Garmin now»: yesterday's run appears in Allenamento → attività, the night in Cura di sé → diario (sonno).
- **Phone** (W4 Cindy 32): WebUI → Connections → Android phone → «Create the phone's key» (shown once); Tasker profile
  «Wi-Fi connesso/disconnesso» → HTTP Request POST `https://<tunnel>/api/gateway/phone/push`, header
  `X-Hestia-Phone-Token: <token>`, body `{"type":"state","wifi":"%WIFII_SSID","charging":%BATT_CHARGING}` (Wi-Fi names
  in Themis «Home Wi-Fi»); profile «Notification» of the bank app → body `{"type":"notification","app":"%an",
  "title":"%ntitle","text":"%ntext"}` → Spese shows a transaction to review. Telegram «Phone» shows the last state.
- **Voice** (W4 Cindy 10/17): Telegram → Voce → «Record my voice» (≥ 6 s); WebUI «Talk» with the TV on: the TV
  must not end in the transcript. «Parole» → add a name; after two corrections of the same word it is confirmed.
- **Spoken diary** (W4 B9): after the evening recap tap «Tell me about your day», send a voice note → Cura di sé → diario.
- **.NET WebUI build** (W7): never built in the cloud sessions (no `dotnet` there; the bench builds it in Docker).
  `up-all.bat --build`, then open the WebUI: new sidebar (Cerca, Parla, Conversazioni, Sistema), Home «Now»,
  Chat «History» + «Detta». The `changes` frame («Ho fatto … Annulla») and the origin label need the new
  `OracleEvent.items` / `origin` fields: a reply from a routine must show «Avviato da …».
- **Images / ComfyUI** (W5 A1): on the PC with the GPU start ComfyUI with `--listen 0.0.0.0`; WebUI → Connections →
  ComfyUI → address `http://host.docker.internal:8188` (same PC) or `http://<pc>:8188` → «Save and test» (version,
  video card, models). ComfyUI → your txt2img workflow → *Save (API Format)* → WebUI Immagini →
  Flussi → upload it as «generico». Then «Nuova immagine»: the job goes queued → running →
  done and Hermes says «Image ready». 
- **House / Home Assistant** (W5 A3): WebUI → Connections → Home Assistant → address + token (HA → profile →
  Security → Long-lived access tokens) → «Save and test». WebUI Casa shows the rooms; star a light → it appears as a Home chip and in Telegram Casa.
  Themis «You in Home Assistant» = your `person.*` → leaving home sets the presence.
- **Web Push** (W2/W7 C15): nothing to set (Hermes makes and saves its keys on the first start). WebUI Impostazioni → Personali → «Notifiche sul
  dispositivo» → Attiva (needs HTTPS or localhost). Close the tab, ask a reminder in 1 minute: the system notification
  opens the right page.
- **llama-server** (W1 D17, optional): `.gguf` in `LLAMACPP_MODELS_DIR`, `LLAMACPP_MODEL=<file>`, then
  `docker compose -f docker-compose.global.yml --profile llamacpp up -d llamacpp`; Sistema → Modelli shows the provider
  online and it goes first in the local chains.
- **Real Telegram** (all waves): every new area is in the menu (Scadenze, Persone, Alimentazione, Documenti, Immagini
  e aspetto, Casa, Oggi with /adesso and /scopri, Conversazioni with chat_tag/chat_list).

## Critical Regressions Log

> Any time a test is written because of a real user-facing bug, document it here.

| Date | Symptom | Test Added | Root Cause |
|------|---------|-----------|------------|
| 2026-10-19 | Coach plans the bodyweight as kg on an inverted row | Hercules `test_bodyweight_exercise_never_suggests_the_bodyweight_as_load` | Progression used the bodyweight-based load for every kind |
| 2026-10-19 | Self care suggests the AHA the evening after the retinol | Hygieia `test_after_a_retinol_evening_the_aha_says_not_today` | Steps done today sorted after the others, so the clash was never seen |
| 2026-10-19 | «Cosa mi metto … ufficio» ignores the occasion | Wardrobe `test_italian_labels_become_vocabulary_keys` | Occasions/styles saved and matched as labels, rules use vocabulary keys |
| 2026-10-19 | Chatting in the WebUI leaves the assistant «Waiting» | Oracle `test_webui_chat_counts_as_user_activity` | Presence pinged only when `notify_target` was set (Telegram) |
| 2026-10-19 | Coach/Self care sidebar entries show the «Info» icon | `cloud_test.py flows plugins` (icon check) | Plugin manifests used icons the WebUI did not draw |
| 2026-10-19 | *Mappa* shows WebUI and Hermes offline after 3 min; a Hub restart forgets them | Hermes `TestHubKeepalive` | Hermes started its keepalive only if every first registration failed; the WebUI had none |
| 2026-12-22 | A price drop on a known house was never seen, a house of an alert was lost when the model forgot it | Scout `test_daily_use.py`, `flows house` | The stored price won over the page's; only what the model returned was stored |
| 2026-12-22 | Listings read perfectly were thrown away as «blocked» | Atlas `test_a_listing_with_the_antibot_script_is_not_a_blocked_page` | The portals load the anti-bot script on every page |
| 2026-12-22 | «Do not disturb» answered ok and changed nothing | Chronos `test_the_owners_last_choice_wins` | A state picked by hand earlier stayed on top |
| 2026-12-22 | The wardrobe found nothing for Italian words | Wardrobe `test_search_in_the_owners_words` | Only the English labels were searched |
| 2026-12-22 | Pages failed now and then with 502/503 | `flows webui` | The Hub closed idle connections after 5 s, just as they were used again |
| 2026-12-22 | Everything «not available» for 30–60 s after many calls together | Archive `test_one_seat_each.py` | Threads waited for connections held by answers waiting for a thread |
| 2026-12-22 | The dataset export button always failed | Metis `test_export.py`, `flows buttons` | Choices passed by position to a function that takes them by name |
| 2026-12-22 | «What do I have to do today» said nothing with a workout in the week plan | Chronos `test_agenda_display.py` | The today route listed only the calendar events |
| 2026-12-22 | The site slowed down for seconds when many settings were read | Themis `test_themis_personal.py` | Every translated text read all the stored values five times |
| 2026-12-24 | A slow start of the computer became one development task per service | Argus `test_forge_proposer.py` | Services still starting were counted as fallen |
| 2026-12-24 | Big tool answers with lists inside lists lost to the model | Oracle, tests of `compact_output` | The shortening read an index past the end |
| 2026-12-24 | A paused rule ran at once when switched on again | Chronos `test_agenda_rows.py` | What fell during the pause was seen as late |
| 2026-12-24 | A message queued while Hestia stopped was never answered | Archive `test_chat_queue.py` | A taken item was never offered again |
| 2026-12-24 | A wrong date was an internal error in every service | Oracle `test_input_errors.py` | Nobody turned the caller's mistake into a 422 |
| 2026-12-24 | The surface on the next line became part of the price of a house | Scout `test_three_rounds.py` | The space between thousands matched a new line |
| 2026-12-24 | An email of houses never readable was sent to the model for ever; one whose house was not stored was marked read | Scout `test_three_rounds.py` | The count of the tries was cleared every time; a refused write was only counted |
| 2026-12-24 | Names in other alphabets or with accents became the same key | Hygieia, Wardrobe, Plutus tests | Keys made of `a-z0-9` only |
| 2026-12-24 | A number typed with words answered an internal error | Shared `input_errors`, module tests | `float()` on what a person typed |
| 2026-12-24 | A Word file, a scan or a sheet dropped in silence and answered as if it was read | Oracle `test_three_rounds.py` | The model that reads only text got the question without the file |
| 2026-12-24 | Documents of the Documents page never found from the chat | Oracle `test_three_rounds.py`, `test_oracle_ui_documents.py` | The search kept only the documents of the same conversation |
| 2026-12-24 | «I know nothing about you» with the store down; what the owner had set replaced by the defaults | Oracle `test_three_rounds.py` | A failed read was taken as an empty list |
| 2026-12-24 | The assistant without tools for two minutes when the Hub restarted | Oracle `test_three_rounds.py` | A failed call emptied the map of the modules |
| 2026-12-24 | A training plan built on words, weights that became zero, a session moved on the same day lost | Hercules `test_three_rounds.py` | Values of the caller used as they came |
| 2026-12-24 | Pages of any site could call the modules from the browser | Oracle `test_web_origin.py` | CORS with `*` and no check of where a script runs |
| 2026-12-24 | A mail without a date broke the Email page and was taken again at every turn | Iris `test_letters.py` | No date = older than everything |
| 2026-12-24 | A tool remembered from the conversation, of an area not opened by this message, was «Unknown tool» | `Hestia-Oracle/tests/test_open_module.py` | Only the tools of the opened areas were looked up |
| 2026-12-24 | An alert turned off could not be turned on again from Telegram | `Hestia-Telegram/tests/test_review_rounds.py` | The list held only the alerts already on |
| 2026-12-24 | Reminders and runs were lost moving to a new PC | `Hestia-Chronos/tests/test_agenda_transfer.py`, `Hestia-Hercules/tests/test_review_rounds.py` | Kinds added after the export was written, no test compared the two lists |
| 2026-12-24 | `up-all` on an installed release rebuilt every module, on a satellite started the whole home | `.github/workflows/installer.yml` (up-all.bat with a stand-in Docker) | It ignored how Hestia had been installed |
| 2026-12-24 | `up-all.bat` stopped with «cannot find the batch label» for a month; the Raspberry stack could not be built | `tools/governance/check_launchers.py` | No test starts a launcher: three sections were cut out unseen |
| 2026-12-24 | A repeating rule moved in the agenda went on running at the old hour | Chronos `test_review_rounds.py` | The hour inside the repetition was not moved with the start |
| 2026-12-24 | An address of Hestia ending with «/» never connected Claude, in silence | `claude plugin test claude-plugins/hestia` | `<address>/mcp` became `//mcp` |
| 2026-12-24 | «1.250*2» was 2,5 in the search box | WebUI `quick-answers.test.mjs` | Thousands separator read as a decimal point |
| 2026-12-24 | With the storage off: «nothing planned», «no notifications», «never a recap», «no negative rating» | Chronos, Hermes, Athena `test_review_rounds.py`, `test_diary.py`, Metis `test_review.py` | A failed read became an empty list: it is an error now |
| 2026-12-24 | A new notification must go out even when the storage is off | Hermes `test_review_rounds.py` | The check on duplicates is skipped |
| 2026-12-24 | A service that does not answer was a 500 of who asked | Hercules `test_three_rounds.py` | `Hub.ok` raises the module's own error |
| 2026-12-24 | A routine finished without its answer, a notice not delivered, counted as told | Chronos `test_review_rounds.py` | Told only once it is delivered |
| 2026-12-24 | A restore without its pictures lost them in silence | Wardrobe `test_transfer.py`, Hygieia | The export says which pictures are not inside |
| 2026-12-24 | A restart lost the assistant's commitments and the day's counters | Athena `test_review_rounds.py` | Kept in Archive |
| 2026-12-24 | Dollars added to the euros; the balance of a statement read as the amount | Plutus `test_plutus.py` | One currency per total; the balance is recognised by its sum |
| 2026-12-24 | A position, a contact, a sticker got no answer; one unreadable update stopped the bot | Telegram `test_review_rounds.py` | Every kind has its handler; updates are read one by one |
| 2026-12-24 | A preference never changed never lost importance; an old one could disappear | Athena `test_consolidator.py`, Oracle `test_three_rounds.py` | Age from its birth, a floor, importance read by Oracle |
| 2026-12-22 | A note typed with spaces marked the routine by itself | `flows buttons` | The keys of the menu reached the chip under it |
| 2026-12-22 | One trouble seen by two services became two development proposals | Argus `test_forge_proposer.py` | The area already covered was looked up per service |
| 2026-12-22 | After a start of the whole system the chat said «Unknown tool» for a minute and Telegram kept only some actions | MCP `test_a_list_with_silent_modules_is_read_again_soon` | The Hub kept the empty answer of modules still starting, nobody told the clients when they were ready |
| 2026-10 | Google OAuth always failed (`Error 400 invalid_request`) | Hecate 7.13–7.25 | OOB redirect blocked by Google since 2023 |
| 2027-01-01 | Mails from «a@b <a@b>» (PayPal) reached nobody | Iris `test_dispatch.py`, `flows mail` | The standard reader refuses an address used as name without quotes |
| 2027-01-01 | The past mails were lost when Google was linked after the rules were told | Iris `test_past_mails_stay_owed_until_the_mailbox_was_read` | The look back was tried once only |
| 2027-01-01 | A mail out of the bin was nowhere to be seen | Hecate `test_read_archive_and_bin`, `flows mail` | Gmail gives back the mail without the inbox label |
| _first entry TBD_ | LLM returns `**bold**` instead of `<b>bold</b>` | Telegram 2.1.1, Oracle 1.8.13 | Format contract not enforced on all paths |
| _first entry TBD_ | Tool not called for calendar query | Oracle 1.8.1 | Agent loop pattern matching failed |
| _first entry TBD_ | "non voglio notifiche" not persisted | Oracle 1.8.6, 1.4.2 | Control extraction not triggered |

## Execution Order (Priority)

1. **Oracle** — unit tests first (agent_loop, chat_classifier, memory_intent)
2. **Telegram** — message format is the most user-visible path
3. **Oracle** — live LLM tool-calling (requires Ollama)
4. **Telegram** — all user paths (bot handlers, commands, formatters)
5. **Athena** — proactive cognition tests
6. **Hub → Archive → Hermes** — core infrastructure
7. **Hecate → Chronos → Iris** — gateway services
8. **Argus → Hephaestus** — organ services
9. **Scout → Atlas → Dummy** — domain/support modules
10. **Governance** — `python tools/governance/precheck.py`: every CI governance gate (docs sync, contracts,
    icons, Hub tags, expected test files, Telegram) in seconds, before pushing

11. **A model against the whole Hestia** — in a separate checkout: `python tools/model_bench/test_copy.py up --llm <address>/v1`
    (a second Hestia with made-up data, usual ports + 10000), then in `tools/model_bench`: `python chats.py seed`,
    `python chats.py run <name>` (every area; `--set long` = 12 whole jobs over 74 messages, `--set short` = one thing at a time; answers saved to be read); `test_copy.py down` ends it

---

_Each service's `tests/TESTING.md` is that service's single source of truth for test status._
_Update the per-service file with every test change — not this index._
