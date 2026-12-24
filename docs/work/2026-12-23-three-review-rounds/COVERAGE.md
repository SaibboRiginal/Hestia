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

| Module | Round 1 (reading) | Round 2 (contracts, limits) | Round 3 (running) |
|---|---|---|---|
| Argus | read, UI too | A, B, C, switched off (D) | - |
| Hub | read, UI too | A, B, C, switched off (D) | - |
| Atlas | read | commands and paths | started with `run_host.sh`, page read through the Hub |
| Hephaestus | read, UI too | A, B, C | - |
| MCP | read, UI too | A, B, C, switched off (D) | - |
| Shared (`hestia_common`) | read, SDK of the pages too | export and import, `Hub.ok` | - |
| Archive | read | A, B, C, switched off (D) | - |
| Chronos | read, UI too | A, B, C, switched off (D) | - |
| Hecate | read | A, B, C, switched off (D) | - |
| Hermes | read, UI too | A, B, C, switched off (D) | - |
| Telegram | read | questions, answers lost halfway, files | - |
| Iris | read, UI too | A, B, C, switched off (D) | - |
| Themis | read, UI too | A, B, C, switched off (D) | - |
| Athena | read, UI too | A, B, C | - |
| Kairos | read, UI too | A, B, C | - |
| Hera | read, UI too | A, B, C, switched off (D) | - |
| Psyche | read, UI too | A, B, C | - |
| Apollo | read, UI too | A, B, C | - |
| Lares | read, UI too | A, B, C | - |
| Calliope | read, UI too | A, B, C | - |
| Demeter | read, UI too | A, B, C | - |
| Dummy | read, UI too | A, B, C | - |
| Aphrodite | read, UI too | A, B, C | - |
| Metis | read, UI too | A, B, C | - |
| Plutus | read, UI too | A, B, C | - |
| Wardrobe | read, UI too | A, B, C | - |
| Echo | read, UI too | A, B, C, switched off (D) | - |
| Hygieia | read, UI too | A, B, C | - |
| Scout | read, UI too | A, B, C | - |
| WebUI | read: server, site, common components (`webui-sdk`) | calls of the pages against the contracts, search, 100 pages scanned for English texts | - |
| Hercules | read, UI too | A, B, C | - |
| Oracle | read, UI too | A, B, C, switched off (D) | - |
| Launchers (`up-all`, `up-rpi`, `run-tests`, `create-service`, tunnel, Google) | read; no Windows here, labels checked by a gate | - | - |
| Installers (`install.sh`, `install.ps1`) | read; first steps dry-run on Linux and PowerShell 7 | - | - |
| Compose files (whole, Raspberry, single modules) | read; three Raspberry images built | - | - |
| Service template | read, a service created and started | - | - |
| Claude plugins (`hestia`, `hestia-dev`, `claude-ai`) | read, their tests and `validate` run | - | - |
| Host tools (transfer, backup, init_env, images, cloud bench, gates) | read; `flows*.py` and the fakes only used | transfer: import and restore point | transfer: list, export, preview |
| GitHub workflows | read | - | - |
