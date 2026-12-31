# Hestia-Scout — Test Cases

> Per-service test plan. Root index: `TESTING.md`

## PHASE 12 — Scout: Real-Estate Module (🟢 NORMAL)

**File:** `Hestia-Scout/tests/test_scout_pipeline.py`
**Markers:** `unit`

| # | Test Case | Status |
|---|-----------|--------|
| 12.1 | `test_url_extraction_from_email` | ⬜ |
| 12.2 | `test_deduplication_against_archive` | ⬜ |
| 12.3 | `test_status_update_from_keyword` | ⬜ |
| 12.4 | `test_pending_step_marked_when_atlas_down` | ⬜ |
| 12.5 | `test_reconcile_retries_pending_steps` | ⬜ |
| 12.6 | `test_hermes_event_published` | ⬜ |
| 12.7 | `test_reconcile_endpoint` | ⬜ |

## All the data of a listing (2026-12-31)

**File:** `Hestia-Scout/tests/test_listing_data.py` · **Markers:** `unit` · ✅ PASSING

Immobiliare.it page data (and pages without it), Idealista gallery, the one email link that may be asked, the email that
waits when the site is down, email photos, discarded houses that leave and do not come back, the detail of the page, old emails read again, one blocked site.
