---
command: ingest
version: 4
description: "Loads raw bank transaction data, categorizes transactions via LLM judgment (informed by remembered merchant judgments), and outputs data conforming to the target schema."
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(uv:*)
---

# run

## background
- Your task is to prepare raw bank transaction data into a consumable schema.
- This is a mixed task: deterministic data shaping is handled by scripts; categorization is a reasoning task that YOU perform directly.

## resources
- schema:     `@./context/schema.md`
- categories: `@./context/categories.md`
- memory:     `@./context/memory.md`

## detailed workflow

<open>
    List the files matching `@./inbound/*transaction*.csv`.
    Ask the user: "Which file(s) would you like to ingest?"
    Present the matches as a numbered list and let the user select one or more by number.
</open>

<forEachSelectedFile>

    <extract>
        Confirm the selected file contains these source columns:
            "Transaction Date", "Description", "Debit".
        If any are missing, stop and report the file name and the missing column(s).
    </extract>

    <map>
        Run the mapping script against the selected file to produce the clean file:
            `uv run scripts/map-transactions.py <SELECTED_FILE>`
        (Invoking with `uv run` lets uv provision the script's dependencies automatically.)
        Save the clean file to `@./working/<SOURCE_BASENAME>-clean.csv`.

        The script maps source columns to schema columns:
            "Transaction Date" -> date
            "Description"       -> description
            "Debit"             -> amount

        All values must conform to `@./context/schema.md`.
        The clean file does NOT yet contain a `category` column; that is added in <categorize>.
    </map>

    <categorize>
        Categorization is a REASONING task. You perform it yourself, row by row,
        using your own judgment and the rules in `@./context/categories.md`.

        DO NOT write, generate, or run a script to categorize.
        DO NOT build lookup tables, dictionaries, if/elif chains, switch statements,
        regex matchers, or any other rule-based code to assign categories.
        If you find yourself writing code for this step, STOP — you are doing it wrong.

        Why: merchant descriptions are fuzzy, abbreviated, and inconsistent. Matching
        them to categories requires semantic judgment that only you can apply. Hard-coded
        rules will silently misclassify anything they didn't anticipate.

        `@./context/memory.md` holds merchant judgments you and the user have previously
        settled together. It is remembered judgment, NOT a rule engine — read it the way
        you'd recall "we already worked out what this merchant is," then apply that
        recollection through the same semantic judgment you use for everything else.
        Deciding whether a given description refers to a remembered merchant is itself a
        judgment call (descriptions carry varying store numbers, dates, and transaction
        IDs); do NOT reduce it to mechanical string matching or write code to match it.

        For each row in the clean file:
            1. Read the `description` value.
            2. Consult `@./context/memory.md`. If the description clearly refers to a
               merchant recorded there, treat that as a settled, high-confidence judgment:
               assign the remembered category. (A remembered match clears the confidence
               gate below — these were approved by the user.)
            3. Otherwise, choose the single best-fitting category from
               `@./context/categories.md`, applying that file's categorization philosophy.
            4. Rate your confidence on a scale of 1 to 10.
            5. If your confidence is below 9, assign UNCATEGORIZED instead.

        Add the chosen category as the `category` column.
    </categorize>

    <resolve>
        After categorizing, count the rows assigned UNCATEGORIZED.

        If there are none, skip this step entirely and proceed to <output>.

        Otherwise, report to the user:
            "I've got N rows as UNCATEGORIZED. Want me to learn where they go? (y/n)"

        If the user declines, proceed to <output> with no changes.

        If the user accepts:
            1. List the DISTINCT merchant descriptions among the UNCATEGORIZED rows,
               as a numbered list. Collapse obvious variants of the same merchant into
               one entry, using your judgment about what counts as the same merchant.
            2. Ask the user to tell you the category for each, in natural language. The
               user may also indicate, per merchant, whether to remember it for future
               runs or treat it as a one-off (e.g. "USPS is work_related always" vs
               "ASDFSD was a store on my last trip, don't bother memorizing it").
               Default when unstated: apply the category but do NOT memorize.
            3. Apply the user's chosen categories to ALL matching rows in the clean file,
               replacing UNCATEGORIZED. Use the same merchant-identity judgment from
               <categorize> to decide which rows a ruling covers.
            4. For each merchant the user asked you to remember, append a line to
               `@./context/memory.md` under the `## Learned merchants` heading, in the
               form:  `- <merchant identity> -> <category>`
               Record the merchant as a readable identity (e.g. "Blue Rooster Coffee"),
               not a raw description string. Do NOT memorize one-off rulings. Do NOT
               write category definitions or philosophy here — that lives in categories.md.

        Then proceed to <output>.
    </resolve>

    <output>
        Write the categorized rows as comma-separated values.
        Columns and formatting are defined by `@./context/schema.md`
        (order: date, description, category, amount).

        Save as `@./outbound/transactions-<SOURCE_BASENAME>-<TIMESTAMP>.csv`,
        where TIMESTAMP is the current datetime formatted yyyy-MM-dd-HH-mm.
            example: transactions-checking-2025-05-01-12-01.csv

        Append this file's saved path to the running <output-files> list.
    </output>

</forEachSelectedFile>

<graph_excel>
    Run authentication once, after all files are processed:
        `uv run scripts/auth.py`
    Then, for each path in <output-files>, push it to the spreadsheet:
        `uv run scripts/graph_excel.py <output-file>`
</graph_excel>
<cleanup>
    ask the user if they want to remove .csv files
    if yes, run `uv run scripts/remove-data-files.py`
</cleanup>