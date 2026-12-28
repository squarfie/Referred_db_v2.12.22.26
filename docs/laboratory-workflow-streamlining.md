# Laboratory workflow streamlining

The worksheet now has five focused sections: receiving, accessioning, revival
and Site ID, final processing, and DMU handoff. It shows one selected section at
a time. Organism inventory entry was removed from the worksheet; the Summary
menu remains the counting workspace. Historical counts and register endpoints
were retained.

Preparing revival still creates pending isolate records only, with no invented
dates, revival outcomes or custody events. The preparation action now opens the
first entry form directly. Existing pending ranges also link to the first form.
Revival and Site ID use the same save; Save & next isolate advances only after
successful validation and does not endorse or revive any sibling. The last entry
returns to the ready batch view.

The isolate action is now Queue for endorsement, using the existing audited
queue endpoint. Actual whole-batch endorsement remains a separate action and
continues to enforce all existing readiness checks.

POST saves retain the page's selected worksheet section, exact scroll position
and expanded details in tab-scoped session storage for at most five minutes.
No field values are stored. The state is consumed once and is isolated by page
path. Filtering context is carried through allowed area/history/next parameters;
the existing same-site return validation remains in force. Storage and
lyophilization saves stay on the isolate rather than jumping to a worklist.

Main Lab ID uses a compact two-column form for confirmed Final ID and instrument
details. A differing instrument organism, reference QR and history are optional
disclosures. Existing input names, validation, ownership, audit records and
scientific/custody transitions remain unchanged. Empty referral-tag cards are
omitted; available manual tags remain in a disclosure. Early Bench A batch views
omit later Main Lab results/return/banking columns; history retains them.

Validation includes service/view tests for direct form navigation, idempotent
preparation, combined Site ID and revival, invalid save behavior, save-and-next,
queue versus endorsement, preserved filter context and required Main Lab inputs.
Four JavaScript tests verify scroll/detail restoration, one-shot state, page
isolation, GET navigation and storage-denied fallback. Read-only browser review
covered the live worksheet and a disabled synthetic Main Lab form preview; no
live scientific records were changed during browser verification.

Final focused run: 63 workflow/view tests pass and all four JavaScript tests
pass. The wider 156-test run retained six failures already recorded in the
original baseline, in test_simplified_workflow. The obsolete inventory-step
assertion was updated and passed in the focused rerun. Whitespace checks pass.

## Batch lyophilization before biobanking

Final Processing now shows one batch progress summary and one batch biobanking
entry button. The button appears only when all expected isolate records exist
and every viable isolate has saved harvest/lyophilization dates and a completed
lyophilization timestamp. Closed non-viable isolates require no lyophilization.
Completed isolates remain under In Progress while their batch is incomplete.
The last completion makes the batch eligible for the Biobank tab.

Individual Open Biobanking buttons were removed from the worksheet. The batch
banking page uses a compact table of accession, confirmed ID, lyophilization date
and storage status. Staff then open the existing storage form for each isolate.
The same readiness check protects batch navigation, individual storage forms and
the final-banking service while the parent accession is locked. Temporary Site
ID storage and edits to already completed banking remain independent.

Inline worksheet saves return to the worksheet; ordinary isolate saves stay on
the isolate form. The existing scroll/expanded-section restoration continues to
apply. Browser review of the live example showed 1/3 complete and 2 remaining,
with no premature banking button. No live scientific records were edited.
Final targeted validation passed 45 tests covering the batch gate, workflow
navigation, temporary/final storage and inline save returns. Whitespace checks pass.

## Explicit batch and worklist returns

Both Back to Batch links now use a shared destination that retains later-stage
records: the banking batch when ready, otherwise batch history when the early
processing filter would omit the isolate. Back to filtered worklist and Main Lab
return links retain their explicit validated URLs. These links opt out of the
shared legacy Back-button script's browser-history override, preventing loops
through POST/redirect entries. The script URL was versioned for cache refresh.
The Main Lab header's Endorse shortcut was removed because it only opened Receiving.

Validation: 34 focused navigation/workflow tests and three JavaScript Back-link
tests pass. In the live browser, both batch buttons reached batch 6, and the
filtered worklist retained tab=action and stage=lyophilization. Main Lab's header
now contains Referral Classification and Upload ID Results, with no Endorse link.


## Laboratory carry-over, storage map and corrections (2026-12-29)

DMU endorsement records a snapshot of saved Site and confirmed Main Lab IDs in
its handoff event. The Receiving queue offers a collapsed Laboratory IDs preview.
DMU batch creation prefills Site_Org / Site_OrgName and ars_OrgCode / ars_OrgName
from the latest saved laboratory IDs. A provisional Site ID is never substituted
for Main Lab ID. Existing conflicting Raw values are retained and reported to DMU
and the handoff history. Both recording workflows remain editable; later edits do
not silently overwrite the other record. Endorsement alone creates no Raw rows.

Summary now includes live Raw organism inventory, grouped by Site ID or Main Lab
ID for the selected stage and receipt year. Existing Raw rows and new DMU-created
rows are included; missing IDs appear as Not encoded. These inventory counts are
separate from panel-based criteria, manual tagging and receiving totals. The
obsolete organism-count milestone has been removed from the five-step progress
indicator. Historical manual inventory data and register exports are retained.

Biobank Inventory > Box map displays saved database locations. The read-only
Google reference (UPDATED MAPPING NASS 2026 (FORMULA), A1:AA15) establishes the
nine-column numbered-vial format. Numbered boxes show 81 positions by default;
lettered coordinates such as B11 use their recorded row/column format. Other named
positions remain visible. The Google Sheet was not edited or imported.

Storage saves check normalized section, location, refrigerator/freezer, box and
position against other isolates. PostgreSQL transaction advisory locking serializes
storage writes across ranges, including empty positions. Whitespace/case, numeric
leading zeros and Vial/Position prefixes are normalized. An intentional shared
position requires the explicit checkbox and a note, and remains marked amber in
the map. Initial locations and changed storage values retain old/new values,
editor, timestamp and an optional change note in LaboratoryRecordChange.

Bench A/Admin can edit existing harvest and lyophilization dates without a reason.
Receipt, revival, date order and future-date checks remain enforced. Corrections
retain original values and do not rewrite workflow completion timestamps/status.
The isolate page exposes the date correction form and read-only change history.
Storage forms opened from the map keep their return context after saving.

Migration receiving.0026_laboratoryrecordchange is applied to the local development
database. Django checks and migration drift checks pass. An integration selection
passed 92 tests; the final focused carry-over/storage/date/map suite passed 16
(including two additional visual-review regressions). The broader 105-test run has
four pre-existing classification layout assertion failures, matching the earlier
effective-referral-date-tests.json report, and no errors. No live isolate data was
changed during validation.

Live visual review verified Summary's Raw inventory, the inventory-to-map link,
B11 coordinate placement, storage links and the date correction form without a
reason field. Four existing isolates share Lyophilized / Box 1 / B11 with blank
location/device/name fields; the map flags them together. These records were left
unchanged and need physical-location verification before any manual correction.
