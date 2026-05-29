# output schema

**target format** CSV header row

## columns

|column|type|format|
|---|---|---|
|date|date|any date format as yyyy-MM-dd|
|description|string|alphanumeric only, title case, no longer than 50 characters, replace non-alphanumeric characters with space|
|category|string|enum from items in categories.md|
|amount|number|decimal, two decimal places, no currency symbol, round to tenths place, e.g. 1.23, 12.04, 54.01|


## missing values?

leave the cell empty, no N/A, NULL, or 0

## instructions to agent

Update the columns table to match your bank's export format — add, remove, or rename rows as needed; the agent will map your source columns to these target columns during ingest.
