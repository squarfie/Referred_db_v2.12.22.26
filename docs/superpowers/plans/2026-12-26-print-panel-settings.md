# Print Panel Settings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Simplify group-first antibiotic panel configuration for Raw/Final printing.

**Architecture:** Reuse AntibioticPrintPanel and the current PDF selector. Add GET
selection of a scope to the existing settings view and restyle its template.

**Tech Stack:** Django forms/views/templates, existing CSS, plain JavaScript.

**Spec:** ../specs/2026-12-26-print-panel-settings-design.md

## Global Constraints

- Encoding and editing retain their existing Show All / Show Panel behavior.
- PAN S and referral counting are outside this change.
- No migration, new panel model or new Settings page is needed.
- Existing stage settings are retained.

## Review Focus

- Opening an existing scope must update its record rather than duplicate it.
- Invalid submissions must retain entered order and selected stages.
- Navigation to another scope must protect unsaved changes.
- Report fallback and encoded out-of-panel results must remain available.
- A group with no saved panel must start a new panel with both stages enabled.

### Task 1: Scope selection in the existing editor

**Files:** apps/home/print_panel_settings.py; apps/home/test_print_panels.py

**Interface:** GET print_panel_settings?scope=<scope>|<code> selects or creates a
panel editor. Existing POST and edit URLs continue to work.

- [x] Add request tests for existing/new/invalid scope selection, saving an
  existing selection, and invalid POST order preservation.
- [x] Run tests and confirm missing selection behavior fails.
- [x] Add validated scope selection and put organism groups first in choices.
- [x] Run panel settings and print-preservation tests.

### Task 2: Simplify the editor and verify printing scope

**Files:** apps/templates/settings/antibiotic_print_panels.html

**Interface:** Existing PrintPanelForm fields and routes; no encoding changes.

- [x] Render a prominent group selector, conditional editor, searchable test
  lists, concise printing options and secondary coverage/matrix controls.
- [x] Load the selected group's saved panel and protect dirty edits when switching.
- [x] Verify group filtering/opening and inspect the editor in the running browser;
  add/remove/reorder/save remain covered by focused automated checks.
- [x] Run relevant tests and Django checks; inspect diff and confirm no encoding,
  interpretation or schema changes. Leave source changes available for review.

## Execution record

- Branch: feat/group-first-print-panels, based on 41d7886.
- Ruling: use the clean V2 checkout on a feature branch; no extra worktree or
  process questions, consistent with the user's request for a simple workflow.
- Ruling: use disposable SQLite settings for local checks because local
  PostgreSQL was unavailable during review; never connect tests to production.
- Integration: the user updated REFERRED_DB to V2 commit 41d7886. Changes were
  applied there after checking the patch against that exact baseline. This is
  now the authoritative checkout for this feature.
- Review: fixed failed-save and same-group navigation dirty-state gaps; added
  three executable Node regression tests and retained bound fields when scope
  is missing. Tests failed before each fix and passed afterward.
- Full-suite comparison: baseline 826 tests and integrated 831 tests report the
  same 29 failures, 9 errors and 9 skips. No new failing case was introduced.
- Browser follow-up: verified group search, separate source labels, opening the
  editor and the final layout in the user's existing Brave window. Group search
  keeps ARSP and WHONET matches distinct when they share a code. The group
  selector collapses after opening; generic Clear selection buttons are disabled
  for the two editor lists. All 15 Django and 7 Node focused tests pass.
