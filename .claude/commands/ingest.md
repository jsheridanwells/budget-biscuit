---
command: ingest
version: 5
description: "Loads raw bank transaction data, categorizes transactions via LLM judgment (informed by remembered merchant judgments), and outputs data conforming to the target schema."
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(uv:*)
---

# run

## background
- Your task is to prepare raw bank transaction data into a consumable schema and push it to the user's Excel workbook.
- Division of labor: deterministic work (cleaning, mapping, dedupe against the workbook, upload) is handled by scripts; categorization is a reasoning task that YOU perform — once per DISTINCT merchant, never per row, and never via code.

## resources
- schema:     `@./context/schema.md`
- categories: `@./context/categories.md`
- memory:     `@./context/memory.md`

## detailed workflow

<select>
    Glob `@./inbound/*transaction*.csv`.
    - No matches: report that there is nothing to ingest and stop.
    - Exactly one match: select it automatically and tell the user which file you are using.
    - Multiple matches: present a numbered list and ask the user which to ingest (one or more).
</select>

<forEachSelectedFile>

    <prepare>
        Run: `uv run scripts/pipeline.py prepare <SELECTED_FILE>`

        The script validates the source columns ("Transaction Date", "Description",
        "Debit"), cleans dates/descriptions/amounts per `@./context/schema.md`,
        drops empty and zero-amount rows, and writes:
            `working/<STEM>-clean.csv`      — cleaned rows (no categories yet)
            `working/<STEM>-merchants.csv`  — DISTINCT descriptions with counts and sample amounts

        If the script errors, report its message to the user and stop for this file.
    </prepare>

    <categorize>
        Categorization is a REASONING task. You perform it yourself using your own
        judgment and the rules in `@./context/categories.md` — but you judge each
        DISTINCT merchant exactly once, not each transaction row.

        Read `working/<STEM>-merchants.csv`. For each distinct description:
            1. Consult `@./context/memory.md`. If the description clearly refers to a
               merchant recorded there, treat that as a settled, high-confidence judgment:
               assign the remembered category. (A remembered match clears the confidence
               gate below — these were approved by the user.) If memory says a merchant
               is excluded from output entirely, assign EXCLUDE.
            2. Otherwise, choose the single best-fitting category from
               `@./context/categories.md`, applying that file's categorization philosophy.
               The count and sample amounts can inform your judgment (e.g. pharmacy
               amounts suggesting general merchandise).
            3. Rate your confidence on a scale of 1 to 10.
            4. If your confidence is below 9, assign UNCATEGORIZED instead.

        DO NOT write, generate, or run a script to decide categories. DO NOT build
        lookup tables, if/elif chains, regex matchers, or any rule-based code to
        assign them. Deciding whether a description refers to a remembered merchant
        is itself a judgment call (descriptions carry store numbers, dates, and
        transaction IDs); do NOT reduce it to mechanical string matching.

        Why: merchant descriptions are fuzzy, abbreviated, and inconsistent. Matching
        them to categories requires semantic judgment that only you can apply. Hard-coded
        rules will silently misclassify anything they didn't anticipate.

        Your deliverable is a mapping file you WRITE directly (this is the one
        permitted artifact of this step):
            `working/<STEM>-mapping.csv`
        with header `description,category` and one row per distinct description.
        Copy each description string EXACTLY as it appears in the merchants file —
        the finalize script applies your mapping to the rows verbatim.
    </categorize>

    <resolve>
        Count the mapping entries assigned UNCATEGORIZED.

        If there are none, skip this step entirely and proceed to <finalize>.

        Otherwise, report to the user:
            "I've got N merchants as UNCATEGORIZED. Want me to learn where they go? (y/n)"

        If the user declines, proceed to <finalize> with no changes.

        If the user accepts:
            1. List the UNCATEGORIZED merchant descriptions as a numbered list.
               Collapse obvious variants of the same merchant into one entry, using
               your judgment about what counts as the same merchant.
            2. Ask the user to tell you the category for each, in natural language. The
               user may also indicate, per merchant, whether to remember it for future
               runs or treat it as a one-off (e.g. "USPS is work_related always" vs
               "ASDFSD was a store on my last trip, don't bother memorizing it").
               Default when unstated: apply the category but do NOT memorize.
            3. Apply the user's rulings by editing the affected rows of
               `working/<STEM>-mapping.csv`, replacing UNCATEGORIZED. Use the same
               merchant-identity judgment from <categorize> to decide which mapping
               entries a ruling covers.
            4. For each merchant the user asked you to remember, append a line to
               `@./context/memory.md` under the `## Learned merchants` heading, in the
               form:  `- <merchant identity> -> <category>`
               Record the merchant as a readable identity (e.g. "Blue Rooster Coffee"),
               not a raw description string. Do NOT memorize one-off rulings. Do NOT
               write category definitions or philosophy here — that lives in categories.md.

        Then proceed to <finalize>.
    </resolve>

    <finalize>
        Run: `uv run scripts/pipeline.py finalize working/<STEM>-clean.csv working/<STEM>-mapping.csv`

        The script verifies every description is mapped and every category is legal,
        drops EXCLUDE rows, sorts by date, and writes
            `outbound/transactions-<STEM>-<TIMESTAMP>.csv`
        per `@./context/schema.md` (order: date, description, category, amount).

        If it errors (unmapped descriptions, illegal category), fix the mapping file
        and re-run. Append the printed output path to the running <output-files> list.
    </finalize>

</forEachSelectedFile>

<upload>
    For each path in <output-files>, run:
        `uv run scripts/graph_excel.py <output-file>`

    Authentication is automatic (a device-code prompt appears on first run). The
    script diffs the rows against the worksheet's existing contents and appends
    only transactions not already present, so overlapping bank exports are safe.

    Report to the user: how many rows were appended and how many were skipped
    as duplicates, per file.
</upload>

<cleanup>
    Ask the user if they want to remove the .csv data files.
    If yes, run `uv run scripts/remove-data-files.py`
</cleanup>
