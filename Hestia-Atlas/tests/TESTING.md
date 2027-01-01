# Hestia-Atlas & Hestia-Dummy — Test Cases

> Per-service test plan. Root index: `TESTING.md`

## PHASE 13 — Atlas (🟢 NORMAL)

**File:** `Hestia-Atlas/tests/test_atlas.py`: fetch settings, blocked pages, the tools outside the endpoint, the recipes and
the start from the folder with nothing installed.

`tests/test_opened.py` (`api`) ✅ PASSING: pages the owner opens: only the extension of this computer, only the listings of the two sites, the
check of a site goes nowhere, the id is the one of the manifest. `tests/opened_page_check.py` (by hand, needs Edge): what leaves the browser of a made-up
page with an account in it, and nothing when the site changes page.

By hand, on a computer with Edge: `run_host.bat` (or `./run_host.sh`), then `http://localhost:19030/health` and
`POST /api/recipes/page/run` `{"params": {"url": "https://example.com"}}`.

## Hestia-Dummy (🟢 NORMAL)

**File:** `Hestia-Dummy/tests/test_dummy_api.py`

| # | Test Case | Status |
|---|-----------|--------|
| 13.5 | `test_health_returns_ok` | ⬜ |
| 13.6 | `test_echo_endpoint` | ⬜ |
| 13.7 | `test_dry_run_endpoint` | ⬜ |
| 13.8 | `test_mutable_endpoint_dry_run_no_side_effects` | ⬜ |

`tests/test_link.py` (`unit`) ✅ PASSING: Atlas alone linked to a central home.

`tests/test_link.py` also: one confirmation, one rule, among the start-up apps and off again without a trace.

`tests/test_opened.py` also: a listing that is gone is handed over without its page. By hand: `tests/opened_page_check.py` (410 too) ✅ 2027-01-01.
