# Hestia — Setup and configuration

> The [README](../readme.md) has the short version (quick start in five steps). This page is the complete one:
> every setting you may want after the first start, the optional integrations and how to connect an external AI.
> Settings that are not secrets or infrastructure are **not** here: they live in *Impostazioni* (Themis) and you
> change them from the WebUI or Telegram.

## Installer

**One command, then a page.** The terminal asks only the password of the computer (Linux, Mac), once, and prints the address of a
page: `http://localhost:19099`, or from another device of the home the same port and the code written there (a Raspberry
without a screen). The page asks one thing at a time, with the answer already chosen for that computer: language, a new home or one that
helps another (address and code), where the models come from, folder; where Hestia already is, update or start from
nothing. Docker arrives while you answer. Then it shows how far it is; the base comes first, so you can talk and go on
with the setup while the other modules arrive. A problem is shown there with its button (internet missing: it tries again
by itself; another Hestia on; Windows to restart). Closed or switched off halfway: the same command goes on with the same answers.
`--update`, `--no-page` / `-NoPage`, `--no-browser` or no terminal (a script) = no page, everything told in the terminal.

`install.ps1` (Windows; `Install-Hestia.cmd` is its double-click launcher) and `install.sh` (Linux; macOS only on the
simple path, Homebrew + Docker Desktop) do, in order: check the PC (RAM, disk ≥ 20 GB, 14 for an always-on home, 8 where Hestia already runs, internet, virtualization,
free ports: a busy one is named with what holds it, and another Hestia already on is offered to be stopped) → git → WSL2 + Docker Desktop (Windows) / Docker Engine + compose (Linux) → Ollama on the host (no model: the
setup downloads the one you pick) → Hestia where you launch it (that folder if it is already Hestia, otherwise a `Hestia` folder inside it;
from a system folder or a drive root `%USERPROFILE%\Hestia` / `~/Hestia`) → `.env` files (`tools/init_env.py --generate-secrets`
inside a throwaway `python:3.12-slim` container: random `HESTIA_DB_PASSWORD` on a new database and
`WEBUI_SECRET_KEY`, existing values never touched) → images → start → wait for health → browser + desktop shortcut.

| Option (`install.sh` / `install.ps1`) | What it does |
|---|---|
| none, `--update`, `--repair` / `-Update`, `-Repair` | install, or resume / repair / update an existing one |
| `--dir PATH` / `-Dir PATH` | install folder |
| `--channel stable` (default for a new install; a re-run keeps the channel in use) / `latest` | newest version with ready-made images, intermediate builds included (one after every finished change) · latest code on `main`, built locally |
| `--lang en\|it` / `-Lang en\|it` | language of the messages; default the computer's (Italian when it is in Italian, otherwise English); `HESTIA_LANG` does the same for `irm \| iex` |
| `--uninstall` / `-Uninstall` | stop and remove the containers, data kept; add `--purge` / `-Purge` (type DELETE, or the word in your language) to delete data too. What was downloaded (modules, models, voices) stays, and a new install uses it again; `--downloads` / `-Downloads` deletes that as well |
| `--dry-run` / `-DryRun`, `--no-browser` / `-NoBrowser` | print the steps only · do not open the browser |
| `--models none` / `-Models none` | no program for local models on this computer: only online services (a re-run keeps it) |
| `--role all\|central\|satellite` / `-Role` | everything here (default) · always-on home without training (its voice uses cloud services or light local ones) · only voice and training, near a video card (a re-run keeps the role) |
| `--join CODE --central IP` / `-Join CODE -Central IP` | link this machine as a satellite (the page «Computers and phones» of the central one makes a file with everything inside). `-Helper` (Windows): only reads sites and listings for it, no Docker |

**Where the downloads go.** On Linux one folder, `/var/lib/hestia-downloads`, outside Hestia's own: `ollama` (the models,
when Hestia installed Ollama; those already on the computer are moved there), `voice` (listening and voice models), `claude`
(the newer copy of the Claude program). It outlives a removal of Hestia. On Windows and macOS the voices stay in the Docker
volume `hestia_hestia_echo_models`, which `--purge` keeps, and Ollama keeps its own folder. The modules are Docker images:
Docker keeps them, and downloads only the parts that changed. No model is downloaded by the installer: only what you pick in
the setup. While a step is long a line every 20 seconds says which one it is, for how long, and how much has arrived.

Every step retries (2/4/8 s) and has a fallback (e.g. winget → direct installer; get.docker.com → distro package;
git → zip download; pull → local build); a stop always says the one thing to do, and running the same line again
resumes. Long steps show their progress (the module download prints each module as it arrives). Log (no secrets): `%LOCALAPPDATA%\Hestia\install\install.log` / `~/.local/state/hestia-install/install.log`.
The installer writes what it detected (RAM, video card, free disk) in `.hestia-install/hardware.json` (git-ignored)
and opens the **guided setup** `http://localhost:19015/setup` (below). Without a Telegram token the bot container
is only created, not started (otherwise it would crash-loop): the guided setup starts it.
On Linux the installer looks for a graphics card (NVIDIA, AMD). Without one (Raspberry Pi) Ollama comes without the graphics
libraries: 25 MB instead of 1.8 GB. `--gpu yes` or `--gpu no` decides instead; run again after adding a card, the full one takes its place.
On Linux, if containers cannot reach Ollama (it listens on 127.0.0.1), the installer makes it listen on all
interfaces through a systemd drop-in and, with ufw active, allows only Docker's networks to port 11434.

**Guided setup «Benvenuto».** One question per screen, the recommended answer preselected, «Later» on the
optional ones, resumes where it was: **brain** (where Hestia thinks: on this computer, in the cloud, both, or the
Claude subscription; the local model for this video card is downloaded at once; a cloud key is tried with «Test»
before it counts) → **Telegram** (paste the BotFather token, then write the 6-digit code it shows to your bot: no
need to know your Telegram id) → **backup passphrase** → calendar/mail/devices links → summary. Secrets go through
the Hub to Hephaestus, which writes only whitelisted keys into the right `.env` and re-creates just that container;
they are never shown again. The voice screen queues the local voices. Steps left for later stay as a «To finish» card in Today and Home. Everything
being downloaded (brain models, voices) is in Sistema → **Download**: progress, pause, resume, retry, and «Delete»
to free space; a download checks the free disk before starting and resumes after an interruption. Reopen it any time at
`/setup`.

**Always-on Raspberry Pi with Claude as brain.** Raspberry Pi 4 or 5 with 4 GB of memory or more, Raspberry Pi OS
Lite **64-bit**, 14 GB free (an SSD lasts longer than a card). Install with `--role central`, then open the address
the installer prints from any device at home. Claude Code is already inside Hestia: for the sign-in code run
`docker exec -it hestia_oracle claude setup-token` there (lasts one year, Pro or Max), and paste it in the guided
setup. Claude has no model for the memory: choose a small local one. The browser gives the microphone only to
`https` or `localhost` pages.

**Power cut and restart.** Hestia comes back by itself: on Linux with the computer, on Windows and Mac when you sign in (turn
on the automatic sign-in of the system for a restart without you). What you save is on the disk at once; a copy of the data
is made on the computer every 8 minutes when something changed, and if a power cut ruins them they come back from it.

**Più macchine (central + satellites).** On the always-on machine (a Pi, a mini PC) install with `--role central`;
on the PC with the video card open Connections → **Computers and phones** → «Link a computer»: it gives a file to open with two
clicks, or a code to write on the other computer (valid twelve hours, once); on Mac and Linux one line to paste. The PC then runs only voice and
model training plus a small Hub that passes everything to the central one, and on Windows Atlas (web search and house
listings with the PC's Edge, only while the PC is on); its Ollama listens on the home network
(Linux: systemd drop-in, ufw opened to the LAN for 11434/19031; Windows: `OLLAMA_HOST=0.0.0.0` for the user,
answer «Allow» if Windows asks). «Use its graphics card» runs the brain's local models there. When the PC is
off its parts show «Unavailable» and the central's own copy (if any) answers. «Unlink» revokes it. Never open
these ports on the router.

**Da fuori casa.** Connections → Computers and phones → «From outside home» → *Attiva* (or the same screen in the guided setup, or
from Telegram): Hephaestus starts a `cloudflared` quick tunnel container (`hestia_tunnel`, no Cloudflare account)
pointing at the WebUI and shows its `https://….trycloudflare.com` address. From that address Hestia always asks the
login; at home nothing changes. The address changes when the tunnel restarts (the WebUI reads the new one by itself
and the bot's login link follows it). *Spegni* stops it, also after a reboot. A fixed address for claude.ai/ChatGPT
connectors is still the named tunnel below.

**Releases and ready-made images.** A tag `vX.Y.Z` on `main` runs `.github/workflows/images.yml`: every service is
built for amd64 and arm64 and published in the single package `ghcr.io/saibboriginal/hestia` as `<service>-<version>`
and `<service>-latest`, then the GitHub Release is created. `docker-compose.images.yml` (generated by
`tools/release/images_compose.py`, kept in step by CI) points compose at them; channel `stable` uses it, so an
install downloads instead of building. Images hold only the tag's code, never `.env` or data. The first time, the
package must be made public once on GitHub (Packages → hestia → Package settings → Change visibility).

**Aggiorna Hestia.** Once a day (agenda job «Look for Hestia updates», editable in the calendar) Hestia looks
for a newer version: on channel *Versioni pubblicate* the newest tag, on *Ogni novità* the latest `main` (Sistema →
Impostazioni → Hephaestus → «Which updates»). If there is one, a notification asks «Installo?» with what's new
in plain Italian; Sistema → **Aggiornamenti** (or Telegram) shows the same with «Install», the history and «Torna
alla versione di prima». Installing moves the code to the new version, restarts only the parts that changed, takes
the new image of a part whose dependencies changed (ready-made on *Versioni pubblicate*, built here otherwise),
checks that everything answers and, if not, goes back to the previous version by itself. It never overwrites local
changes or Forge work not on GitHub (it says so and waits). Docker/Ollama on the computer, an image change of
Hephaestus itself and the satellites still update by rerunning the installer.

## Manual install

```bash
git clone https://github.com/SaibboRiginal/Hestia.git && cd Hestia
python tools/init_env.py --generate-secrets --new-db   # .env files from the templates, random DB password
ollama pull gemma4:e4b && ollama pull qwen3-embedding:0.6b
docker network create hestia_net
docker compose -f docker-compose.global.yml up -d --build   # Windows: up-all.bat --build · Linux/macOS: ./up-all.sh --build
```

Then set `TELEGRAM_BOT_TOKEN` and `ALLOWED_USER_ID` in `Hestia-Telegram/app/.env` and restart Telegram.

## Configuration

Every `.env` is documented in its `.env.example`, and every compose variable has an inline comment.

### Minimum

The guided setup («Benvenuto», after the installer) writes these for you; by hand:

| Where | Variable | Purpose |
|---|---|---|
| `Hestia-Telegram/app/.env` | `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather. |
| `Hestia-Telegram/app/.env` | `ALLOWED_USER_ID` | Who may talk to the bot (empty = nobody, fail closed). The first id also receives reminders and alerts. |
| root `.env` | `HESTIA_DB_PASSWORD` | Postgres password (the DB port is bound to `127.0.0.1` only). |

### Optional integrations

| Feature | What to set | Notes |
|---|---|---|
| Cloud models (Gemini, DeepSeek, Claude API…) | the key of each provider: guided setup, or WebUI → **Modelli** → the provider's card | A provider without its key is skipped by every chain; with it, its models can be steps of a chain (e.g. after the local model). |
| Different models | WebUI → Oracle → Cervello → **Modelli** | Providers (name, standard, address), chains of models (order = fallback, quota skip) and the chain/mode of every use case each module declares. Usage per module and conversation: tab **Uso**. |
| Claude Code / Codex as Hestia's brain | Modelli → «Brain mode» = Esterna; `CLAUDE_CODE_OAUTH_TOKEN` (Claude) or `ORACLE_INSTALL_CODEX=1` + `codex login` (Codex) | The agent runs the loop with Hestia's tools over MCP; Hestia keeps history and memory. |
| Google Calendar + Gmail | WebUI → **Connections** → Google: type the OAuth client of your own Google app there (never in `.env`), then «Link Google» | Step by step: [`Hestia-Hecate/hestia-hecate.md`](../Hestia-Hecate/hestia-hecate.md) → *Google setup*. From the phone, ask the bot "collega Google Calendar". |
| Backup on Google Drive | the passphrase, in the guided setup, step Backup (keep it in a password manager too: without it the backups cannot be opened) + *Google Drive API* enabled and scope `drive.file` on the Google OAuth app | Then WebUI → Impostazioni → Sistema → Archivio → Backup → «Link Google Drive». Terminal: `python tools/hestia_backup.py list / restore / undo`. Details: [`Hestia-Archive/hestia-archive.md`](../Hestia-Archive/hestia-archive.md). |
| Home Assistant («Home») | WebUI → **Connections** → Home Assistant: address + long-lived access token, «Test» | Not linked = the house is simply not connected. [`Hestia-Lares/hestia-lares.md`](../Hestia-Lares/hestia-lares.md). |
| Images («Images») | WebUI → **Connections** → ComfyUI: its address (+ optional key), «Test» shows video card and models | A model in ComfyUI's `checkpoints` folder is enough; own workflows can be uploaded from the WebUI. [`Hestia-Apollo/hestia-apollo.md`](../Hestia-Apollo/hestia-apollo.md). |
| Garmin, an Android phone that says when you are at home | WebUI → **Connections** → Garmin (password never stored) / Know when I am at home (links to paste in MacroDroid, free); Garmin also «Link Garmin» from Telegram | [`Hestia-Hecate/hestia-hecate.md`](../Hestia-Hecate/hestia-hecate.md). |
| Strata on the PC with the graphics card | In the PC's firewall: let only the Hestia computer reach Strata. Then switch on the sharing on the local network in Strata. In Hestia: WebUI → **Modelli** → Connect → the PC's address → Search. An API key is optional: with the firewall rule it is not needed; without the rule, set one before sharing | Give the PC a fixed address in the router. With the PC off, the next model of each list answers. The memory search needs a model of its own (Strata has none). |
| llama-server (saved chat context) | `LLAMACPP_MODELS_DIR`, `LLAMACPP_MODEL` in the root `.env`, then compose profile `llamacpp` | Optional; first in the local chains when running. |
| Outlook calendar | WebUI → **Connections** → Outlook: the Microsoft app's client ID, then the code on Microsoft's page | Same file. |
| Claude Code as coding engine | `CLAUDE_CODE_OAUTH_TOKEN` in `Hestia-Oracle/app/.env` | From `claude setup-token` (Pro/Max). Forge then can use the `claude` engine. |
| Forge behaviour | `HEPHAESTUS_FORGE_*` in `Hestia-Hephaestus/app/.env` | Engine order, auto-rollback, deploy command. |
| WebUI hardening | `WEBUI_ADMIN_SECRET`, `WEBUI_SECRET_KEY`, `WEBUI_ICS_KEY` in the root `.env` | See [`Hestia-WebUI/hestia-webui.md`](../Hestia-WebUI/hestia-webui.md). |
| Remote WebUI access | `cloudflare-tunnel.bat` | Cloudflare tunnel to port 19015: quick (random URL) or named (`CLOUDFLARE_TUNNEL_NAME` + `CLOUDFLARE_TUNNEL_HOSTNAME`). |
| Web search and listings (Atlas) | Windows: nothing, the installer starts it with the computer (it adds Python 3.12 if missing). Linux: `Hestia-Atlas/run_host.sh`, with Microsoft Edge | Port 19030. Pages opened in your own Edge, no account or key. Log: `Hestia-Atlas/data/atlas.log`. |
| Raspberry Pi core | `ARCHIVE_DATABASE_URL` in the root `.env`, then `docker compose -f docker-compose.rpi.yml up -d --build` | Always-on services only, external Postgres. |

## Who can open Hestia

*Altro* → **Dispositivi e accessi**: «Riconosci questo dispositivo» on the first one; from then on a new phone, tablet or
computer shows a number and you say yes: on Telegram tap that number, or answer in the window that opens on a device where
you are already in. Every entry is told on Telegram, with «Blocca». If you ask from
another browser or address of the same computer, pick that computer when you approve. An authenticator app (free) is optional:
once linked, a new device that asks from outside home, or that you let in from Telegram, also types its code, once; keep the recovery codes away from the phone. Lost a device: open it in the list, «L'ho
perso: blocca». Locked out of everything: on the computer where Hestia runs, `docker exec hestia_webui rm
/app/data/devices.json` and `docker restart hestia_webui` open it again at home.

## The app on phone and tablet

On the computer open *Altro* → **Collegamento** and scan the code with the phone, on the home wifi: «Collega», accept the
permission for the local network, then approve the number it shows in **Dispositivi e accessi**. «Metti l'icona sulla schermata»
makes it an app (Chrome on Android). It opens with your pages also without network; what you mark leaves by itself later.
Outside home: «Collegami» in the app, then «Avvia» in the Telegram chat; or write «connettimi» to the bot. Expenses, costs and
bank data are never kept on the device.

## Ports

The ports of the modules answer only on the computer where Hestia runs; from the other ones at home use the site
(`:19015`). After an update, run the installer once to close the ports of an older version.

**Microphone from another computer of the home**: press it once in the chat. Hestia shows the file to open on that computer
(Windows asks «Yes»), then the site moves by itself to its safe address (https) and the microphone works. Phones and tablets
need nothing: the app is already on a safe address. The installer uses 443 and 80 when no other program holds them
(`http://hestia.local` without a number); otherwise https stays on 19443. An https made by hand with a container named
`hestia_https` is taken over, and the computers that trusted it have nothing to do.

## Self-development (Forge)

```mermaid
flowchart LR
    A["You: 'sviluppa …'<br/>or Athena / Argus proposal"] --> B[Forge task]
    B --> C[git worktree<br/>auto/forge/&lt;id&gt;]
    C --> D[Coding engine<br/>local · cloud · Claude Code]
    D --> E[Tests + independent review]
    E --> F{Your approval}
    F -->|approve| G[Merge + restart<br/>affected containers]
    G --> H{Health check}
    H -->|fail| I[Automatic rollback]
    F -->|reject| J[Discarded]
```

Permission modes per engine (`ask` · `auto` · `full_auto`) are set from Telegram, and autonomous Claude Code work
only runs inside agenda windows you control. Details: [`Hestia-Hephaestus/hestia-hephaestus.md`](../Hestia-Hephaestus/hestia-hephaestus.md).

## Connect an external AI (Collegare un'AI esterna)

Claude Code, Claude Desktop, Cursor, VS Code, Gemini CLI or Codex CLI can read Hestia's development list, add notes
and hand in fixes through MCP, without Forge or a local model doing the coding.

1. WebUI → *Sistema* → **Accessi AI** → *Nuovo token*: name it ("Claude Code PC"), pick *Solo lettura* or
   *Lettura e scrittura*, an expiry and, if you want, only some tools. The token is shown **once**.
2. Paste the ready line it shows, e.g. for Claude Code:
   `claude mcp add --transport http hestia http://localhost:19015/mcp --header "Authorization: Bearer hst_…"`
   (other clients: the JSON block on the same card).
3. Ask your AI: "elenca i task di sviluppo di Hestia", "guarda il task a1b2c3 e il suo dossier".

What it can do: `forge_tasks`, `forge_task`, `forge_task_diff`, `forge_dossier`, `forge_status`, `system_status`,
`system_log`, `settings_search`, `settings_get`; with write access also `forge_develop` (a proposal),
`forge_task_note`, `forge_submit_branch` ("fixed on this branch": Forge fetches it, runs its tests and asks you as
usual) and `settings_propose` (you confirm). Approving, merging and rolling back stay yours. Every call is logged and
writes show up silently in Notifiche; revoke or renew a token in one tap.

**claude.ai (web and phone) and ChatGPT** speak only OAuth: add a *custom connector* with the public address
`https://<your-hostname>/mcp`. The app opens Hestia, you log in to the WebUI and the **Accessi AI** page shows a
consent card ("Collegare Claude?") where you pick read or read-write, the tools and the expiry; *Consenti* sends you
back to the app. The connection shows up in the same list (badge *OAuth*): revoke it there whenever you want.

**Hestia inside Claude Code (plugin).** The repo is a Claude Code marketplace. In a Claude Code session:
`/plugin marketplace add SaibboRiginal/Hestia`, then `/plugin install hestia@hestia` (Claude app: Settings → Plugins →
Add → Add marketplace `SaibboRiginal/Hestia` → install «hestia»). Give it your public address (named tunnel below). A
band appears above the prompt with *off · tools · Hestia*: off by default (nothing reaches Hestia, no context used);
*Hestia* makes Claude speak as Hestia with your tone, instructions and memory, read live from Hestia; *Remember* saves
what Claude learned into Hestia's memory. The band's texts follow your Language setting. The first switch-on asks consent on *Accessi AI*. Details: `claude-plugins/hestia/README.md`.
Working on Hestia's code with Claude Code? `hestia-dev` from the same marketplace adds the work protocol as skills and
guards on `.env` and `data/`.

**Fixed address (named tunnel).** The quick tunnel of `cloudflare-tunnel.bat` changes URL at every start; connectors
need a fixed one. Once, with a free Cloudflare account and a domain on it:

```
cloudflared tunnel login
cloudflared tunnel create hestia
cloudflared tunnel route dns hestia hestia.<your-domain>
```

then put `CLOUDFLARE_TUNNEL_NAME=hestia` and `CLOUDFLARE_TUNNEL_HOSTNAME=hestia.<your-domain>` in the root `.env`
(never in the repo). `cloudflare-tunnel.bat` then runs the named tunnel and prints the MCP address. On the same PC
you can always use `http://localhost:19015/mcp` without any tunnel.

**Servizi esterni**: third-party MCP servers Hestia may use are listed on the same page; add or remove them in
WebUI → **Connections** → «External MCP servers» (name, address, optional key, «Test»).
