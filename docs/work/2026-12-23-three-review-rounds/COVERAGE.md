# COVERAGE

`read` = every line read in that round · `part` = only the parts named · `-` = not yet. Tests are not counted.

Everything, in round 1: `ruff` and `pyright` on every Python file (each result looked at), and two passes of about 13,000
calls with odd values to every endpoint of the 28 services (not the ones that restart, install, delete or call a model).
The TypeScript of all the module pages (163 files) passes the strict type check (`tsc`), which no build does by itself.

Round 2, what the letters mean. **A**: the 314 commands and the calls between modules compared with the contracts of who
answers. **B**: about 22,000 calls with odd values, four at a time, without one 500. **C**: every list asked with another
module switched off (Archive, Hermes, Oracle, Hecate, Themis, Chronos, MCP, Hub, Iris, Echo, Hera, Argus, one at a time),
compared with the same list when everything runs. **D**: it is one of those switched off. Restarts, times, limits and
unfinished work were looked for in the code of the turns, of the agenda, of the notices and of the mail queue only.

Round 3, what the letters mean. **E**: started from the published 1.0.3 with data in it, then moved to today's code: same rows,
same lists, no error in the logs. **F**: the scripts that use it as a person does (`tools/cloud_test.py flows`), every button of
its pages pressed at the size of a computer and of a phone. **G**: its actions pressed one by one on Telegram, against a stand-in.
**H**: its data exported and imported into an empty Hestia. Always with a stand-in for the AI, for Telegram and for Google.

**Not covered by any round**: Windows itself (no Windows here: the installer is read, parsed and dry-run, `up-all.bat` runs in the
checks against a stand-in of Docker), a real microphone and speaker, a graphics card (voice, pictures, training), Google, Garmin
and the scales with a real account, a Raspberry, two machines linked for real, days of use one after the other.

| Module | Round 1 (reading) | Round 2 (contracts, limits) | Round 3 (running) |
|---|---|---|---|
| Argus | read, UI too | A, B, C, switched off (D) | E, F, G |
| Hub | read, UI too | A, B, C, switched off (D) | E, every call goes through it |
| Atlas | read | commands and paths | started with `run_host.sh`, page read through the Hub |
| Hephaestus | read, UI too | A, B, C | E, F, G |
| MCP | read, UI too | A, B, C, switched off (D) | E, F |
| Shared (`hestia_common`) | read, SDK of the pages too | export and import, `Hub.ok` | E, export and import |
| Archive | read | A, B, C, switched off (D) | E, F, G; backup made, restored, undone, opened |
| Chronos | read, UI too | A, B, C, switched off (D) | E, F, G, H |
| Hecate | read | A, B, C, switched off (D) | E, F, G |
| Hermes | read, UI too | A, B, C, switched off (D) | E, F, G |
| Telegram | read | questions, answers lost halfway, files | E, 327 of 327 actions pressed |
| Iris | read, UI too | A, B, C, switched off (D) | E, F, G |
| Themis | read, UI too | A, B, C, switched off (D) | E, F, G, H |
| Athena | read, UI too | A, B, C | E, F, G |
| Kairos | read, UI too | A, B, C | E, F, G, H |
| Hera | read, UI too | A, B, C, switched off (D) | E, F, G, H |
| Psyche | read, UI too | A, B, C | E, F, G, H |
| Apollo | read, UI too | A, B, C | E, F, G, H |
| Lares | read, UI too | A, B, C | E, F, G, H |
| Calliope | read, UI too | A, B, C | E, F, G, H |
| Demeter | read, UI too | A, B, C | E, F, G, H |
| Dummy | read, UI too | A, B, C | E, F |
| Aphrodite | read, UI too | A, B, C | E, F, G, H |
| Metis | read, UI too | A, B, C | E, F, G |
| Plutus | read, UI too | A, B, C | E, F, G, H |
| Wardrobe | read, UI too | A, B, C | E, F, G, H |
| Echo | read, UI too | A, B, C, switched off (D) | E, F; no sound |
| Hygieia | read, UI too | A, B, C | E, F, G, H |
| Scout | read, UI too | A, B, C | E, F, G, H |
| WebUI | read: server, site, common components (`webui-sdk`) | calls of the pages against the contracts, search, 100 pages scanned for English texts | E, F on every page of the menu |
| Hercules | read, UI too | A, B, C | E, F, G, H |
| Oracle | read, UI too | A, B, C, switched off (D) | E, F, G, H |
| Launchers (`up-all`, `up-rpi`, `run-tests`, `create-service`, tunnel, Google) | read; no Windows here, labels checked by a gate | - | `up-all.sh` used on a release and on the code; `up-all.bat` in the checks |
| Installers (`install.sh`, `install.ps1`) | read; first steps dry-run on Linux and PowerShell 7 | - | `install.sh`: 1.0.3 installed, repeated, repaired, removed with and without the data; `install.ps1` dry-run |
| Compose files (whole, Raspberry, single modules) | read; three Raspberry images built | - | whole home, from images and built |
| Service template | read, a service created and started | - | - |
| Claude plugins (`hestia`, `hestia-dev`, `claude-ai`) | read, their tests and `validate` run | - | their tests and `validate` run again |
| Host tools (transfer, backup, init_env, images, cloud bench, gates) | read; `flows*.py` and the fakes only used | transfer: import and restore point | transfer and backup used in full, `init_env`, cloud bench |
| GitHub workflows | read | - | - |
