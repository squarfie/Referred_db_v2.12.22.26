# Print panel settings validation

Integrated into `REFERRED_DB` on `feat/group-first-print-panels`, based on V2 commit `41d7886`.

## Changes checked

- Group-first selection opens an existing panel or a prefilled new panel.
- Ordered tests and Raw/Final printing settings survive validation errors.
- Failed saves and reopening the same group preserve unsaved-change warnings.
- Existing PDF fallback and encoded out-of-panel result preservation are retained.
- Include/Exclude organism rules use the same matcher for preview and Raw/Final printing.
- Encoding/editing, PAN S and referral counting are unchanged.
- Additive migration 0059 adds two rule fields to the existing print-panel model.

## Full-suite comparison

| Result | Unchanged V2 baseline | Integrated changes |
|---|---:|---:|
| Tests run | 826 | 844 |
| Failures | 29 | 29 |
| Errors | 9 | 9 |
| Skips | 9 | 9 |

The failing test methods and their case counts are identical before and after
the change. Validation used disposable SQLite databases, not PostgreSQL or
production data. This does not establish that the broader application suite is green.

Command: `manage.py test apps --settings=panel_test_settings --noinput`.
The temporary test settings and JSON summaries are under `outputs/panel-settings`
in the enclosing workspace; they are not application configuration.

## Existing failures

- `apps.authentication.tests.PasswordResetSecurityTests.test_expired_link_is_rejected`
- `apps.authentication.tests.PasswordResetSecurityTests.test_valid_link_resets_once_and_reuse_fails`
- `apps.laboratory.test_biobank_inventory.BiobankInventoryTests.test_identical_ranges_at_different_sites_have_separate_print_targets`
- `apps.laboratory.test_biobank_inventory.BiobankInventoryTests.test_site_search_finds_complete_batch_beyond_old_record_limit`
- `apps.laboratory.test_inventory_grid_rows.InventoryGridRowTests.test_inventory_column_form_explains_the_three_column_types`
- `apps.laboratory.test_main_lab_batch_accordion.MainLabBatchAccordionTests.test_complete_large_batch_is_never_split_between_pages`
- `apps.laboratory.test_main_lab_batch_accordion.MainLabBatchAccordionTests.test_same_ranges_from_different_sites_stay_separate`
- `apps.laboratory.test_receipt_workflow_tabs.ReceiptWorkflowTabsTests.test_bench_a_stage_badges_match_tasks_and_ignore_search`
- `apps.laboratory.test_revival_before_id.RevivalBeforeIdentificationTests.test_site_banking_remains_pending_and_can_be_queued_for_main_lab_id`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_lyophilization_uses_main_lab_id_without_reentering_organism`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_main_lab_records_distinct_final_id_on_manual_id_completion`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_main_lab_undo_icon_reverses_only_unacknowledged_batch_handoff`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_single_final_id_picker_defaults_instrument_result_to_final_id`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_site_id_correction_requires_no_reason_but_preserves_audit`
- `apps.laboratory.test_simplified_workflow.SimplifiedWorkflowTests.test_temporary_banking_decision_is_completed_and_logged`
- `apps.laboratory.test_workflow_ux.WorkflowUXTests.test_history_scope_survives_batch_and_isolate_navigation`
- `apps.receiving.test_qr_delete.QrAcknowledgmentAndDeletionTests.test_manual_lab_confirmation_link_available_on_endorsed_batch`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_all_roles_can_use_shared_receiving_without_laboratory_custody_or_delete (role='Checker')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_all_roles_can_use_shared_receiving_without_laboratory_custody_or_delete (role='DMU Encoder')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_all_roles_can_use_shared_receiving_without_laboratory_custody_or_delete (role='Verifier')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_all_roles_can_use_shared_receiving_without_laboratory_custody_or_delete (role='Manager')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Admin')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Secretariat')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='LAB Encoder')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Laboratory Staff')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Checker')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='DMU Encoder')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Verifier')`
- `apps.receiving.test_shared_access.SharedReceivingAccessTests.test_every_role_can_open_receiving_and_read_existing_custody_history (role='Manager')`

## Existing errors

- `apps.laboratory.test_receipt_workflow_tabs.ReceiptWorkflowTabsTests.test_dmu_created_matching_batch_is_excluded_without_laboratory_link`
- `apps.laboratory.test_receipt_workflow_tabs.ReceiptWorkflowTabsTests.test_receipt_stays_pending_until_every_range_has_a_batch`
- `apps.laboratory.test_site_inventory.SiteInventoryTests.test_additional_rows_share_the_range_limit_and_survive_matrix_saves`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_secretariat_landing_keeps_lab_confirmation_in_laboratory_module (roles={'Admin'}, status='endorsed')`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_secretariat_landing_keeps_lab_confirmation_in_laboratory_module (roles={'Secretariat', 'LAB Encoder'}, status='endorsed')`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_secretariat_landing_keeps_lab_confirmation_in_laboratory_module (roles={'Secretariat'}, status='endorsed')`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_secretariat_landing_keeps_lab_confirmation_in_laboratory_module (roles={'Admin'}, status='received')`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_secretariat_landing_keeps_lab_confirmation_in_laboratory_module (roles={'Admin'}, status='lab_received')`
- `apps.receiving.test_qr_receive.QrReceiveActionTests.test_shared_receipt_view_never_exposes_laboratory_confirmation`

## Layout follow-up

The initial in-app browser could not reach the preview server. Subsequent
verification used the user's running Brave window at `127.0.0.1:8000`.
Verified EBC filtering, separate ARSP/WHONET source headings, explicit selection
of the ARSP group, opening its new-panel editor, the compact Change group
header, aligned test lists and removal of duplicate Clear selection buttons.
No panel was saved during this browser check.

## Include/Exclude rules verification

All 33 focused Django tests and all 9 Node search/navigation tests passed.
The full-suite comparison above includes the organism-rule implementation,
historical RIS-only printing regression check and layout refinements.
JavaScript syntax, migration drift and git diff whitespace checks passed.

Verified the new controls in Brave against the local running application.
An unsaved EBC preview with SAL_SHI excluded returned 165 matching organisms
and displayed its read-only status. No panel was saved during this check.
The ARSP EBC preset already excludes Salmonella and Shigella; alternatively,
users can include WHONET Family EBC and explicitly exclude SAL_SHI.

Migration 0059 was applied successfully to the verified local PostgreSQL
development database after isolated validation. No deployment or production
data change was performed.

## Automatic panel name

Verified in a separate Brave tab that opening a new ARSP EBC panel prepopulates
the editable name with Enterobacterales excluding Salmonella and Shigella.
The field is always visible after the organism selections and preview, before
Panel antibiotics. Changing Include choices
immediately updates the name from the selected group/organism descriptions;
multiple inclusions produce a combined name, limited to the model's 150 characters.
Users can edit the generated name. A subsequent Include change generates a fresh
name, as requested. Merely opening a saved panel preserves its saved name.

Verified in Brave: EBC to NON_EBC updated the name, a manual name edit worked,
and selecting STA afterward replaced it with Staphylococcus spp. This used a
separate verification tab; no configuration was saved. All 12 Node tests pass.
