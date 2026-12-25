# SPEC — From zero at the first try, and a power cut that loses nothing

| | |
|---|---|
| **Version** | 1.6 |
| **Source** | user via external chat (Marko 2026-12-25: «Deve andare dal primo colpo da 0 a 100», «quando lo riaccendo deve ripartire in automatico», «backup periodico ogni tipo 8 minuti») |
| **Status** | Asked by Marko 2026-12-25, in progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (tried from zero on main `e4ba5e34`)
- On a Linux without `zstd` Ollama did not install: no local models, only a note at the end.
- Docker and Ollama found already on were never set to start with the computer; Docker Desktop has that off by default.
- What the owner saves is on the disk at once (Postgres; his message too, before the answer). At risk: small state files
  replaced without waiting for the disk (keys, Google sign-in, registry, setup), and the database's own files if the
  microSD is ruined: the only copy was on Google Drive, once a day, with a passphrase.
- Setup: paid cloud voices before free ones, Groq offered as a voice (it has no Italian), other programs recommended with
  Ollama already on, models called only «base»; Ollama open to the whole home network.

## 2. Decisions
- `hestia_common.safe_file`: content on the disk, then the change of name. Same in the WebUI (`SafeFile`).
- **Safety copy**: agenda job `archive.safety_copy` every 8 minutes, only when something changed (rows that move by
  themselves do not count, to spare the microSD), last 3, no passphrase, in the volume of the backups. About 0.2 MB.
- **Repair by itself**: for ten minutes after a start Hephaestus looks at the database. Only if it stops saying that its
  files are ruined, and a copy exists: folder moved to `damaged-db`, new database, Archive puts the newest copy back and
  tells the owner from which hour. Any other trouble is left alone.
- **Start with the computer**: Linux `systemctl enable`; Windows and Mac open Docker Desktop at sign-in (a restart without
  anybody needs the automatic sign-in of the system: said at the end of the install).
- Always-on home: 14 GB free are enough. `--purge` removes the images too.
- Ollama answers this machine and its containers only (`HESTIA-OLLAMA` rule at every start); a satellite stays open.
- **Before every release** the «raspberry» run starts from a machine without Docker and Ollama, does the guided setup in
  a browser once (`tools/release/first_setup.py`), cuts the power twice (the second with the database ruined) and checks.

## 3. New feature checklist (`docs/MARKO-RULES.md`)
Owner: Archive (copy), Hephaestus (containers), installers. No new setting. Schedule in the agenda. Texts English + `tr`.

## 4. Acceptance criteria
- [x] The guided setup from zero, every step once, without an error
- [x] Everything on again by itself after a power cut; ruined database rebuilt from the copy
- [ ] The same on an ARM machine that starts with nothing
- [ ] On Marko's Raspberry with the next version (thread «Preparare il Raspberry passo passo»)

## v1.1 Found by the from-zero runs
- With no cloud connected yet, a 4 GB computer kept the lists Hestia is born with: «Next» would download 6.6 GB it cannot
  run. A job nothing here can do now has no model.
- «The models are ready»: the first message waited in line behind the modules' background work and gave up after two
  minutes. It now counts as the owner's request (it goes first) and has five minutes.
- Page of the models: a model downloaded from one job was not offered in the others until the page was opened again.

## v1.2 A real try before the release
Marko 2026-12-25: «ce l'ho io la Raspberry, proviamo con il mio». «Release images» with `test` publishes the branch as
`<service>-test` (ARM only, no release, `latest` untouched); `install.sh --test BRANCH` installs that code with those images.
A published version later replaces it with the normal update.

## v1.3 The system updating itself while Hestia installs
Seen on Marko's Raspberry: a computer just turned on runs its automatic updates and holds the lock of apt. `install.sh` waits
for it (20 minutes at most, said on the screen) before every package and before Docker's own script.
- The step «Backup password» starts the data module again and now waits until it answers: the next page read the settings
  while it was still closed (found by the from-zero run).

## v1.4 Ollama on a small ARM computer
On Marko's Raspberry the step of Ollama stood still for 25 minutes: 1.8 GB, of which 1.78 are NVIDIA libraries it cannot use.
- «Release images» also publishes `hestia:ollama-cpu`: the official program without those libraries (25 MB).
  `install.sh` takes its files on an ARM computer without an NVIDIA card; anything wrong → Ollama's own installer as before.
- The full download says it is only the program, how big, and every minute how far it is.
- sudo is renewed until the end: the password is asked once even when a step lasts longer than its 15 minutes.
- The phrase of the backups can have spaces, accents and signs (refused before), and is written so that `$` and `#` stay as
  they are: compose changed them at the next start, and the backups made before would not open.
- v1.5, Marko: «facciamo scegliere o in automatico […] oppure manualmente». Every Linux computer: the card is found by itself
  (NVIDIA or AMD on the PCI bus, WSL, Jetson); `--gpu yes|no` decides instead. Run again with a card now there → full Ollama.
- The download of the modules says every minute how many GB are on the disk (Marko in front of «1/3» for minutes: «cosa sta
  facendo ora?»); the names of a test version are read too.
- The brain's image is about 200 MB lighter to download (npm's leftover cache, a compiler nobody uses); the same compiler left Telegram's (74 of 127 MB).
- The voice's image leaves out the 3D graphics files that come with ffmpeg. A ready-made static ffmpeg was lighter still, but
  it is of 2024 and gets no security updates.

## v1.6 After the first round on the real Raspberry (54 minutes, of which 25 for Ollama and 23 for the modules)
Marko: «una cartella specifica della nostra app per i download», «il prossimo giro deve essere molto più veloce e avere anche il progresso».
- Linux: `/var/lib/hestia-downloads` with `ollama`, `voice`, `claude`, outside Hestia's folder. Models and voices already on the
  computer are moved there. An Ollama that Hestia did not install keeps its own folder. Compose reads `HESTIA_VOICE_FILES` and
  `HESTIA_CLAUDE_FILES`; without them everything is as before (Windows, macOS, installs of older versions until the next run).
- `--uninstall --purge` deletes the data and keeps downloads and modules; `--downloads` deletes those too. Modules left from an
  earlier Hestia count for the free space asked (8 GB). With `--test` the modules of the try before, now without a name, go.
- One helper (`still_there`) prints a line every 20 seconds in every step: how long, how many modules, MB, GB on the disk. It is
  silent while the password or an answer is awaited.
- At the end the address on the home network comes first on an always-on home or over ssh; memory rounded as it is sold (4 GB, not
  3); the free space told is what is left at the end.
