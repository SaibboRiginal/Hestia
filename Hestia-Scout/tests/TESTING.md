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

## Pins, ways, opinion, house page (2026-12-31)

`tests/test_pins_roads.py`, `tests/test_house_page.py` (`unit`) ✅ PASSING: pins, no position leaves before the owner's yes, the opinion kept, failed once and tried again, unread pages, one new reading of old houses; facts said once, prices between similar homes, two areas of land, questions for a farmhouse.

## Facts for every site, facts from the text, tastes (2026-12-31)

`tests/test_facts_tastes.py` (`unit`) ✅ PASSING: a value without its words in the text is thrown away, a text read once and planned again when the model is away, two unanswered texts end the round, the same fields for both sites with the data over the text, a taste that moves a reason and comes back (`PUT /api/ui/tastes`), the assistant's tool `scout_taste` (`POST /api/scout/tastes`).

The same file: a listing the owner opens is read without opening anything and without a notice, their mark stays, an empty page
is nothing; a site that refuses is left alone for hours; only listings of the two sites are taken; the list «To complete»; a rental is left out by its contract, a home for sale with a tenant is not, and the answer says why.

The same file (2027-01-01): what the owner says of a house is kept, reaches the opinion and can be taken away; a «No» in the rows of a
listing is an answer, no row is told twice, a row that says more than the field stays, a name without letters is no agent.
Garage and terrace told only in the rows: the page, the comparison and the search agree on there, not there, not said.

`tests/test_listing_data.py` (2027-01-01): old hidden houses are deleted and only their address stays, one put back meanwhile is not, what
counts as gone (404 and 410 delete, words tied to the listing only hide; never a block, an error, maintenance, a changed page or a description), the second look a
day later, its stop after three failures, a site that says it of every listing is not believed, favourites, visits and notes stay on the page, a listing the
owner finds gone is hidden first and can be put back.
