# Organism-group-first print panels

The user approved a simpler panel editor and then limited panel application to
Raw and Final printing. Encoding and editing retain their existing Show All /
Show Panel behavior. PAN S and referral counting are outside this change.

Use the existing AntibioticPrintPanel records, permissions and PDF selection
logic. No migration, new panel model or new Settings page is needed.

## Approach

Refine the existing editor rather than adding a wizard or making the assignment
matrix the main workflow. Choose an organism group first, load its saved panel
if one exists, select and arrange tests, choose Raw/Final printing and save.
Keep individual-organism exceptions available in the same selector. Show the
antibiotic editor only after choosing a group. The matrix and WHONET coverage
review remain optional secondary tools.

Selecting another group must not silently discard unsaved panel changes.
Invalid POST data must retain selected tests, their order and inline errors.
Selecting an existing group must edit its panel rather than create a duplicate.
New panels default to both printing stages. Existing stage settings are retained.

Print behavior remains organism-specific: Site ID selects the site pane and
ARSRL ID selects the retest pane. Existing panel precedence, catalog visibility,
encoded out-of-panel results and no-panel fallback are preserved. Print panels
do not control breakpoint interpretation or encoding test availability.

## Verification

Exercise group selection and saved-panel update through Django requests; retain
existing order, duplicate-scope, permissions, coverage and print-preservation
tests. Test with an isolated disposable database and visually inspect a rendered
editor when browser tooling is available. Report limits of SQLite validation.
