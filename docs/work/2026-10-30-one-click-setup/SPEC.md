# One-click setup: Hestia installs, configures and updates itself on Windows, Linux and macOS

| | |
|---|---|
| **Version** | 2.40 |
| **Source** | user via Project thread (Marko 2026-10-30: «possiamo fare un setup in one click per windows e linux e mac os? che fa letteralmente tutto con fallback e no fail? magari si puo pensare che hestia si costruisce da sola? si mette su da sola ma essendo su docker magari non so se ha accesso al host?») |
| **Status** | Approved by Marko 2026-10-30 («principale è Windows e linux. mac os solo se semplice. rendilo facile da configurare tutte le parti importanti e necessarie come oracle ovviamente») — implemented (all phases on main; Marko real run pending) |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code, main `1e8bc9b`)

- **Windows only, by hand.** `up-all.bat` checks that Docker answers, creates `hestia_net`, runs
  `docker compose -f docker-compose.global.yml up -d [--build]`. `make_env.bat` makes a venv with `py -3.12`.
  `up-rpi.bat` for the Pi. No `.sh` equivalent for Linux/macOS (only `Hestia-Atlas/run_host.sh`).
- **Prerequisites are the user's job**: Docker Desktop, git, Python 3.12 (for `tools/init_env.py`), Ollama on the
  host (`OLLAMA_URL=http://host.docker.internal:11434`, compose line 133), NVIDIA driver for the optional
  `llamacpp` profile.
- **`.env` by hand**: `tools/init_env.py` copies every `.env.example`; then the user edits `TELEGRAM_BOT_TOKEN`,
  `ALLOWED_USER_ID`, `HESTIA_DB_PASSWORD` (default `super_secret_local_password`!), keys of cloud models, Google
  OAuth… (`docs/SETUP.md`). Nothing generates random secrets.
- **Hestia already has a hand on the host's Docker**: `hestia_hephaestus` mounts `/var/run/docker.sock` (rw) and the
  repo at `/repo` (Forge merges and restarts `hestia_<svc>`); `hestia_argus` mounts the socket read-only (logs) and
  the immune system restarts a module that stays down. So "Hestia rebuilds itself" exists in part already.
- `tools/cloud_test.py` already knows how to prepare Docker + `.env` + build + health check in a cloud session or
  Codespace: useful code to reuse, and a free test bench for the installer.
- No first-run wizard in WebUI or Telegram.
- **Two-node topology already exists** (`docs/ARCHITECTURE.md` «Core Topology»): an always-on node (Raspberry Pi,
  `docker-compose.rpi.yml`: Hub, Archive with external Postgres, Oracle, Telegram, Hecate, Hermes, Themis…) and a
  best-effort high-power PC (domain modules, Metis, Echo, Ollama). Joining a PC to the Pi today = editing
  `HUB_API_URL` and friends by hand; the Hub map already shows each instance's `node`.
- **Every image is built locally** (only `pgvector` and `swagger-ui` are pulled): a first `--build` of the whole stack
  (.NET + Angular + ~30 Python services) takes a long time.
- **Downloads are scattered and invisible**: Ollama models (`ollama pull` by hand), Echo voice models from
  huggingface.co (`Hestia-Echo/app/core/standards.py`), `.gguf` files for llama-server put in `./models` by hand.

## 2. Can it be done? (the honest answer)

| Question | Answer |
|---|---|
| One click on Windows, Linux, macOS? | **Yes, almost.** One command (or one double-clickable file) does everything. The limits are the OS's, not ours: the **admin password once**; on Windows a **reboot** if WSL2 was missing (the installer resumes by itself after it); on Windows/macOS Docker Desktop wants its **licence accepted the first time** it opens. |
| "No fail"? | **No silent fail.** Nobody can promise success without internet, with virtualization off in the BIOS or a full disk. What we promise: every step checks before acting (idempotent), retries with backoff, has a fallback, saves where it got to, and rerunning the same command resumes/repairs. If it really cannot go on it stops with **one sentence saying the one thing to do** (e.g. «attiva la virtualizzazione nel BIOS»). |
| Can Hestia install itself, from inside Docker? | **Not the first time**: a container cannot install Docker (it needs Docker to exist). So a small script on the host is unavoidable for the bootstrap. |
| After that, can it build/configure/update itself? | **Yes.** Hephaestus already has the Docker socket and the repo: it can pull updates, rebuild, health check, roll back. Ollama models can be pulled through Ollama's own API from a container (`/api/pull`), no host access needed. |
| Does it have host access? | Through the Docker socket it has **Docker** on the host, which is equivalent to root. That is why we **do not give it to any new container**: it stays only on Hephaestus (rw) and Argus (ro), as today. Things that truly live outside Docker (installing Docker/Ollama/drivers) stay in the host installer, run by the user. |

## 3. Goal

Like setting up a new Mac or Android phone: **little, and right away**. A person with a fresh PC (or Pi) types one
line or double-clicks one file, says yes to the admin prompt, and **within a few minutes** is in the browser on a
guided full-screen setup that decides and configures everything, one question per screen, with the recommended
answer already selected. Heavy downloads (images, models) run in the background while you answer, with a visible
list that keeps track of each one. The same setup handles the three roles: everything on one PC, the always-on
home core (Pi), or a **satellite** that joins an existing Hestia from elsewhere. From then on nothing is edited by
hand and Hestia updates itself.

## 4. Scope and design

**Priorities (Marko 2026-10-30):** Windows and Linux are the main targets and must be solid. macOS only where it
stays simple: Homebrew + Docker Desktop + Ollama, no Colima, no special cases; if something is missing it says what
to install and stops. Every important part (above all **Oracle**) must be easy to configure from the setup.

### 4.0 Roles of a machine (asked once, first screen after the language)

| Role | What runs there | When |
|---|---|---|
| **Tutto qui** (default on a PC) | the whole stack (`docker-compose.global.yml`) | one PC, simplest |
| **Casa centrale, sempre accesa** (default on a Pi / ARM with ≤ 8 GB) | the always-on core (`docker-compose.rpi.yml` set) + local Postgres or an external one | Pi or mini PC that never sleeps |
| **Satellite** | only the heavy or local things: Ollama/llama-server, Echo, Metis, domain modules, Atlas | a PC with a GPU, a laptop, a second house; can be off |

- **Joining a satellite** («Collega a una Hestia esistente»): the central shows in Sistema → *Dispositivi* a
  **pairing code + QR** (valid 10 minutes); the satellite's setup asks the code, finds the central on the LAN
  (mDNS `_hestia._tcp`) or takes its address (LAN IP or the Cloudflare hostname when remote), and receives a
  per-device join token. From then on its modules register in the central Hub with that token, and the central's
  Hub routes to them; when the satellite is off its modules simply show offline (the existing «Non disponibile»
  path, nothing new).
- *Dispositivi* page on the central: every machine with role, online/offline, last seen, what runs there, its
  downloads; «Scollega» revokes the token.
- The role can be changed later from the same page (Hephaestus on that machine switches the compose set, data
  stay).
- Out of v1: running two centrals, moving the database from a PC to a Pi automatically (it is the existing
  export/import `.hestia` + backup flow, linked from the page).
- **As built (v2.5, P5):** the page is **«Macchine»** (Sistema → Macchine; «Dispositivi» already is the page of
  phones and watches). The central shows the code and the one-line command for the satellite (`install.sh --join
  CODE --central IP` / `install.ps1 -Join CODE -Central IP`); the satellite's installer joins, writes
  `HUB_UPSTREAM_URL`/`HUB_NODE_TOKEN`/`HUB_NODE_ADDRESS` in the root `.env` and starts only `hub` (relay mode),
  `echo`, `metis`; Ollama listens on the LAN. Its Hub forwards everything to the central and registers its modules
  at `<LAN IP>:<port>` with the token; a satellite instance answers first, the central's own copy is the fallback.
  «Usa la sua scheda video» points the brain's local provider at the satellite's Ollama. **Casa centrale** = the
  global set without voice and training (not the rpi compose: same images, same WebUI). Role change = rerun the
  installer with `--role` (data stay). Not built: QR, mDNS discovery (the command carries the address), role
  switch from the page, a satellite's downloads on the page (flagged to Marko).
- **Da fuori casa (v2.6, P5b):** a Cloudflare *quick* tunnel (no account): Hephaestus creates/starts/stops the
  `hestia_tunnel` container through the Docker API (not in compose, so nothing opens Hestia to the internet unless
  the user says so), from the setup screen «Usare Hestia fuori casa», the Macchine page or Telegram. The WebUI learns
  the address from the tunnel and requires the token on it. The fixed-address named tunnel stays
  `cloudflare-tunnel.bat` + `.env` (setting it up from the page is not built).

### 4.1 Host installer (bootstrap) — `install.sh` (Linux + macOS) and `install.ps1` (Windows)

How you start it:

- Windows: `irm https://raw.githubusercontent.com/SaibboRiginal/Hestia/main/install.ps1 | iex` in PowerShell, or
  double-click `Installa-Hestia.cmd` (downloaded from the README; it only launches the `.ps1` with
  `-ExecutionPolicy Bypass`).
- Linux / macOS: `curl -fsSL https://raw.githubusercontent.com/SaibboRiginal/Hestia/main/install.sh | bash`;
  macOS also `Installa Hestia.command` (double-click).
- Same script for: first install, repair (`--repair`, also the default when it finds an install), update
  (`--update`), uninstall (`--uninstall`, keeps data; `--purge` deletes them after a typed confirmation).

Steps (each one = check → act → verify, 3 tries with backoff 2/4/8 s, then the fallback, then stop with a clear
sentence). State in `<install dir>/.hestia-install/state.json` + log `install.log` (no secrets in either).

| # | Step | Windows | Linux | macOS |
|---|---|---|---|---|
| 0 | Preflight: OS/arch, RAM ≥ 8 GB (warn), disk ≥ 30 GB free, internet, virtualization, ports 19000-19030/5432 free (a busy port names what holds it; another Hestia's containers are offered to be stopped) | ✔ | ✔ | ✔ |
| 1 | git (fallback: download the zip of `main`, switch to git later) | winget `Git.Git` → direct installer | apt/dnf/pacman/zypper | `xcode-select --install` → Homebrew |
| 2 | Docker | WSL2 (`wsl --install`, reboot + resume via RunOnce) → winget `Docker.DockerDesktop` → direct installer | `get.docker.com` → distro package; add user to `docker` group | Homebrew cask (else: «installa Docker Desktop da docker.com e rilancia») |
| 3 | Start Docker and wait until `docker info` answers (up to 5 min, progress shown) | ✔ | systemd | ✔ |
| 4 | GPU: detect NVIDIA; Linux installs `nvidia-container-toolkit`; none = CPU + cloud models (said once, not an error) | driver check | ✔ | Metal via native Ollama |
| 5 | Ollama on the host (native, so Mac uses Metal and Windows the GPU without extra setup); no model downloaded here (v2.28): the setup downloads only what the owner picks | winget `Ollama.Ollama` | official `install.sh` | Homebrew → app |
| 6 | Hestia: clone into `C:\Hestia` / `~/Hestia` (asks only if it exists and is not Hestia) or `git pull` | ✔ | ✔ | ✔ |
| 7 | `.env` files: `tools/init_env.py` run **inside** a throwaway `python:3.12-slim` container (no Python on the host); random `HESTIA_DB_PASSWORD`, `WEBUI_SECRET_KEY`, `WEBUI_ADMIN_SECRET`, `WEBUI_ICS_KEY` generated only where empty | ✔ | ✔ | ✔ |
| 8 | `hestia_net`; **pull ready images** from `ghcr.io/saibboriginal/hestia-<svc>` (amd64 + arm64, built by CI for every **release**, §4.4); the installer takes the latest release; local `docker compose build` only as fallback (retry per service, then `--no-cache` for the one that failed) | ✔ | ✔ | ✔ |
| 9 | Start the **minimal set first** (Hub, Archive + DB, Themis, Hephaestus, WebUI): about 1–3 minutes on a normal connection | ✔ | ✔ | ✔ |
| 10 | Open the browser on `http://localhost:19015/benvenuto` and add a desktop shortcut «Hestia». The rest is pulled and started by Hephaestus **in the background** according to the role chosen in the wizard | ✔ | ✔ | ✔ |

- Prebuilt images make the first start fast and the same on every machine; a developer machine (Forge) still
  builds locally from its worktree, so self-development is unchanged.
- Docker Desktop and Ollama set to start at login; containers already have `restart: unless-stopped`, so after a
  reboot Hestia comes back alone.
- `up-all.bat` stays (Marko's habit) and gets a twin `up-all.sh`; both become thin wrappers of the same logic.
- What the installer never does: write personal data or tokens, touch an existing `.env` value, delete data
  without `--purge` + typed confirmation, disable antivirus/firewall.
- Not in v1: signed `.exe`/`.pkg` installers (code signing costs money; the `.cmd`/`.command` launchers cover the
  double-click). Can wrap the same scripts later.

### 4.2 Guided setup «Benvenuto» (WebUI, macOS/Android style, replaces editing `.env`)

Style: full screen, one question per screen, big choices with the **recommended one preselected** («Consigliato»),
progress dots on top, «Indietro» always possible, «Più tardi» on every optional screen (it comes back as a card in
Home, not as a nag). Works on the phone too, so it can be done from the sofa via the LAN address. Every answer is
saved immediately: closing the browser and coming back resumes on the same screen. Downloads start **as soon as an
answer makes them needed**, not at the end.

1. **Lingua e nome**: language, how Hestia calls you, time zone (detected).
2. **Questo dispositivo**: role (§4.0), with the hardware it detected in plain words («Scheda video da 16 GB:
   ottima per i modelli locali»). Satellite → pairing code screen, then jumps to step 8.
3. ~~**Account**~~ (v2.3: dropped — the WebUI has no accounts: the home network opens without a token, from outside
   the token comes from Telegram `/webui_token`).
4. **Cervello (Oracle)** — the most important screen, built so that a non-technical person gets a working brain in
   one or two taps, and an expert can still go to Modelli later:
   - **Ricetta** (one big choice, preselected by hardware): «Sul tuo computer» (local only) · «Nel cloud» · «Tutti e
     due» (local first, cloud when the local one is busy/off; default with a GPU ≥ 8 GB) · «Abbonamento Claude»
     (Claude Pro/Max via `claude setup-token`, optional brain mode esterna).
   - **Local** (v2.11): the models come from the programs on the PC, never from a list of Hestia's: Oracle asks the
     usual port of Ollama (11434), LM Studio (1234), Jan (1337), llama.cpp (8080) and vLLM (8000) on the host and
     shows, program by program, the models each has (Ollama also says size and quantization: a warning only on
     those bigger than the video card; they can still be chosen). A program picked for the first time becomes a
     provider block (`openai` type, its address), so in Modelli every program is a block with its own models and
     any of them can go in a chain. Nothing found: links to install Ollama (Hestia then downloads the model by
     itself) or LM Studio, «Cerca di nuovo». A small suggested list per tier stays only for an empty Ollama.
     «Avanzate»: the memory's (embedding) model, from the embedding models the programs have.
   - **Cloud**: one card per provider (Gemini — free key, link to Google AI Studio; DeepSeek; Claude API; Claude
     subscription), configured inside its own card: paste the key, «Prova» reads the service's model list with the key
     (no tokens spent) and says «funziona» or the reason in plain words, then the model is picked from the
     service's own list (Gemini `models.list`). A model that disappeared never blocks: the key still counts as
     working and the user picks another; on apply a retired default is replaced by a listed one. Keys go to
     `Hestia-Oracle/app/.env` as `ORACLE_KEY_<NAME>` through the Hephaestus setup endpoint, then Oracle restarts.
   - **Result**: the setup writes `oracle.providers`, `oracle.chains` (veloce, potente, codice, visione, embedding
     with the steps in the chosen order) and `oracle.usecases`, and shows it in one sentence: «Ti risponde Qwen sul
     tuo PC; se non c'è, Gemini Flash.» A last «Prova il cervello» sends one real chat message.
   - Embedding: always one model (vectors must stay comparable), changed only from «Avanzate»; the setup warns that
     changing it re-indexes the memory.
   Choices become Themis values (the user is the one choosing, so no extra confirmation).
5. **Voce** (optional, v2.14 the same cards as the models): per direction one local engine (one list of every local engine's models or voices, with a line on what each engine is: Kokoro natural, Piper light), then optionally cloud services in order through `setup-services` (key, list read with it, voices/models preselected, more than one as fallbacks); «Conferma» writes those steps first in `echo.chains`, the others kept; the local Echo models (Hugging Face) go in the download list. Cloud brain services (v2.14) work the same: a working key closes the card with several models preselected in order (`recommended`), «Cambia» to change them; the memory's model is chosen like the chat model. v2.15: «local» = in the house: the brain and voice catalogs also look on other computers of the home network the user names (`hosts`), a found program becomes a block with its address; Echo also finds Speaches/LocalAI and Wyoming servers; with nothing at home the memory uses the cloud service's embedding model.
6. **Telegram**: paste the BotFather token, «Prova» checks it; then the screen shows a one-time code «scrivi questo
   codice al bot»; the bot, in setup mode, answers only to that code and gives the setup the sender's id → no need
   to know your own Telegram id. `ALLOWED_USER_ID` stays fail-closed for everyone else.
7. **Account esterni** (optional): Google Calendar/Gmail with the existing Hecate OAuth flow; Garmin, Home
   Assistant, ComfyUI as «collega più tardi» links.
   **Da fuori casa** (optional): remote access to the WebUI through a Cloudflare tunnel run as a container (compose
   profile `tunnel`, no host install): quick address now, fixed address explained in one screen.
8. **Backup** (optional): passphrase, shown with «salvala nel tuo password manager».
9. **Quasi pronto**: the download list (§4.3) and every module's health in plain words; «Inizia» is active as soon
   as the minimum works (one brain reachable), even if big models are still downloading: chat uses the
   cloud or says «il modello locale arriva tra ~8 min».

Where secrets go: env stays the home of secrets (rule). The wizard sends them through the Hub to a **small setup
endpoint of Hephaestus** (it already owns `/repo` and the Docker socket): it writes **only whitelisted keys** into
the right `.env`, never echoes them back, then restarts only the affected container and waits for its health.
Every write logs `event=setup_secret_set key=<name> service=<svc>` (never the value). After setup is complete the
endpoint accepts writes only from a logged-in admin (Impostazioni → Sistema → «Chiavi e collegamenti» reuses the
same screen, so changing a key later is also not a `.env` edit).

**What P3 built (v2.3).** Screens: Benvenuto (hardware in plain words) → Ricetta → Locale / Cloud («Prova») /
Claude token → Cervello pronto (summary + downloads) → Telegram (token + one-time code) → Backup → Account esterni
(links: «collega Google Calendar» to the bot, Dispositivi page) → Quasi pronto. Moved: **Voce** (step 5) to P4 with
the Download page (the Echo models are downloads); **Da fuori casa** (tunnel container) to P5 with satellites (both
are about reaching Hestia from elsewhere); **Lingua e nome** (step 1) is not built: Hestia speaks Italian, there is
no personal setting for the name or the time zone today, and the name is learnt in chat — flagged to Marko.
Telegram parity: the setup stays in the browser on purpose (tokens and keys must not travel in a chat); Telegram
takes part through the one-time code.

### 4.3 Downloads that keep track of themselves — «Download»

- One list of everything Hestia downloads, in Sistema → **Download** (and in step 9 of the setup): Docker images,
  Ollama models, Hugging Face files (`.gguf`, Echo voices), with size, progress, speed, ETA, machine (central or
  which satellite), state (in coda · in corso · in pausa · fatto · errore → «Riprova»).
- Resume after interruptions (HTTP range / `ollama pull` resumes by itself), retry with backoff, disk space checked
  **before** starting («servono 9 GB, ne hai 6: libera spazio o scegli il modello più piccolo»), checksum for
  Hugging Face files, pause/cancel, delete a model to free space.
- Owners stay the modules (R1): Oracle downloads its models (Ollama `/api/pull`, `.gguf` for llama-server), Echo its
  voices, Hephaestus the images. A small shared `hestia_common.downloads` gives them the same job format
  (`id, what, source, size, done, state, error`) and endpoints `GET /api/downloads`, `POST /api/downloads/<id>/
  {pause,resume,cancel,retry}`; the WebUI page aggregates them through the Hub. Downloads registered in the Hub tag
  vocabulary like every new endpoint.
- Finished or failed downloads go to Notifiche (silent when the user is on the page).
- Hugging Face: public models need no account; a token (`HF_TOKEN`, a secret) is asked only when a gated model is
  chosen.

**What P4 built (v2.4).** `hestia_common.downloads` (job format, HTTP resume, disk check, sha256, retries, persisted
jobs, pause/resume/retry/cancel/remove, notices for failures and finished downloads over 200 MB); Oracle's Ollama
models and Echo's Whisper/Piper/Kokoro/voiceprint files go through it; WebUI page `/download` (button in Sistema)
and the setup's «Voce» screen (queues the voices); Telegram tools `modelli_download`, `modelli_scarica`,
`voce_download`, `voce_scarica`. Moved: Docker images to P6 (the updater pulls them), the «machine» column to P5
(satellites). Not built: `.gguf` downloads for llama-server (Oracle has no llama-server download path yet) and the
«silent while on the page» notice rule (notices are already only for failures and big downloads) — flagged to Marko.

### 4.4 Hestia updates itself — «Aggiorna Hestia»

- **Versions = GitHub releases.** A tag `vX.Y.Z` on `main` (semantic versioning: major = breaking change for an
  install, e.g. a manual step; minor = new features; patch = fixes) triggers a CI workflow that builds the images
  as `:X.Y.Z` and `:latest`, and creates the GitHub Release with notes taken from the root `CHANGELOG.md` lines since
  the previous tag. Each merge to `main` also publishes `:edge` images. First release: `v1.0.0` when this work is
  merged and Marko's real run is ok.
- **Channel** (Themis setting `hephaestus.update.channel`, a tunable, not a switch): `stabile` = releases (default
  for every install made by the installer) · `novità` = every merge to `main` (`edge`). Marko's development PC can
  stay on `novità`.
- Hephaestus checks for a newer release (GitHub API `releases/latest`, or `origin/main` on `novità`) once a day as
  an **agenda job** (Chronos rule, user-editable) and, if there is one, Hermes asks «È uscita Hestia 1.3.0: N
  novità. Installo?» with the release notes in plain words. A major version also says what changes for you.
- On yes: `git checkout vX.Y.Z` (or `git pull` on `novità`) in `/repo`, `docker compose pull` of **only the services
  whose image changed** (local build as fallback), health check, automatic rollback to the previous version on
  failure (same machinery as the Forge deploy). Local Forge work is never lost: if the repo has local commits it
  asks instead of forcing.
- Sistema → *Aggiornamenti* shows the installed version on each machine (central + satellites), the available one,
  the history and «Torna alla 1.2.0». Satellites follow the central's version (same release everywhere, so the Hub
  contract always matches).
- Also a button in Sistema and a Telegram command. Host-side things (new Docker/Ollama version) stay with the
  installer's `--update`, which the notice suggests when needed.
- **As built (v2.32):** new container settings in the compose file (comments aside) cannot be applied from inside: the
  final notice asks for the installer with `--update`. A stored choice an update renamed or removed counts as not set
  (Themis gives the default). After every release: Actions → Installer → «published» installs it like a new user.
- **As built (v2.33):** files Hestia writes in the repo folder belong to the owner of the folder; on Linux the installer gives
  back to the user what root left there (data folders excluded) before touching code and compose. Before a tag: Actions →
  Installer → «upgrade» (published release with data → branch, images from scratch, then `flows release` in a browser: every page on computer and phone, characters, consent page). «raspberry» installs the branch as the central home on an ARM machine checks that Claude starts there and that everything fits in the memory of a 4 GB Raspberry Pi, started again as after a power cut; Release images with `try` builds every image and publishes nothing.
- **As built (v2.7, P6):** versions come from `git fetch --tags` (no GitHub API, no token); notes are the root
  CHANGELOG lines between the versions, rewritten in Italian by Oracle. No `:edge` images: channel `novità` builds
  the changed images locally. Satellites are not updated from the central (they run no Hephaestus): rerun the
  installer there, as the page says. An image change of Hephaestus itself is left to the installer. The page shows
  only this machine's version (flagged to Marko).

### 4.5 Tests

- CI: `shellcheck install.sh`, PowerShell parse + `-DryRun` on `windows-latest`, `install.sh --dry-run` on
  `ubuntu-latest` and `macos-26-intel` (Apple-silicon runners are often not available: the run failed after a 15-minute wait).
- Real run of `install.sh` end to end on `ubuntu-latest` (Docker available) and in the cloud bench.
- Unit/api tests for the Hephaestus setup endpoint (whitelist, no value in logs/responses, restart called) and the
  self-update (changed-folder → services map, rollback).
- Playwright flow `setup` in `tools/cloud_test/flows.py` for the wizard (all three roles; satellite = a second
  compose project on the bench joining the first) and the Download page with a fake slow download.
- CI job that builds and pushes the images to GHCR (amd64 + arm64) when a tag `vX.Y.Z` is pushed, and on merge to `main` with tag `edge`.
- Windows real install: **Marko** (we cannot run Docker Desktop in CI). macOS: dry-run only in CI.
- Every setup screen stays reachable after the first run: Impostazioni → Sistema → **Configura** reopens any step
  (Cervello, Telegram, Account esterni, Backup, Da fuori casa) with the current values, so changing the brain later
  is the same easy screen.

### 4.6 Phases

- **P1** Prebuilt images on GHCR (CI) + `install.sh` (Linux + macOS) + `up-all.sh` + CI checks.
- **P2** `install.ps1` + `Installa-Hestia.cmd` (Windows, WSL2 resume).
- **P3** Hephaestus setup endpoint + guided setup «Benvenuto» + Telegram one-time code.
- **P4** `hestia_common.downloads` + Download page (Oracle models, Hugging Face, Echo voices, images).
- **P5** Roles and satellites: pairing code, join token in the Hub, *Macchine* page, role from the installer; «Da fuori casa».
- **P6** Releases (tag → images + GitHub Release with notes) + «Aggiorna Hestia» (channel, agenda job, notice, selective update, rollback; also on satellites).
- **P7** Docs: README quick start becomes one line; `docs/SETUP.md`, `TESTING.md`, module docs, swagger, ARCHITECTURE.

### 4.9 Round 6 (Marko 2026-11-07)

- **Key in seconds**: Hephaestus writes the key into the module's `.env`, then Oracle/Echo re-read their own `.env`
  (`hestia_common.env_keys`, `POST /api/llm/setup/reload-keys`, `/api/voice/setup/reload-keys`, also at startup);
  the container is re-created only when that fails. Before, every key re-created the container and waited up to 90 s.
- **One step, four times**: `setup-chain` is Modelli, Memoria, Ascolto and Voce (in casa one choice + host field;
  cloud services in order with `setup-services`); the «Dove pensa» screen is gone, the recipe comes from the choices.
  A cloud service is preselected only with its key saved (voice no longer shows Groq chosen without a key).
- **Filters**: Modelli lists chat models only (`llm_setup.is_chat`); Memoria the embedding ones, at home or in the
  cloud (Gemini's included) as one choice; the picker has filter chips by family/program/engine on long lists.
- **Per modalità**: Ragionamento/Codice/Immagini follow Generale unless one gets its own model → `modes` in
  `setup/apply`, first step of `potente/codice/visione`, the general chain after.
- **v2.17 (Marko, same day)**: «In casa»/«Nel cloud» renamed «Locale»/«Cloud» (Marko: «in casa» is not Italian for this); the Locale list looks the same in all four steps (search always shown, same icons, same text).
- **Google by hand**: Hecate `<hecate-google>` card (OAuth client typed or JSON pasted, kept in `data/`; «Collega
  Google»; pasted address fallback), shown in Dispositivi and in the setup screen through the plugin outlet, next to
  `<hecate-garmin>`.

### 4.10 Round 7: the setup redone (Marko 2026-11-07)

Marko: «questa UI fa schifo, ripensala completamente», and no text about things nobody knows or that do not matter
for the setup (the phone-as-sensor line). Rules applied to every screen:
- **Layout**: one centred column (640 px), a bar on top (Hestia · «3/11 Memoria» · «Finisco dopo») with a thin
  progress line; the step opens one drop-down with every step (jump back) and the downloads; the buttons
  (Indietro · Più tardi · Avanti) sit in a footer that is always visible. No side summary, no cards around cards.
- **One step component**: `setup-chain` now holds the cloud services too (`setup-services` removed). On top
  «Scelti» (or «Scelto» for the memory): what Hestia uses, in order, each row with ↑ and ×; below two tabs
  «Locale» (gratis e privato) and «Cloud» (con una chiave). Cloud services are rows that open in place: key,
  «Prendi la chiave», «Salva e prova», then «La chiave funziona» and the same picker for its models or voices.
- **Texts**: one short line under each title; nothing about modules, engines nobody chose, or other pages' features.
  The «Calendario, mail e Garmin» screen has only the two cards; «Per modalità» is a closed optional section;
  «Tutto pronto» lists each choice as a row that goes back to it. The plugin outlet says «Non disponibile in
  questo momento» instead of naming the module.
- **v2.19 (Marko, same night: «non ho modo di cambiare l'ordine»)**: every row of «Scelti» has ↑ and ↓ and the
  order is free (a cloud model before the local one, models of two services mixed). Modelli sends it as `order`
  (`[{provider, model}]`) through Hephaestus (kept in the brain state, shown again) to Oracle, whose `plan_chains`
  sorts the chat steps by it; voice sends its steps already in that order.
- **v2.20 (Marko: «come faccio per Generale, Ragionamento…?», «messaggio dall'assistente invece di una pagina vuota»)**:
  Modelli has a tab per mode; Ragionamento/Codice/Immagini are «Gli stessi di Generale» until unticked, then the same
  step with their own «Scelti» (`modes {mode: {steps}}`, Oracle uses the list as the whole chain). «I modelli sono
  pronti» shows the assistant's first message written with the chosen models (Hephaestus `brain/hello` → Oracle
  generate, use case `hephaestus.setup`), written again once a local download ends.
- **v2.21 (Marko: «anche per la voce un sample… o provarla direttamente»)**: each chosen row of Voce has «Ascolta»
  (Echo `setup/preview`, that provider and voice only), of Ascolto «Prova a parlare» (record in the browser, Echo
  `setup/hear` with that engine, «Ho capito: …»); nothing is saved, a local engine not downloaded says so.

## 5. New feature checklist (`docs/REGOLE-DI-MARKO.md`)

1. Real job for the owner: install on any PC without touching files; update without a terminal.
2. Owner module (R1): host installer = repo tool (outside the stack); secrets writer + self-update + images +
   role switch = Hephaestus (already owns repo + socket + deploy); setup UI = WebUI; Telegram code = Telegram; model
   downloads = Oracle; voices = Echo; pairing and device registry = Hub.
3. Configuration: no new env tunables; update check time = agenda rule; installer flags are CLI arguments.
4. Push or poll: update check is an agenda job, the notice is a Hermes push; manual button + Telegram command.
5. Who confirms: the user does every step of the wizard and says yes to every update; the assistant never installs
   or writes keys by itself.
6. WebUI pages with stroke icons, no emoji; Telegram command «aggiorna» + the setup code; Download and Dispositivi pages, also reachable from Telegram (Telegram parity rule).
7. Stop, correct, undo: rerun the installer (`--repair`); keys changeable from Sistema; update = automatic rollback
   and manual «Torna alla versione prima».
8. Docs that change: `readme.md`, `docs/SETUP.md`, `TESTING.md`, `Hestia-Hephaestus/hestia-hephaestus.md`,
   `Hestia-WebUI/hestia-webui.md`, `Hestia-Telegram/hestia-telegram.md`, `Hestia-Swagger/swagger.yml`,
   `docs/ARCHITECTURE.md`, `.env.example` comments.

## 6. Acceptance criteria

- Fresh Ubuntu VM: one `curl … | bash` → browser on «Benvenuto» in under 5 minutes on a normal connection, all
  modules healthy at the end, no file edited.
- Choosing a local model in the setup shows it in Download with progress; killing the network pauses it, it
  resumes alone; not enough disk → it says so before starting.
- A second machine joins as satellite with the pairing code; its modules appear in the central's Mappa and
  *Dispositivi*; switching it off shows them offline, switching it on brings them back with no action.
- Same command run again on a working install: nothing broken, ends with «Hestia è già a posto».
- Kill the network mid-install, rerun: resumes from the step it reached.
- Windows without WSL2: installer reboots once, resumes alone, ends on «Benvenuto».
- Wizard done → Telegram answers Marko and nobody else; no secret visible in logs, API responses or git status.
- «Aggiorna Hestia» with a broken commit → rollback, Hestia healthy on the previous version, notice says so.
- No personal data in any tracked file.

## 7. Open points for Marko

1. ~~Phases P1–P7~~ — ok (Marko 2026-10-30).
2. ~~Secrets~~ — written by Hephaestus into `.env` (explained to Marko 2026-10-30, he went on).
3. ~~Colima~~ — dropped: macOS only if simple.
4. ~~Prebuilt public images on GitHub Container Registry~~ — ok from Marko 2026-10-30, tied to releases/tags (§4.4).

No open points left.
