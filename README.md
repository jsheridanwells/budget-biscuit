# Budget Biscuit

Budget Biscuit turns raw bank CSV exports into clean, categorized transaction data and pushes it into an Excel workbook on OneDrive — so you can track spending without hand-sorting every line.

The work is split in two:
- **Deterministic shaping** (date/amount/description cleanup, column mapping) is done by small Python scripts.
- **Categorization** is a reasoning task performed by Claude Code via the `/ingest` command, guided by your own category rules and a memory of past merchant decisions.

## How it works

```
inbound/  →  working/  →  outbound/  →  OneDrive Excel
 raw CSV     cleaned      categorized    new rows only
```

1. Drop your bank's CSV export in `inbound/`.
2. Run `/ingest` in Claude Code.
3. A script (`scripts/pipeline.py prepare`) cleans the file into `working/` and extracts the **distinct merchants**.
4. The agent categorizes each distinct merchant (not each row) using `context/categories.md` + `context/memory.md`, and writes a merchant→category mapping file.
5. Anything it isn't confident about is marked `UNCATEGORIZED`; it asks you to resolve those, and can remember your answers.
6. A script (`scripts/pipeline.py finalize`) applies the mapping to every row, drops excluded merchants, sorts by date, and writes the categorized CSV to `outbound/`.
7. Rows are appended to your OneDrive Excel workbook via the Microsoft Graph API — after diffing against the worksheet, so **only transactions not already present are uploaded**. Overlapping bank exports are safe; no need to scope by date.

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

1. **Select files** — if `inbound/` holds exactly one `*transaction*.csv` it's selected automatically; with several, the agent asks which to ingest.
2. **Prepare** — `pipeline.py prepare` cleans each file into `working/` and emits the distinct-merchant list.
3. **Categorize** — the agent assigns one category per distinct merchant using its judgment plus your rules, writing a small mapping file. Low-confidence merchants become `UNCATEGORIZED`.
4. **Resolve** — if any merchants are uncategorized, it lists them and asks what they are. You can tell it to remember a merchant for next time or treat it as a one-off.
5. **Finalize** — `pipeline.py finalize` applies the mapping to all rows and writes `outbound/transactions-<source>-<timestamp>.csv`.
6. **Push to Excel** — it authenticates (first run opens a device-code login), diffs against the worksheet, and appends only the rows not already there.
7. **Cleanup** — it asks whether to delete the CSVs in `inbound/`, `working/`, and `outbound/`.

> **First-run auth:** `scripts/auth.py` prints a code and URL. Open the URL, enter the code, and sign in. The token is cached at `~/.budget-biscuit/token_cache.json` so later runs are silent.

Individual steps can also be run manually:

```bash
uv run scripts/pipeline.py prepare inbound/my-export.csv
uv run scripts/pipeline.py finalize working/my-export-clean.csv working/my-export-mapping.csv
uv run scripts/auth.py
uv run scripts/graph_excel.py outbound/transactions-....csv            # diffs, then appends
uv run scripts/graph_excel.py outbound/... --dry-run                   # show the diff, write nothing
uv run scripts/graph_excel.py outbound/... --worksheet TEST --create-worksheet
```

## CLI: `ingest-transactions`

The full ingest can also run as a one-shot CLI command — no Claude Code session needed. Deterministic steps are the same scripts; the categorization step becomes a single Claude API call over the distinct-merchant list (guided by the same `context/categories.md` + `context/memory.md`), with structured output so the model can only return categories from your list.

### Installation

The command is installed as a project entry point by `uv sync` (already run if you did Setup). To call it from anywhere without `uv run`, install it as a tool:

```bash
uv tool install --editable .       # puts `ingest-transactions` on your PATH
```

It needs one extra credential in `.env` (or exported in your shell):

```
ANTHROPIC_API_KEY=<your key from https://platform.claude.com>
```

### Usage

Run from the project root (the scripts resolve `context/`, `working/`, and `outbound/` relative to the working directory):

```bash
uv run ingest-transactions -f inbound/my-export.csv               # full run on the default worksheet
uv run ingest-transactions -f inbound/my-export.csv --dry-run     # full pipeline, but only diff the worksheet; no write
uv run ingest-transactions -f inbound/my-export.csv -m sonnet     # pick the model
uv run ingest-transactions -h                                     # all options
```

| Option | Meaning |
|---|---|
| `-f`, `--file` | Raw bank export CSV (required) |
| `-m`, `--model` | `haiku` (default — fast/cheap), `sonnet`, `opus`, or any full `claude-*` model id |
| `--worksheet` | Target worksheet (defaults to `EXCEL_WORKSHEET` from `.env`) |
| `--create-worksheet` | Create the worksheet if it doesn't exist |
| `--dry-run` | Run cleaning + categorization + finalize, but only diff against the worksheet — write nothing |

Differences from `/ingest` in Claude Code: the CLI is non-interactive, so merchants below the confidence gate stay `UNCATEGORIZED` (they're listed at the end of the run) and `context/memory.md` is never modified. To resolve uncategorized merchants and teach the memory file, use `/ingest` in Claude Code.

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
| `pipeline.py prepare` | Cleans a raw CSV (dates, amounts, descriptions) and emits the distinct-merchant list |
| `pipeline.py finalize` | Applies the merchant→category mapping, validates categories, drops `EXCLUDE` rows, writes the outbound CSV |
| `auth.py` | Microsoft Graph device-code login; caches the token |
| `graph_excel.py` | Diffs a categorized CSV against your OneDrive Excel worksheet and appends only new rows (`--dry-run`, `--worksheet`, `--create-worksheet`) |
| `ingest_transactions.py` | One-shot CLI ingest (`ingest-transactions`): prepare → categorize via the Claude API → finalize → push |
| `graph_sort.py` | Sorts a worksheet by date (column A) ascending, in place via the Graph API (`--worksheet`, `--dry-run`) |
| `remove-data-files.py` | Deletes CSVs from `inbound/`, `working/`, and `outbound/` |
| `init-context.sh` | One-time project setup |
