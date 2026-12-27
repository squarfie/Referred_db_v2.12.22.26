# Panel Organism Rules Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Editable Include/Exclude membership and read-only preview on print panels.

**Architecture:** Two additive JSON list fields on the current panel model, a pure
matcher shared by preview and printing, and the existing settings form/template.

**Tech Stack:** Django, existing PostgreSQL model, plain JavaScript; disposable
SQLite for automated validation.

**Spec:** ../specs/2026-12-26-panel-organism-rules-design.md

## Constraints and review focus

- Exclusions win; empty legacy includes retain original scope.
- Missing fields on legacy POSTs must not clear saved membership.
- Preview must use unsaved rules, reject invalid references, and never save.
- Preview and both printing stages must match the same organisms.
- Preserve panel specificity and avoid arbitrary selection for overlapping rules.
- Preserve prior uncommitted print-panel UI changes and avoid production data writes.

### Task 1: Rules, persistence and preview

Files: apps/home/models.py, migrations/0059_*, panel_organisms.py,
print_panels.py, print_panel_settings.py, test_print_panel_rules.py.

- [x] Write failing request/printing tests for rules, exclusions, legacy behavior,
  stage flags, invalid inputs, individual precedence and read-only preview.
- [x] Run tests and confirm expected failures.
- [x] Implement shared matching, additive fields/migration, form validation and
  the preview action on the existing route.
- [x] Run focused tests and migration drift checks.

### Task 2: Existing-page controls and integration verification

Files: templates/settings/antibiotic_print_panels.html,
static/assets/js/antibiotic-print-panels.js, test_print_panel_navigation.cjs.

- [x] Add Include/Exclude controls, preview results and stale-preview handling.
- [x] Extend dirty tracking and ensure all selected rules are submitted.
- [x] Test focused JavaScript behavior and inspect the rendered page.
- [x] Run the project suite, compare known baseline failures, obtain one read-only
  review, and report migration/application status precisely.

## Execution record

- Existing branch feat/group-first-print-panels contains the prior approved work.
- Verified the configured development target as local PostgreSQL referred_db,
  checked its migration state, then applied additive migration 0059 successfully.
- 33 focused Django tests and 9 Node tests passed; no migration drift detected.
- Full suite: 844 tests, 29 failures, 9 errors, 9 skips. Failing methods and case
  counts match the unchanged 826-test V2 baseline.
- Read-only review identified unavailable saved references being dropped from
  form choices. Retained those choices and added two regression tests.
- Verified layout and an unsaved 165-organism preview in the local running app.
  No actual panel configuration was saved and no production changes were made.
