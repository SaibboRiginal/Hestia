# Hestia-Dummy

Role: dedicated generic testing module for integration, execution, and orchestration validation.

This service exists to provide a safe, deterministic target that can run in Docker and be exercised through Hub routing by any service (not tied to Hephaestus).

## Endpoints
- GET /health
- GET /api/logs
- GET /api/dummy/status
- POST /api/module/maintenance/reconcile
- POST /api/maintenance/reconcile
- GET /api/module/recap — reference daily recap piece («Test»: the reconciles of the day), capability `recap_endpoint`

## Behavior
- `dry_run=true`: returns a reconciliation preview without mutating internal state.
- `dry_run=false`: applies a deterministic in-memory mutation and reports a concrete outcome.
- Intended usage is generic system testing: command routing, policy flows, retries, and integration checks.

## Documentation Synchronization (Required)
1. Any endpoint or schema change must update Hestia-Swagger/swagger.yml in the same change.
2. Any capability metadata change must remain consistent with Hub discovery payloads.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Its sample tool has the Telegram section `internal`: a development part is never among the owner's buttons.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder).

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).
