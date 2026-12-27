# Editable print-panel organism rules

Approved request: add Include and Exclude selectors and a preview to the existing
panel settings page. Both lists accept WHONET groups, individual organisms and
existing ARSP presets. Include terms are ORed; any exclusion wins. No nested
conditions, extra page or change to encoding, breakpoints or PAN S.

Store include_rules and exclude_rules as lists of existing scope|code tokens on
AntibioticPrintPanel. Empty stored include rules preserve legacy scope matching.
The editor defaults its Include list to the chosen scope; an explicitly submitted
empty Include list is invalid. Old clients that omit the new controls preserve
saved membership. Excluded or missing references never silently broaden a rule.

Use one pure matching helper for the preview and Raw/Final PDF panel selection.
Keep existing specificity precedence. At equal specificity prefer the panel
whose original scope directly matches the organism; if multiple other custom
panels match, retain the existing report fallback instead of choosing arbitrarily.

Preview reads current unsaved selections, displays a total and up to 200 sorted
matching organism codes/names, and never saves. More-specific panels can still
override a group's printed antibiotics; preview is membership, not precedence.

Use two searchable multiselects with removable selected-rule summaries, a Preview
button and a scrollable result list. Save persists rules with the existing panel.
Changing rules clears a stale preview and participates in unsaved-change checks.
Optional WHONET coverage review is disabled for custom memberships, because the
existing coverage tool describes the original scope rather than arbitrary rules.

Verify persistence, exclusions, additional includes, individual overrides, empty
and invalid inputs, stage switches, preview read-only behavior and legacy fallback.
Create an additive migration; do not change the configured application database
until its intended local V2 target is established.
