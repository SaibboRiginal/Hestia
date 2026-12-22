# SPEC — Google lines left in .env

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (project thread «Unificare i collegamenti dei moduli», 2026-12-22: «unificare i moduli se non è ancora stato fatto»; the check found the old manual Google lines still read from Hecate's .env) |
| **Status** | Done |

## Goal
Google is linked only from its card in Connections: Hecate no longer reads `GOOGLE_REFRESH_TOKEN`, `GOOGLE_TOKEN_JSON`,
`GOOGLE_CREDENTIALS_JSON`, `GOOGLE_SERVICE_ACCOUNT_JSON`. What is already written there is not lost.

## Design (same pattern as `docs/work/2026-11-27-connections-leftovers`)
- At import, before the first sign-in check: an old refresh token / token JSON becomes `data/google_token.json` when
  there is no file yet (`providers.google.adopt_env_token`); the env values are dropped from the process.
- When the settings are loaded (`_adopt_old_env_lines`): an old service account JSON is saved as
  `HECATE_KEY_GOOGLE_SERVICE_ACCOUNT` (base64) through Hephaestus; then every old Google line is emptied
  (`Connections.clear_legacy`, Hephaestus `LEGACY_CLEARABLE`). On failure they stay and the next start tries again;
  until then only the service account line is still read.
- A revoked token in the file is deleted (no .env fallback any more); the card links Google again.
- `.env.example`, `tools/google_auth.py` and the docs no longer suggest writing them.

## Acceptance
- Tests: `test_old_env_token_moves_into_the_token_file`, `test_old_google_lines_saved_as_key_then_emptied`,
  `test_dead_file_token_is_dropped`; Hephaestus empties the old Google names only.
