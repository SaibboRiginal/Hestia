# COVERAGE

`read` = every line read in that round · `part` = only the parts named · `-` = not yet. Tests are not counted.

Everything, in round 1: `ruff` and `pyright` on every Python file (each result looked at), and two passes of about 13,000
calls with odd values to every endpoint of the 28 services (not the ones that restart, install, delete or call a model).
The TypeScript of all the module pages (163 files) passes the strict type check (`tsc`), which no build does by itself.

| Module | Round 1 (reading) | Round 2 (contracts, limits) | Round 3 (running) |
|---|---|---|---|
| Argus | read, UI too | - | - |
| Hub | read, UI too | - | - |
| Atlas | read | - | started with `run_host.sh`, page read through the Hub |
| Hephaestus | read, UI too | - | - |
| MCP | read, UI too | - | - |
| Shared (`hestia_common`) | read, SDK of the pages too | - | - |
| Archive | read | - | - |
| Chronos | read, UI too | - | - |
| Hecate | read | - | - |
| Hermes | read, UI too | - | - |
| Telegram | read | - | - |
| Iris | read, UI too | - | - |
| Themis | read, UI too | - | - |
| Athena | read, UI too | - | - |
| Kairos | read, UI too | - | - |
| Hera | read, UI too | - | - |
| Psyche | read, UI too | - | - |
| Apollo | read, UI too | - | - |
| Lares | read, UI too | - | - |
| Calliope | read, UI too | - | - |
| Demeter | read, UI too | - | - |
| Dummy | read, UI too | - | - |
| Aphrodite | read, UI too | - | - |
| Metis | read, UI too | - | - |
| Plutus | read, UI too | - | - |
| Wardrobe | read, UI too | - | - |
| Echo | read, UI too | - | - |
| Hygieia | read, UI too | - | - |
| Scout | read, UI too | - | - |
| WebUI | read: server, site, common components (`webui-sdk`) | - | - |
| Hercules | read, UI too | - | - |
| Oracle | read, UI too | - | - |
| Launchers (`up-all`, `up-rpi`, `run-tests`, `create-service`, tunnel, Google) | read; no Windows here, labels checked by a gate | - | - |
| Installers (`install.sh`, `install.ps1`) | read; first steps dry-run on Linux and PowerShell 7 | - | - |
| Compose files (whole, Raspberry, single modules) | read; three Raspberry images built | - | - |
| Service template | read, a service created and started | - | - |
| Claude plugins (`hestia`, `hestia-dev`, `claude-ai`) | read, their tests and `validate` run | - | - |
| Host tools (transfer, backup, init_env, images, cloud bench, gates) | read; `flows*.py` and the fakes only used | - | transfer: list, export, preview |
| GitHub workflows | read | - | - |
