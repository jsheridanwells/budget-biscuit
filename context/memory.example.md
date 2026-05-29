# memory

Remembered merchant judgments, settled together with the user and approved for reuse.

This file is **recollection, not a rule engine.** The `ingest` command reads it during
categorization the way you'd recall "we already worked out what this merchant is," then
applies that through the same semantic judgment used for every other row — including
judging whether a given transaction description actually refers to one of these merchants.
It is NOT a lookup table, and nothing here should be matched mechanically or via code.

Category definitions and the categorization philosophy live in `categories.md`, not here.

Entries are appended by the `<resolve>` step of `ingest`, only for merchants the user
explicitly asked to remember. Format: `- <merchant identity> -> <category>`

## Learned merchants

Add entries in the form `- Merchant Name -> Category` to pre-seed known merchants; the agent will append new ones here during the ingest resolve step.
