# Shared print panels and automatic PAN-S

The existing AntibioticPrintPanel record now has an opt-in pan_s_enabled switch.
The existing settings editor saves this switch with its organism Include/Exclude
rules, tests, printing stages and active flag. No second panel setup was added.
Migration 0060 adds this one Boolean field, default false for existing panels.

## Counting definition

- Use the same panel specificity and organism matching as printing. A more
  specific panel without PAN-S enabled does not fall back to an enabled ancestor.
  Ambiguous equal-priority custom matches never pick a panel arbitrarily.
- Panel test codes resolve to distinct antibiotic base codes. Every required
  antibiotic must have encoded enRIS S (ALL matching). A disk or MIC encoded S
  can satisfy an antibiotic; duplicate methods do not increase counts. Conflicting
  encoded interpretations for that antibiotic disqualify the isolate.
- Referral reads ab_Disk_enRIS and ab_MIC_enRIS from AntibioticEntry in Raw data;
  Confirmatory reads ab_Retest_Disk_enRIS and ab_Retest_MIC_enRIS. Calculated RIS
  never substitutes for blank enRIS. I, R, NS, SDD, placeholders and missing
  required antibiotics do not qualify. Numeric values alone do not qualify.
- Unknown catalog tests or empty requirements disable counting for that panel.
  Catalog print visibility cannot silently remove an antibiotic requirement.
- Encoded Raw records qualify without a separate workflow Passed status or Final
  Data record. Referral uses Site_Org; Confirmatory uses ars_OrgCode. Year comes
  from linked laboratory receipt date, then Referral_Date, RefDate, Default_Year.
  Site comes from normalized Raw SiteCode. Existing site/week filters apply.
- Summary shows Automatic PAN-S (configured panels), with linked matching Raw
  records and CSV/export counts from the same evaluation. Manual criteria/tags
  and their distinct-isolate total remain separate; no tags are generated.
- No annual quota is invented for the combined EBC test row. Organism-specific
  default quota reporting and the other automatic inventory rows remain pending.
- Only antibiotics configured in the panel participate. The result means
  susceptible across that panel, not susceptibility to every possible drug.

## EBC development test configuration

Created local panel 1: TEST EBC PAN-S - CIP + GEN + MEM, ARSP_Group EBC
(Enterobacterales excluding Salmonella/Shigella), CIP_NM, GEN_NM and MEM_NM;
Raw and Final printing, active and PAN-S counting enabled.

The seed command verifies matching human CLSI 2026 Table 2A-1 entries in the
bundled WHONET Breakpoints.txt and unambiguous MIC catalog identities before
writing. It does not change breakpoint values, isolates or manual tags. Preview:
manage.py seed_ebc_pan_s_test; apply: add --apply. Existing EBC panels are retained
unchanged, so rerunning cannot overwrite user configuration.

This is a limited demonstration set with local breakpoint coverage, not a
complete or approved CLSI M100 Ed36 PAN-S panel. Coverage alone is not a
laboratory-approved required antibiotic set or an intrinsic-resistance policy.
Laboratory review is needed before using these test-panel counts operationally.

## Validation

- 59 focused Django tests passed, including 12 new PAN-S tests: all-S, missing,
  uninterpreted, non-S, calculated-S/blank-enRIS, conflicts, duplicates, stages,
  EBC exclusions, hidden columns, unknown tests, precedence, filters, Summary,
  export and drilldown, and invalid form submissions.
- 12 JavaScript navigation/name tests passed; syntax and whitespace checks passed.
- Migration drift check: no changes detected. Migration 0060 applied successfully
  to the verified local PostgreSQL referred_db database (localhost / ::1:5432).
- Full suite: 856 tests; 29 failures, 9 errors and 9 skips. Failing methods and
  case counts match the unchanged V2 baseline (826 tests); no new failures/errors.
- Browser verified the saved three tests, PAN-S control, Raw/Final controls, and
  automatic EBC Summary row in the existing local app. No real isolate/tag edits
  were performed. No production deployment or database change was performed.

CLSI edition/method reference consulted:
https://clsi.org/shop/standards/m100/

## Visible demonstration records and Referral Criteria controls

Created four clearly labelled synthetic Raw records in the local database,
year 2026, CRH (Week 1), ECO within EBC:

| Accession suffix (prefix TEST-PANS-EBC-2026-) | Encoded results | Expected count |
|---|---|---:|
| ALL-S | CIP S, GEN S, MEM S | 1 |
| MISSING | CIP S, GEN S, MEM absent | 0 |
| RESISTANT | CIP S, GEN R, MEM S | 0 |
| AUTO-ONLY | All calculated RIS S; encoded enRIS blank | 0 |

Both site and retest fields follow these cases. The local command verified only
ALL-S qualifies at both stages. No real patient data, receiving totals or manual
tags were changed. The synthetic batch/records use explicit TEST/SYNTHETIC names.
Preview with manage.py seed_pan_s_demo_results; --apply creates once and retains
existing fixtures on rerun. It refuses partial/colliding reserved accessions or
changed panel requirements instead of overwriting records.

The Referral Criteria list now includes automatic panel-based PAN-S rows, labelled
Automatic and linked to Edit panel. This is a view of existing configuration,
not a duplicate manual criterion. Search includes these rows.

The final UI has two tabs: Panel-based criteria and Other / manual criteria.
Panel-based criteria select one saved panel, a Summary label, encoded interpretation,
ANY/ALL and counting stages. No organism field is shown or required: group membership
is inherited from the panel's Include/Exclude rules. A nullable FK antibiotic_panel
(migration 0061, applied locally) stores this link; antibiotic sets are not copied.
Other / manual criteria retain the original organism-specific form and tagging.
Linked panels are protected from deletion; disable or detach them first.

The user explicitly requested other automatic interpretations beyond PAN-S. All
panel-linked criteria now evaluate encoded enRIS automatically; they are excluded
from manual tagging choices, manual Summary rows and manual totals. ALL requires
every panel antibiotic to match, including completeness. ANY requires one matching
antibiotic and does not require results for other antibiotics. Nonempty conflicting
enRIS values fail matching. Exact S, R and NS are supported; I_R permits I or R,
SDD_R permits SDD or R. S + ALL is saved with PAN-S behavior; other combinations
are saved as interpretation rules. Unknown results and calculated RIS never count.

The Summary section is now Automatic panel-based criteria; each count links to
the matching rule's records. Category totals deduplicate Raw records across rules.
The built-in panel PAN-S switch remains S + ALL. A separate labelled test criterion
TEST EBC - ANY encoded R was saved through the browser without an organism field.
Browser verification: CRH 2026 Referral shows PAN-S 1 (ALL-S synthetic record),
R + ANY 1 (RESISTANT synthetic record), automatic distinct total 2 and manual total 0.
The physical receiving cards retain 18 received / 4 rejected / 14 accepted.

Final expanded checks: 60 focused Django tests and 12 Node tests passed before
the final fixture-verification regression. Full suite: 862 tests, 29 failures,
9 errors, 9 skips; failing methods/case counts match the unchanged V2 baseline.
The fixture helper now filters the built-in PAN-S rule when verifying its controls,
so additional interpretation rules cannot make fixture verification fail.
The final 25 form/counting tests, including that regression, passed.

## Editable automatic count columns

Classify Isolates now has an Automatic panel-based criteria card with one column
per active rule. It lists encoded Raw records, including Raw-only synthetic
records, separately from the existing receiving/manual-tag cards. Both datasets
use the shared Rows per page selector: 25 by default, with 50/100 options. Each
card keeps its own pagination; the existing Save All Changes submits both kinds
of edits in one transaction.

Migration 0062 adds PanelCountOverride keyed by Raw record, stage and either the
source panel or configured criterion. Exactly one rule reference is required;
unique constraints prevent duplicate adjustments. included=True/False records a
manual inclusion/exclusion; included=None restores the live automatic result.
The last editor, timestamp and version are recorded. These are counting overrides,
not edits to enRIS, AST values, receiving totals or manual referral tags.

Checks initially follow the automatic results. Changing a checkbox and saving
stores an adjustment. A saved untick displays Manually excluded in a highlighted
cell and remains excluded on Summary refresh, exports and drilldowns. An explicit
tick can manually include an otherwise incomplete/nonmatching result if the panel
still applies to the organism/stage. Missing results continue to fail the automatic
baseline. An unchanged default-unchecked box does not freeze future calculations.
Use automatic values restores computed checks for the Raw records on the page
when saved. Inactive, out-of-scope or invalid panel requirements cannot be forced
into counts through a checkbox. Dormant overrides remain ignored outside scope.

Stage permissions are reused. Raw records are locked while saving; original
versions and computed values are compared to reject stale edits. Adjustments are
stage-specific. The obsolete no-criteria warning banner was replaced by a short
instruction; unrelated unavailable manual criteria remain disabled.

Validation: initial focused run passed 55 tests after updating the old warning
presentation assertion. The full suite, including the separate configured-rule
override case, ran 871 tests with the same 29 failures, 9 errors and 9 skips as
the baseline. Migration drift check passed; 0062 applied successfully to the
verified local PostgreSQL development database.

Browser verification: unticked only TEST-PANS-EBC-2026-ALL-S in its PAN-S column,
saved one adjustment, refreshed and observed Manually excluded. Summary PAN-S
dropped from 1 to 0 and R + ANY remained 1. This synthetic exclusion is deliberately
left saved for user inspection at that point. No real patient results were edited.

### Counting layout and default FOR N439 column

The Isolate counting table now includes FOR N439 before its automatic rule
columns, including when no panel rules exist. It reads and updates the existing
receiving tag for linked Raw records. Raw records without a receiving link have
a disabled N439 box. The two views of the same receiving tag stay synchronized;
saving consistent edits writes one correction event, rather than a second flag.

Desktop filters, including Apply, occupy one row. The table has a taller scroll
area; its header group stays fixed while rows scroll, and accession numbers stay
fixed horizontally. Browser scrolling confirmed the header remains visible.

The four owned synthetic accessions were shortened, in scenario order, to
TEST-CRH-0001 through TEST-CRH-0004. Their Raw IDs, AST entries and saved overrides
were preserved. No real accessions or results were changed. In the browser,
re-ticking TEST-CRH-0001 in PAN-S and saving cleared its saved exclusion. Summary
then showed PAN-S 1 and R + ANY 1, superseding the earlier saved exclusion.

Validation: 39 focused tests passed, covering reticking, legacy fixture renaming,
and the shared N439 tag. The full suite ran 874 tests with the same 29 failures,
9 errors and 9 skips as the recorded baseline; no new failing cases. The final
header-group CSS adjustment was checked by scrolling in the browser.

### Optional eligibility and first-N limits on configured panel criteria

Migration 0063 adds `quota_period` (year/month, default year) and `minimum_age`
to Referral_Criteria. PanelReferralRuleForm also exposes the existing maximum age
(`Ref_age`), age unit, specimens and quota. Saving and editing persist specimen
selections through the existing many-to-many relation; clearing removes restrictions.
The panel continues to supply organism membership and antibiotic requirements.

The optional limit counts the first N qualifying Raw records per criterion and
sentinel site, resetting each calendar year or month. The order is the existing
monitoring/receipt date, then Raw primary key for ties. All eligibility and encoded
AST checks run before the limit. Search, organism display filters and saving a
single page cannot restart it. Saved manual exclusions free a place for the next
matching record; restoring an earlier match can displace a later record. Explicit
manual inclusions still respect age, specimen, organism, stage and count limits.
Rows outside the count limit show “Limit reached” with disabled count boxes.

Age bounds are inclusive, in completed calendar years/months/days at specimen
collection. Valid birth and specimen dates take precedence. Without both dates,
only encoded Age in years can satisfy an age rule; day/month ages are not guessed.
Missing required age or selected specimen type fails eligibility. Blank bounds
and empty specimen selections impose no restriction. Limits apply separately to
each configured rule; built-in panel PAN-S remains unrestricted.

Summary, export and drilldown share the limited result set. Summary and export
identify the period; yearly summary cells do not compare monthly totals against
a single-month quota for coloring. Printing and encoded patient/AST data are not
changed by counting eligibility.

Validation: 58 focused tests cover saved settings, cleared specimen restrictions,
invalid/reversed limits, age/date boundaries, per-site yearly/monthly resets,
both stages, missing metadata, pagination, overrides and exports. Full suite:
883 tests, with the same 29 failures, 9 errors and 9 skips as baseline, no new
failing cases. Migration drift and whitespace checks pass. Migration 0063 was
applied to the verified local referred_db; the new controls render on the existing
Panel-based criteria page. Existing local test rules were not restricted or edited.

### Code labels and compact criteria form

Interpretation choices now display R, I, S, SDD and NS; the existing combined
rules display I / R and SDD / R without changing their stored values. Standalone
I and SDD matching was added. Encoded values are matched exactly after existing
case/whitespace normalization; words such as Resistant are not matched as R.
Migration 0064 updates model choices and is applied locally. Optional-limit
labels and instructions were shortened, and the mode tabs now have a clear active
state. Browser inspection verified the tabs, compact form and code-only dropdown.
The 46 focused criteria/counting tests pass; migration drift and whitespace checks pass.

Effective ranges now use Raw Referral_Date, falling back only to the receiving
accession's date_referred. Both endpoints are inclusive. Manual criteria filter
tag availability, Summary, exports and drilldown using that same range; existing
tags remain stored when out of range. Panel-based forms expose and validate the
existing effective_from/effective_to fields. Report-year grouping and first-N
ordering continue using the existing receipt/reporting date. No migration needed.
Validation: 51 focused form/count/date tests pass. The broader 65-test selection
also exposed four older classification UI assertions that expect the former
accordion/separate-N439 layout; those presentation assertions remain unresolved.
The unified accession pagination now clears model ordering before SQL UNION,
which avoids SQLite compound-query errors during validation.
