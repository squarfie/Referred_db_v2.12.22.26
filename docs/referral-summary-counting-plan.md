# Referral Summary counting agreement

User confirmation: standard worksheet items count automatically from encoded Raw
data without a separate Passed status requirement. Settings now separates two
workflows: Panel-based criteria count encoded enRIS automatically and inherit the
panel's organisms; Other / manual criteria count saved isolate tags. The user
explicitly expanded the panel workflow from PAN-S only to other interpretations
with ANY/ALL. There is no repeated organism selection in that workflow.

## Current implementation and verification

Enabled manual criteria appear as rows in their category for the selected
tagging stage, including zero-count rows. Their counts use distinct manually tagged
isolates. Creating a category or match-type dropdown option alone is not a
criterion and does not create an inventory row. Historical tagged criteria remain
visible. No separate inventory record is needed for each criterion.

Two focused regression tests pass, covering new zero-count Summary rows, counts
after manual tagging, an untagged row remaining zero, and distinct category totals.
The Settings introduction now describes this manual-counting behavior.

Panel-based automatic PAN-S and configurable interpretation/ANY/ALL rules are
implemented. Other automatic default inventory items remain pending. Receiving totals,
the manually tagged N439 row, and custom criterion tags retain their behavior.
See pan-s-counting-validation.md for the encoded-enRIS rule and test setup.

## Default inventory from the supplied handoff

- General: Overall Received, Overall Rejected, Overall Accepted, FOR N439.
  Receiving totals come from physical receiving records; automatic N439 should
  count distinct isolates using the existing encoded indicators.
- Structured survey: ECO, KPN, PAE, ABA each have PAN Susceptible (5) and CARBA
  (15); neonatal KPN has CARBA Susceptible (5) and CARBA Resistant (15); SAU has
  PAN Susceptible (5) and ICR or OXA/FOX Resistant (15); EFA has PAN Susceptible
  (5) and VAN Resistant (15). Quotas are annual.
- Emerging resistance: ECO, KPN, PAE, ABA, SAU, EFA, EFM, SGC, SPY.
- Serotyping/sequencing: HA-, NGO, NME, SPN, fastidious Others; ECO O157:H7,
  SAL, SHI, VI, Others (Aeromonas); Other Organisms (PMI, PPM).

These names reproduce the supplied configuration reference, not new clinical
definitions. Automatic matching must use approved organism-specific definitions,
catalog references and explicit eligibility rules. Matching an inventory row does
not establish that an isolate was actually serotyped or sequenced.

Keep the existing Settings and Summary pages. Remove the obsolete No Result
Encoded, Pending/Ongoing, Failed AST, Failed ID and AST, and Passed display rows.
Do not use the printing-only panels as an unapproved PAN Susceptible definition.
