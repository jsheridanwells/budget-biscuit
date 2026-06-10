"""One-shot transaction ingest: clean, categorize via Claude, and upload.

CLI equivalent of the /ingest Claude Code command. Deterministic steps reuse
pipeline.py and graph_excel.py; categorization is a single Claude call over the
distinct-merchant list, informed by context/categories.md and context/memory.md.
Low-confidence judgments become UNCATEGORIZED (resolve those interactively in
Claude Code, which can also update memory.md).
"""

import argparse
import csv
import json
import sys
from pathlib import Path

# Sibling modules use flat imports (from auth import ...), so the script dir
# must be on sys.path whether we run as a file or as the installed entry point.
sys.path.insert(0, str(Path(__file__).parent))

import anthropic
from dotenv import load_dotenv

from pipeline import cmd_prepare, cmd_finalize, load_categories, EXCLUDE
from graph_excel import append_transactions, EXCEL_WORKSHEET

load_dotenv()

MODEL_ALIASES = {
    "haiku": "claude-haiku-4-5",
    "sonnet": "claude-sonnet-4-6",
    "opus": "claude-opus-4-8",
}
CONFIDENCE_GATE = 9
UNCATEGORIZED = "UNCATEGORIZED"

SYSTEM_PROMPT = """\
You categorize bank transaction merchants for a personal budget.

You will receive a CSV of DISTINCT merchant descriptions with occurrence counts
and sample amounts. Judge each distinct description exactly once.

<categories>
{categories}
</categories>

<memory>
{memory}
</memory>

Rules:
- The memory file holds settled, user-approved judgments. Deciding whether a
  description refers to a remembered merchant is itself semantic judgment --
  descriptions carry store numbers, dates, and transaction IDs. A remembered
  match is high confidence (10). If memory excludes a merchant from output,
  assign EXCLUDE.
- Otherwise choose the single best-fitting category, applying the categorization
  philosophy above. Counts and sample amounts may inform your judgment.
- Rate confidence 1-10 honestly; do not inflate. Uncertain judgments are
  handled downstream.
- Copy each description string EXACTLY as given.
"""


def resolve_model(name: str) -> str:
    if name in MODEL_ALIASES:
        return MODEL_ALIASES[name]
    if name.startswith("claude-"):
        return name
    sys.exit(f"Error: unknown model '{name}' (use haiku, sonnet, opus, or a full claude-* id)")


def categorize(merchants_path: Path, model: str) -> dict[str, str]:
    """One Claude call: distinct merchants in, description->category mapping out."""
    legal = sorted(load_categories() or set())
    if not legal:
        sys.exit("Error: no categories found in context/categories.md")

    schema = {
        "type": "object",
        "properties": {
            "mappings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "description": {"type": "string"},
                        "category": {"type": "string", "enum": legal + [EXCLUDE]},
                        "confidence": {"type": "integer", "enum": list(range(1, 11))},
                    },
                    "required": ["description", "category", "confidence"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["mappings"],
        "additionalProperties": False,
    }

    system = SYSTEM_PROMPT.format(
        categories=Path("context/categories.md").read_text(),
        memory=Path("context/memory.md").read_text(),
    )

    client = anthropic.Anthropic()
    response = client.messages.create(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": merchants_path.read_text()}],
        output_config={"format": {"type": "json_schema", "schema": schema}},
    )
    result = json.loads(next(b.text for b in response.content if b.type == "text"))

    mapping: dict[str, str] = {}
    for m in result["mappings"]:
        category = m["category"]
        if m["confidence"] < CONFIDENCE_GATE and category != EXCLUDE:
            category = UNCATEGORIZED
        mapping[m["description"]] = category
    return mapping


def ingest(raw_csv: Path, model: str, worksheet: str, dry_run: bool, create_worksheet: bool) -> None:
    clean_path, merchants_path = cmd_prepare(
        argparse.Namespace(file_path=raw_csv, workdir=Path("working"))
    )

    with open(merchants_path, newline="") as f:
        merchants = [row["description"] for row in csv.DictReader(f)]

    print(f"categorizing {len(merchants)} distinct merchant(s) with {model} ...")
    mapping = categorize(merchants_path, model)

    missing = sorted(set(merchants) - mapping.keys())
    if missing:
        sys.exit(f"Error: model returned no judgment for: {', '.join(missing)}")

    mapping_path = merchants_path.with_name(merchants_path.name.replace("-merchants", "-mapping"))
    with open(mapping_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["description", "category"])
        for desc in merchants:
            writer.writerow([desc, mapping[desc]])

    uncategorized = [d for d in merchants if mapping[d] == UNCATEGORIZED]
    if uncategorized:
        print(f"\n{len(uncategorized)} merchant(s) below the confidence gate -> UNCATEGORIZED:")
        for desc in uncategorized:
            print(f"  {desc}")
        print("(resolve these in Claude Code with /ingest to teach memory.md)\n")

    out_path = cmd_finalize(
        argparse.Namespace(clean_csv=clean_path, mapping_csv=mapping_path, outdir=Path("outbound"))
    )
    append_transactions(str(out_path), worksheet, dry_run, create_worksheet)


def main() -> None:
    parser = argparse.ArgumentParser(prog="ingest-transactions", description=__doc__)
    parser.add_argument("-f", "--file", type=Path, required=True, help="Raw bank export CSV")
    parser.add_argument("-m", "--model", default="haiku",
                        help="haiku (default) | sonnet | opus | full claude-* model id")
    parser.add_argument("--worksheet", default=EXCEL_WORKSHEET,
                        help=f"Target worksheet (default: {EXCEL_WORKSHEET})")
    parser.add_argument("--create-worksheet", action="store_true",
                        help="Create the worksheet if it does not exist")
    parser.add_argument("--dry-run", action="store_true",
                        help="Run the full pipeline but only diff against the worksheet; no write")
    args = parser.parse_args()
    ingest(args.file, resolve_model(args.model), args.worksheet, args.dry_run, args.create_worksheet)


if __name__ == "__main__":
    main()
