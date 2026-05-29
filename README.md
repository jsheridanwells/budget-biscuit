# Budget Biscuit

Budget Biscuit turns raw bank CSV exports into clean, categorized transaction data and pushes it into an Excel workbook on OneDrive — so you can track spending without hand-sorting every line.

The work is split in two:
- **Deterministic shaping** (date/amount/description cleanup, column mapping) is done by small Python scripts.
- **Categorization** is a reasoning task performed by Claude Code via the `/ingest` command, guided by your own category rules and a memory of past merchant decisions.

## How it works

```
inbound/  →  working/  →  outbound/  →  OneDrive Excel
 raw CSV     cleaned      categorized    appended rows
```

1. Drop your bank's CSV export in `inbound/`.
2. Run `/ingest` in Claude Code.
3. The agent cleans the file (`scripts/map-transactions.py`) into `working/`.
4. The agent categorizes each row using `context/categories.md` + `context/memory.md`.
5. Anything it isn't confident about is marked `UNCATEGORIZED`; it asks you to resolve those, and can remember your answers.
6. The categorized CSV is written to `outbound/`.
7. Rows are appended to your OneDrive Excel workbook via the Microsoft Graph API.

## Prerequisites

- **Python 3.14+**
- **[uv](https://docs.astral.sh/uv/)** — package/dependency manager (scripts run via `uv run`)
- **Claude Code** — the agent that orchestrates the `/ingest` workflow
- **Microsoft 365 subscription** — for the Excel workbook stored on OneDrive
- **Azure / Microsoft Entra account** — to register an app granting Graph API access to your OneDrive

## Setup

### 1. Register an Azure (Entra) app

The scripts authenticate to Microsoft Graph using the OAuth **device code flow**, which needs a public client app registration:

1. Go to the [Entra portal](https://entra.microsoft.com) → **App registrations** → **New registration**.
2. Give it a name; under **Supported account types** choose **Personal Microsoft accounts** (matches `TENANT_ID=consumers`).
3. Copy the **Application (client) ID** — this becomes `CLIENT_ID`.
4. Under **Authentication** → **Advanced settings**, set **Allow public client flows** to **Yes** (required for device code flow).
5. Under **API permissions**, add Microsoft Graph **delegated** permissions: `User.Read` and `Files.ReadWrite`.

### 2. Initialize the project

```bash
./scripts/init-context.sh
```

Copies the `context/*.example.md` templates and `.env.example` into their working versions, then runs `uv sync` to install dependencies.

### 3. Fill in `.env`

```
CLIENT_ID=<your Entra Application (client) ID>
TENANT_ID=consumers
EXCEL_FILE_PATH=<folder path in your OneDrive, e.g. Documents/Budget>
EXCEL_FILE_NAME=<your workbook>.xlsx
EXCEL_WORKSHEET=<worksheet/tab name>
```

- `TENANT_ID=consumers` targets personal Microsoft accounts; leave as-is unless you use a work/school tenant.
- `EXCEL_FILE_PATH` is relative to your OneDrive root. Leave blank if the file sits at the root.
- If the named worksheet doesn't exist, the agent offers to create it.

### 4. Customize your context files

Edit the files in `context/` (copied from the templates) to match your situation — see [Context](#context) below.

## Running the agent

From Claude Code in the project directory:

```
/ingest
```

What to expect:

1. **Select files** — the agent lists CSVs in `inbound/` matching `*transaction*.csv` and asks which to ingest.
2. **Clean** — each file is mapped to the target schema and saved in `working/`.
3. **Categorize** — the agent assigns one category per row using its judgment plus your rules. Low-confidence rows become `UNCATEGORIZED`.
4. **Resolve** — if any rows are uncategorized, it lists the distinct merchants and asks what they are. You can tell it to remember a merchant for next time or treat it as a one-off.
5. **Output** — a categorized CSV is written to `outbound/transactions-<source>-<timestamp>.csv`.
6. **Push to Excel** — it authenticates (first run opens a device-code login) and appends the rows to your OneDrive workbook.
7. **Cleanup** — it asks whether to delete the CSVs in `inbound/` and `outbound/`.

> **First-run auth:** `scripts/auth.py` prints a code and URL. Open the URL, enter the code, and sign in. The token is cached at `~/.budget-biscuit/token_cache.json` so later runs are silent.

Individual steps can also be run manually:

```bash
uv run scripts/map-transactions.py inbound/my-export.csv
uv run scripts/auth.py
uv run scripts/graph_excel.py outbound/transactions-....csv
```

## Context

The `context/` directory holds your personal configuration. These files are **gitignored** (only the `*.example.md` templates are tracked), so your categories and spending history stay private.

### categories.md

The list of budget categories the agent may assign (exactly one per row), plus a **categorization philosophy** section. The philosophy is where you write judgment rules for ambiguous merchants — e.g. "cafés and bakeries → Entertainment_Gifts; pharmacies → Health_Care unless clearly general merchandise." Edit this to reflect your own budget.

### memory.md

A growing record of **specific merchant decisions** you and the agent have settled together (e.g. `AvailCo Services -> Rental_House`). It's recollection, not a lookup table — the agent reads it as "we already worked this out" and still applies judgment about whether a description matches. The `/ingest` resolve step appends new entries here when you ask it to remember a merchant.

> **categories.md vs. memory.md:** categories.md holds general rules and philosophy; memory.md holds settled, per-merchant facts.

### schema.md

Defines the **output CSV format**: columns, their order, types, and formatting (date as `yyyy-MM-dd`, amounts as plain decimals, etc.). The agent maps your bank's source columns onto this schema. If your bank exports different column names, adjust the columns table here.

## Project layout

```
inbound/    raw bank CSV exports (gitignored)
working/    intermediate cleaned files (gitignored)
outbound/   final categorized CSVs (gitignored)
context/    your category rules, schema, merchant memory (gitignored)
scripts/    Python helpers (cleaning, auth, Graph push, cleanup)
.claude/    the /ingest command definition
```

## Scripts

| Script | Purpose |
|---|---|
| `map-transactions.py` | Cleans a raw CSV (dates, amounts, descriptions), maps source → schema columns |
| `auth.py` | Microsoft Graph device-code login; caches the token |
| `graph_excel.py` | Appends a categorized CSV to your OneDrive Excel worksheet |
| `remove-data-files.py` | Deletes CSVs from `inbound/` and `outbound/` |
| `init-context.sh` | One-time project setup |
