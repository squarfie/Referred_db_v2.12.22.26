# REFERRED DB — Version 2

Referred DB is a Django and PostgreSQL application for tracking referred isolates from receipt through laboratory processing, data review, and report release. It keeps the physical receiving and biobank workflow separate from the raw and final analytical records, while linking those workflows through accessions and batches.

This document describes the workflows in the v2 repository. The repository version does not determine which PostgreSQL database the application uses: it connects to the database configured for that installation. Updating this README does not change the application, its configuration, or the database.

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

## Main workspaces

| Workspace | Route |
| --- | --- |
| Sign-in | `/login/` |
| Secretariat receiving | `/receiving/secretariat/` |
| Receiving workflow and tracking history | `/receiving/workflow/`, `/receiving/history/` |
| Laboratory receiving and monthly register | `/receiving/laboratory-receiving/`, `/receiving/laboratory-register/` |
| Bench A worklist and Main Laboratory | `/receiving/laboratory-worklist/`, `/receiving/main-laboratory/` |
| Referral monitoring and biobank inventory | `/receiving/referral-monitoring/`, `/receiving/biobank-inventory/` |
| Raw records and batches | `/show/`, `/batches/` |
| Verification and final records | `/verification/`, `/final/show_final_table` |
| Concordance and WGS projects | `/final/concordance_analysis/`, `/wgs/projects/` |
| TAT | `/tat/running/`, `/tat/review/`, `/tat/analysis/` |
| Reference settings | `/settings/` |

## Local development

Use Python 3.12 and PostgreSQL. [requirements.txt](requirements.txt) pins Django 5.2.19 and the remaining Python dependencies. The repository also includes a [Dockerfile](Dockerfile) and [Compose definition](docker-compose.yml) for Gunicorn, Nginx, and PostgreSQL. The application time zone is `Asia/Manila`.

For a fresh local setup, create a **separate development database** and a private `.env` in the project root. Do not replace the `.env` used by a running installation just to change the repository name or remote. Example values below are for local development only:

```dotenv
SECRET_KEY=replace-with-a-local-development-secret
DEBUG=True
SERVER=localhost
DB_NAME=referred_db_v2_dev
DB_USER=referred_dev
DB_PASSWORD=replace-with-the-local-database-password
DB_HOST=127.0.0.1
DB_PORT=5432
STATIC_ROOT=staticfiles
MEDIA_ROOT=media
```

The database and its PostgreSQL user must already exist. Use absolute paths for static and media roots if your runtime starts from a different working directory. For the included Compose stack, the application connects to `db:5432` from inside the container network; a host-side client uses the mapped port `5433`. Review [core/settings.py](core/settings.py) before deploying. In particular, the current settings read `DEBUG` without a Boolean cast, so setting the literal text `False` in `.env` is not sufficient by itself to verify that debug mode is off.

From the project root on Windows, after confirming the database settings point to your local development database:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate --plan
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/login/`. For targeted checks on a development system with permission to create a test database, run:

```powershell
python manage.py test apps.home.test_ris_validation apps.laboratory.test_referral_tags
```

## Data handling

Keep credentials, database dumps, patient or isolate records, uploaded workbooks containing real records, and generated reports out of Git. Use synthetic fixtures for development and approved internal storage for operational files and backups. Do not run migrations against an existing operational database as part of this documentation update.
