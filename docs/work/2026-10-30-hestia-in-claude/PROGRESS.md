# PROGRESS — Hestia inside Claude (mod + marketplace)

- [x] SPEC v2.0 → approved with Marko's three answers (v2.1)
- [x] P1 Oracle `assistant_profile` (tool external + `GET /api/assistant/profile`), prompt `client_contract_claude`,
      Themis `oracle.chat.profile_max_tokens`; tests `Hestia-Oracle/tests/test_assistant_profile.py` (Oracle suite 557 green)
- [x] P2 mod `claude-plugins/hestia`: band (mark, off · strumenti · Hestia, Ricorda · Memoria · Stato · Sviluppo,
      status line), `/hestia` command, `tool.check` refusal when off, `prompt.compose` persona section, panes,
      icon (`.claude-plugin/icon.png` from `assets/hestia.svg`), README with install + privacy; `claude plugin validate`
      ok, `tsc` ok, `claude plugin test` 4/4 on terminal, desktop, vscode, mobile
- [x] Marketplace `.claude-plugin/marketplace.json` (hestia, hestia-dev)
- [x] P3 shared memory: Ricorda (Claude distils → `memory_note`), notes from the Memoria pane, `/hestia
      importa-memoria` (preview, saves only after ok), notes counted on the band; Memoria page origin filter existed
- [x] P4 `claude-plugins/hestia-dev` (5 skills, guards on `.env*`/`data/`/token-like text, precheck reminder; test 1/1);
      claude.ai skill `claude-plugins/claude-ai/hestia`; *Accessi AI* card «Hestia dentro Claude Code»; docs
- [x] v2.2 (2026-12-22) ready to test: mod English + translated band (`claude-plugins/hestia/locales/it.ts`, language
      from `assistant_profile`), `claude plugin validate` clean (0 type warnings), `claude plugin test` 5/5, Oracle
      `test_assistant_profile.py` 8/8; install lines fixed in README, SETUP, readme, hestia-mcp, Accessi AI card
- [x] v2.3 (2026-12-22) new band look + explanations (hover line, `?` pane, `/hestia help`), ring mark; `claude plugin test` 6/6 on
      Claude Code 2.1.299, 2.1.300, 2.1.319, 2.1.355 (2.1.296 and older refuse the band's text sizes). Look in the real app: to be seen by Marko
- [x] v2.4 (2026-12-22) clear labels, assistant's name, confirmations, state summary, repair by Claude; `claude plugin test` 10/10 on
      2.1.299, 2.1.300, 2.1.319, 2.1.355; tried live in a terminal (2.1.355) against a stand-in MCP: name kept across sessions, mouse press →
      question → cancel, `/hestia fix` starts Claude's check. Found and fixed on the way: a command could not hand a prompt to Claude
      (`remember` with no fact and `import-memory`, refused by the engine). Not tried: a real repair on Marko's PC, the desktop app's look
- [x] v2.5 (2026-12-22) band with native buttons and short words (mod 0.5.0); `claude plugin test` 10/10 on 2.1.299, 2.1.319, 2.1.355
- [x] v2.5: Marko's yes on the image, merged (#178)
- [ ] v2.5: a screenshot of the real app (it cannot be captured from here)
- [x] v2.6 code and tests (mod 0.5.1)
- [x] v2.6 merged (#179); `claude mcp login` works on Marko's PC when run by hand
- [ ] v2.6: the Connect button pressed from the band
- [x] Found on Marko's PC: `/oauth/authorize` sent to `/p/mcp/access`, the page is `accesses` since the English rename (#126) → fixed, test in `Hestia-MCP/tests/test_oauth.py`; reaches installed copies with the next release
- [x] v2.7 (2026-12-23, mod 0.6.0) name call, `/hestia` toggle, one command per choice; `claude plugin test` 14/14 on 2.1.299, 2.1.319, 2.1.357; tried
      live in a terminal with a stand-in MCP (menu, «Ciao Hestia…» answered as the assistant, off, on). Not seen: the desktop app's menu
- [ ] Marko real run: `/plugin marketplace add SaibboRiginal/Hestia` + `/plugin install hestia@hestia`, set the address, `/hestia on`, consent on Accessi AI,
      «chi sei?», change tone in Impostazioni → next turn, «ricordati che…» → Memoria

Not verifiable in the cloud: a real Claude Code session against a running Hestia (OAuth consent in a browser).
