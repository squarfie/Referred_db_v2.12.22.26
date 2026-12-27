# REFERRED DB — Version 2

REFERRED DB is a Django-based laboratory data management system for referred isolate records, antimicrobial susceptibility data, final reports, WGS outputs, concordance analysis, and turnaround time monitoring.

The project follows the structure and workflow patterns of the EGASP project and is based on the Argon Dashboard Django template.

## Day-to-day workflow

1. **Secretariat receiving.** Record incoming referrals, generate a receiving label or QR code, and endorse the receipt to the laboratory. The receiving dashboard and tracking history show handoffs and recorded actions.
2. **Laboratory receiving and Bench A.** Confirm receipt, enter isolate totals and accession ranges, record custody and organism counts, and follow the worklist for revival and site identification. The workflow also tracks lyophilization and storage when applicable. The monthly laboratory register provides a view and exports of receiving records.
3. **Main Laboratory and biobank.** Use the Main Laboratory worklist for isolates requiring confirmatory work. It supports recording final identification and tracking retrieval from temporary storage, lyophilization, and biobank storage. The inventory provides storage details and label printing.
4. **DMU encoding.** Confirm the laboratory handoff and create or open the corresponding data batch. Enter or import raw referral records, validate demographics and accession details, and record site and ARSRL organism and antimicrobial susceptibility testing (AST) results as applicable. Spreadsheet field mapping and batch tools support encoding and review.
5. **Verification and release.** Submit eligible batches through the Verification workspace. Cases support reviewer comments, corrections, and status tracking through approval, head sign-off, and release. The system controls when case outputs can be used based on verification status. Raw and final record views and report outputs remain distinct.

Sign in with an authorized account and use the sidebar to find the workspaces available to your role. Staff roles include Secretariat, LAB Encoder, Laboratory Staff, DMU Encoder, Verifier, Checker, Manager, and Admin. Menus and edit permissions vary by role; seeing a record does not necessarily allow editing or releasing it.

## Referral monitoring

- **Summary** groups receiving and referral classifications by the selected cohort, with available date and site filters. Category totals use distinct isolates where appropriate, so multiple criteria matches do not mean multiple physical isolates.
- **Classify** lets authorized users select the configured criteria for an isolate. Referral and confirmatory tags are separate and use the applicable organism at each stage. The page groups criteria by category and keeps the selected cohort when exporting the summary.
- **FOR N439** is an independent manual isolate tag shown in the monitoring summary. It is not inferred from an AST entry or its antibiotic's N439 setting. The tagged-isolate total is separate from the AST-based N439 calculations.
- Referral eligibility is not a prerequisite for a received isolate to be represented in the physical inventory.

## AST, reports, and analysis

| Area | Current behavior |
| --- | --- |
| AST entry and reference data | Forms use configured organism and antibiotic references, WHONET codes, breakpoints, and panel selection. The AST form validator accepts blank interpretations or `R`, `I`, `S`, `NS`, and `SDD`. Disk values are whole numbers; MIC values can be decimal. Numeric results can be blank, and the separate MIC operand can be blank or one of `<`, `>`, `<=`, and `>=`. |
| Laboratory reports | Generate raw and final laboratory PDFs through the respective batch workflows. Batch layouts generally place up to two isolates on a page and adapt to recommendation content. Review the final PDF before release. |
| Concordance and emerging resistance | Review concordance by batch or accession, access report history and exports, and use the emerging-resistance and WGS classification views. |
| Turnaround time (TAT) | Track running cases, review and analyze recorded steps, and export tracking, owner-performance, or IPCR-related data where available. |
| WGS | Link sample information and import or review outputs from BactScout, GTDB-Tk, GAMBIT, MLST, CheckM2, AssemblyScan, and AMRFinderPlus. Custom pipeline records have their own field mapping, upload, and export tools. |
| Settings | Authorized staff manage site, organism, specimen, antibiotic, breakpoint, phenotype, recommendation, referral-criterion, reporting, and TAT reference settings. |
| Exports | Use the Export controls on the relevant page. Options are page-specific; check the selected cohort or filters before exporting. |

WHONET-coded references and panel selection are already used in the checked-in application. This does not imply that a new WHONET resource has been imported, a new breakpoint set is active, or an existing database has been migrated.

## Version 2 — WHONET references and configurable antibiotic panels

Version 2 introduces folder-based WHONET reference synchronization and organism-specific antibiotic print panels. Existing laboratory records, AST interpretation, encoding workflows and report templates remain supported.

### WHONET reference synchronization

The `Resources/` directory contains the local WHONET reference files:

- `Organisms.txt`
- `Antibiotics.txt`
- `Breakpoints.txt`

Admin and Checker users can open **Settings → WHONET Resources**, preview additions and download a read-only ZIP containing eight review CSVs. Web apply is disabled by default; enabling the Django setting `WHONET_WEB_SYNC_ENABLED = True` permits Admin users only to apply after explicit confirmation and digest validation. Successful web applies record the user, timestamp, resource digest and counts atomically with the import; the page displays the latest 20 entries. Command-line imports do not create these web history entries. Future reference updates can be made by replacing the source files and repeating synchronization. PostgreSQL continues to serve the reference tables used by data entry, reports and interpretation.

Synchronization preserves existing catalog entries, local visibility flags and saved breakpoint records. New antibiotic tests are initially hidden. Compatible unconditional human CLSI breakpoints are imported. Conflicting existing breakpoint values, unsupported scopes and ambiguous references are shown in the preview for review.

The importer matches existing general CLSI references, excluding specimen-specific records. It accepts numeric I and SDD intervals and rejects reversed ranges. Existing differing thresholds are retained for review rather than overwritten. AST breakpoint selection uses the specimen year, falling back to an available previous year when needed; historical saved results are not automatically recalculated by synchronization.

### Antibiotic panel configuration

**Settings → Antibiotic Panels** opens the assignment matrix. Manage antibiotic test assignments using checkboxes, search by antibiotic name or WHONET test code, filter by Disk or MIC, and select which organism or group columns to display. Use the individual panel editor to create a panel, configure the print sequence, select Raw and Final printing availability and activate or deactivate the panel.

The system includes 17 editable ARSP workbook panels based on `CLSI_ORG_ATC_for_annual_TIERS_ONLY.xlsx`. Their bundled definitions are in `Resources/arsp_print_panels_2025.json`. The panel group mapping uses the existing WHONET organism classifications, including separate Salmonella/Shigella and Enterobacterales groups and specific non-enterobacterales exclusions.

| Workflow | Version 2 behavior |
| --- | --- |
| Raw and Final PDF printing | Active matching panels determine the antibiotic columns and their order. Disk and MIC tests of the same antibiotic share a printed column. |
| Encoding | Uses the existing breakpoint-based antibiotic selection. |
| AST interpretation | Uses the existing breakpoint lookup and interpretation logic. |
| Additional encoded antibiotics | Included in reports subject to existing catalog print visibility and report capacity. |
| Organisms without an active matching panel | Use the existing breakpoint-based print panel. |

Individual organism and catalog-group panel assignments take priority over the ARSP workbook group. The workbook import configures print panel membership and order. Tier-specific and specimen-specific reporting rules are separate from this configuration. Unavailable workbook test codes are retained for reference, and existing catalog visibility settings continue to govern printed columns.

### Upgrading an existing installation to Version 2

Before deployment, back up and verify the live database, application configuration and media. Test migrations against a separate restored database. Never replace live V1 data with a stale development copy. Confirm that the earlier `0059_whonetsynchistory` migration and its table are absent before applying `0065_whonetsynchistory`; reconcile any older history first. Deploy the updated application files, migrations and `Resources/` directory only after approval. From the project directory, using the application's Python environment, inspect the migration plan and reference previews:

```bash
python manage.py check
python manage.py migrate --plan
# Apply only after backup, validation and approval.
python manage.py migrate
python manage.py sync_whonet_resources
python manage.py sync_whonet_resources --review-dir whonet_review
python manage.py seed_arsp_print_panels
```

After reviewing each preview, explicitly run `python manage.py sync_whonet_resources --apply` or `python manage.py seed_arsp_print_panels --apply` only if the corresponding additions are approved. Both commands can be repeated and preserve existing reference rows and configured workbook panels. Restart the application service after deployment so the updated code is loaded.

> Note: This system is still under active development. Review configuration, access controls, migrations, and deployment settings before production use.

## System Description

REFERRED DB supports the day-to-day handling of referred antimicrobial resistance laboratory data. It centralizes raw referral records, patient and isolate details, antimicrobial susceptibility results, generated laboratory reports, final reviewed records, and whole genome sequencing outputs in one web-based workflow.

The system is organized around the laboratory data lifecycle:

- Encode or upload referred isolate records.
- Validate and complete demographic, site, organism, specimen, and antibiotic result information.
- Group records into batches for review and report generation.
- Generate laboratory result PDFs for individual records or batches.
- Move reviewed records into the final database workflow.
- Upload and review WGS result files from tools such as BactScout, GTDB-Tk, GAMBIT, MLST, CheckM2, AssemblyScan, and AMRFinderPlus.
- Review emerging-resistance, classification, concordance, and turnaround time monitoring outputs.
- Maintain reference tables used by forms, dropdowns, reports, and validation logic.

The application is intended for authorized laboratory staff, reviewers, administrators, and data managers who need a controlled system for entering, checking, reviewing, exporting, and reporting referred isolate data.

## New User Instructions

Use these steps when accessing the system for the first time.

1. Ask the system administrator for your account.

   New users must have a valid username and password before using the system. Your role controls which pages and actions are available to you.

2. Open the system in a browser.

   Use the URL provided by your administrator. For local development, the default address is:

   ```text
   http://127.0.0.1:8000/
   ```

3. Log in.

   Go to `/login/`, enter your username and password, then submit the form. If you cannot log in, use the password reset option or contact the administrator.

4. Review the dashboard and menu.

   After login, use the sidebar or navigation menu to open the major work areas:

   - raw referred data
   - batches
   - final data
   - WGS projects
   - settings and reference tables
   - reports, concordance, and TAT pages

5. Enter or upload raw referred data.

   Use the raw data forms for manual entry, or use the upload tools when working from Excel files. Check required fields carefully before saving. When uploading files, use the expected templates and verify the imported records after upload.

6. Review and edit records.

   Open the raw data table to search, review, edit, or delete records as allowed by your role. Confirm site code, organism, specimen type, antibiotic results, referral date, and accession details before generating reports or copying records to final data.

7. Create and review batches.

   Use the batch pages to group records for review and reporting. Check batch contents before generating PDFs or moving records forward.

8. Generate reports.

   Use the laboratory result pages to generate individual or batch PDFs. Review generated reports for completeness before releasing or sharing them.

9. Work with final data.

   After records have been reviewed, use the final data workflow to manage finalized entries, final antibiotic results, downloads, emerging lists, concordance analysis, and WGS classification where applicable.

10. Upload WGS data when needed.

    Use the WGS project pages to upload sample information and tool outputs. Review matched records and exported summaries after upload.

11. Maintain settings only if authorized.

    Administrators and authorized users can update reference data such as site codes, organisms, antibiotics, breakpoints, specimen types, recommendations, contacts, phenotypes, TAT configuration, and non-working days. These settings affect validation, dropdowns, analysis, and reports, so changes should be reviewed carefully.

12. Log out after use.

    Use the logout option when finished, especially on shared workstations.

For help with access, missing pages, upload errors, incorrect dropdown values, or report output issues, contact the system administrator or project maintainer.

## Features

- User authentication with login, registration, logout, and password reset views.
- Raw referred isolate data entry, upload, review, editing, search, batching, and export.
- Final data review and reporting workflows.
- Antimicrobial susceptibility test result entry and export for raw and final records.
- PDF generation for individual and batch laboratory results.
- WGS upload and review workflows for sample information, BactScout, GTDB-Tk, GAMBIT, MLST, CheckM2, AssemblyScan, and AMRFinderPlus outputs.
- Field-mapping tools for uploaded Excel workbooks.
- Configurable reference data for sites, organisms, specimens, antibiotics, breakpoints, phenotypes, recommendations, contacts, and non-working days.
- Local WHONET reference synchronization and editable organism/group antibiotic print panels with an assignment matrix.
- Emerging-resistance and classification review screens.
- Concordance batch and accession analysis with Excel and PDF exports.
- TAT monitoring, review, analysis, owner performance, and IPCR export support.

## Tech Stack

- Python 3.12
- Django 5.2.19 (pinned in requirements.txt)
- PostgreSQL
- Gunicorn
- WhiteNoise
- Nginx and Docker Compose for containerized deployment
- Pandas and OpenPyXL for spreadsheet import/export
- ReportLab, xhtml2pdf, and pypdf for PDF/report generation

## Project Structure

```text
REFERRED_DB/
+-- apps/
|   +-- authentication/   # Login, registration, logout, password reset
|   +-- home/             # Raw referred data, settings, batches, TAT, reports
|   +-- receiving/        # Physical receipt, handoffs and tracking history
|   +-- laboratory/       # Laboratory worklists, referral monitoring and inventory
|   +-- verification/     # Review, sign-off and release
|   +-- home_final/       # Final records, concordance, final reporting
|   +-- wgs_app/          # WGS project uploads, processing views, exports
|   +-- templates/        # Shared Django templates
|   +-- static/           # CSS, JS, images, vendor assets
|   +-- template_docs/    # Excel templates and reference upload files
+-- core/                 # Django settings, URLs, WSGI/ASGI
+-- Resources/            # WHONET reference files and ARSP print panel definitions
+-- media/                # Uploaded/generated files in local development
+-- nginx/                # Nginx config for Docker deployment
+-- manage.py
+-- requirements.txt
+-- Dockerfile
+-- docker-compose.yml
```

## Requirements

- Python 3.12 or compatible Python 3.x runtime
- PostgreSQL database
- `pip`
- Optional: Docker and Docker Compose

## Environment Variables

Create a private `.env` file in the project root for a separate development database. Do not overwrite the configuration of an operational installation. The current settings read `DEBUG` without a Boolean cast; verify and correct this before production use.

```env
SECRET_KEY=replace-with-a-secure-secret-key
DEBUG=True
SERVER=localhost

DB_NAME=referred_db_v2_dev
DB_USER=postgres
DB_PASSWORD=your database password
DB_HOST=localhost
DB_PORT=5432

STATIC_ROOT=D:/REFERRED_DB_052325/REFERRED_DB/staticfiles
STATICFILES_DIRS=D:/REFERRED_DB_052325/REFERRED_DB/apps/static
MEDIA_ROOT=D:/REFERRED_DB_052325/REFERRED_DB/media
```

For Docker Compose, the database service exposes PostgreSQL on host port `5433` and container port `5432`. If Django runs inside Docker, set `DB_HOST=db` and `DB_PORT=5432`.

## Local Setup

From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic
python manage.py runserver
```

Open the app at:

```text
http://127.0.0.1:8000/
```

## Common Commands

```powershell
# Apply database migrations
python manage.py migrate

# Create migrations after model changes
python manage.py makemigrations

# Create an admin user
python manage.py createsuperuser

# Collect static assets
python manage.py collectstatic

# Run the development server
python manage.py runserver
```

## Docker Setup

Create the `.env` file first, then run:

```powershell
docker compose up --build
```

The Compose stack starts:

- `db`: PostgreSQL 13
- `web`: Django served by Gunicorn
- `nginx`: reverse proxy on port `80`

## Main Routes

- `/` - dashboard/home
- `/login/` - login
- `/register/` - registration
- `/admin/` - Django admin
- `/settings/` - reference data and configuration
- `/settings/whonet-resources/` - WHONET reference synchronization
- `/settings/antibiotic-panels/matrix/` - antibiotic assignments by organism or group
- `/settings/antibiotic-panels/` - create and configure individual print panels
- `/batch/` and `/batches/` - batch creation and review
- `/show/` - raw referred data table
- `/final/show_final_table` - final data table
- `/wgs/projects/` - WGS projects
- `/wgs/wgs/data-overview` - WGS data overview
- `/final/concordance_analysis/` - concordance analysis dashboard
- `/tat/running/`, `/tat/review/`, and `/tat/analysis/` - TAT workflows

## Data Files

Reference templates and upload workbooks are stored under:

```text
apps/template_docs/
```

Uploaded and generated files are stored under:

```text
media/
```

Treat files in `media/` as environment-specific runtime data. Avoid committing generated uploads unless they are intentionally used as fixtures or examples.

## Regression checks

Run against a separate Django test database:

```powershell
python manage.py test apps.home.test_whonet_settings apps.home.test_whonet_resources apps.home.test_whonet_identity apps.home.test_whonet_panel_coverage apps.home.test_whonet_panel_integration apps.home.test_clsi_breakpoint_policy apps.home.test_ris_calculation apps.home.test_ris_year_fallback --keepdb --parallel 1 --noinput
```

Targeted tests do not replace full regression testing before merging or deployment. Keep credentials, real patient/isolate records, database dumps and generated reports out of Git.

## Development Notes

- Keep model changes paired with migrations.
- Review role-based access wrappers in `apps/home/permissions.py` before adding or exposing settings-management routes.
- Large spreadsheet uploads may require careful validation because `DATA_UPLOAD_MAX_NUMBER_FIELDS` is configured for antibiotic-heavy forms.
- `TIME_ZONE` is set to `Asia/Manila`.
- Production deployments should use strong secrets, a locked-down `ALLOWED_HOSTS` list, database backups, HTTPS termination, and reviewed static/media storage paths.
