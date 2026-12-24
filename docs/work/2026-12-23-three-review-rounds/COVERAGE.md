# COVERAGE

`read` = every line read in that round · `part` = only the parts named · `-` = not yet. Tests are not counted.

Everything, in round 1: `ruff` and `pyright` on every Python file (each result looked at), and two passes of about 13,000
calls with odd values to every endpoint of the 28 services (not the ones that restart, install, delete or call a model).

| Module | Round 1 (reading) | Round 2 (contracts, limits) | Round 3 (running) |
|---|---|---|---|
| Argus | read; UI part | - | - |
| Hub | read, UI too | - | - |
| Atlas | read | - | started with `run_host.sh`, page read through the Hub |
| Hephaestus | read; UI but diff, graph, icons, markdown | - | - |
| MCP | read; UI - | - | - |
| Shared (`hestia_common`) | read; SDK of the pages - | - | - |
| Archive | read | - | - |
| Chronos | read; UI - | - | - |
| Hecate | read | - | - |
| Hermes | read; UI - | - | - |
| Telegram | read | - | - |
| Iris | read, UI too | - | - |
| Themis | read, UI too | - | - |
| Athena | read; UI - | - | - |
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
| the others | - | - | - |
