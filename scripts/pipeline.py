"""Deterministic transaction pipeline.

Subcommands:
  prepare  <raw_csv>                  clean a raw bank export, emit the distinct-merchant list
  finalize <clean_csv> <mapping_csv>  apply the model's merchant->category mapping, write outbound CSV

Categorization judgment happens between the two steps and is NOT done here:
the model reads working/<stem>-merchants.csv and writes working/<stem>-mapping.csv.
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

REQUIRED_COLUMNS = {"Transaction Date", "Description", "Debit"}
OUTPUT_COLUMNS = ["date", "description", "category", "amount"]
EXCLUDE = "EXCLUDE"
CATEGORIES_FILE = Path("context/categories.md")

DATE_FORMATS = [
    "%m/%d/%Y",
    "%m/%d/%y",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d/%m/%y",
    "%b %d, %Y",
    "%B %d, %Y",
]


def clean_date(date_str: str) -> str:
    """Convert various date formats to yyyy-MM-dd."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(date_str.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Could not parse date: {date_str}")


def clean_description(desc: str) -> str:
    """Replace non-alphanumeric runs with a single space, limit to 50 chars."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", desc).strip()
    return cleaned[:50].strip()


def clean_amount(amount_str: str) -> float:
    """Convert to nonnegative decimal rounded to hundredths."""
    cleaned = re.sub(r"[$,\s]", "", amount_str.strip())
    return abs(round(float(cleaned), 2))


def fail(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def cmd_prepare(args: argparse.Namespace) -> tuple[Path, Path]:
    src: Path = args.file_path
    if not src.exists():
        fail(f"File not found: {src}")

    workdir: Path = args.workdir
    workdir.mkdir(parents=True, exist_ok=True)
    clean_path = workdir / f"{src.stem}-clean.csv"
    merchants_path = workdir / f"{src.stem}-merchants.csv"

    rows: list[dict[str, str]] = []
    skipped = 0
    with open(src, newline="") as infile:
        reader = csv.DictReader(infile)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            fail(f"{src.name} is missing required columns: {', '.join(sorted(missing))}")

        for line_no, row in enumerate(reader, start=2):
            date_raw = (row.get("Transaction Date") or "").strip()
            desc_raw = (row.get("Description") or "").strip()
            debit_raw = (row.get("Debit") or "").strip()
            if not date_raw or not desc_raw or not debit_raw:
                skipped += 1
                continue
            try:
                amount = clean_amount(debit_raw)
                date = clean_date(date_raw)
            except ValueError as exc:
                fail(f"{src.name} line {line_no}: {exc}")
            if amount == 0:
                skipped += 1
                continue
            rows.append(
                {
                    "date": date,
                    "description": clean_description(desc_raw),
                    "amount": f"{amount:.2f}",
                }
            )

    with open(clean_path, "w", newline="") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=["date", "description", "amount"])
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(r["description"] for r in rows)
    amounts: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        if r["amount"] not in amounts[r["description"]]:
            amounts[r["description"]].append(r["amount"])

    with open(merchants_path, "w", newline="") as outfile:
        writer = csv.writer(outfile)
        writer.writerow(["description", "count", "sample_amounts"])
        for desc, count in counts.most_common():
            writer.writerow([desc, count, "; ".join(amounts[desc][:5])])

    print(f"clean file:     {clean_path}")
    print(f"merchants file: {merchants_path}")
    print(f"rows kept: {len(rows)}  rows skipped (empty/zero): {skipped}  distinct merchants: {len(counts)}")
    return clean_path, merchants_path


def load_categories() -> set[str] | None:
    """Read the legal category names from context/categories.md, if available."""
    if not CATEGORIES_FILE.exists():
        return None
    categories: set[str] = set()
    for line in CATEGORIES_FILE.read_text().splitlines():
        match = re.match(r"^\s*-\s+([A-Za-z0-9_]+)\s*$", line)
        if match:
            categories.add(match.group(1))
    return categories or None


def cmd_finalize(args: argparse.Namespace) -> Path:
    clean_path: Path = args.clean_csv
    mapping_path: Path = args.mapping_csv
    for p in (clean_path, mapping_path):
        if not p.exists():
            fail(f"File not found: {p}")

    mapping: dict[str, str] = {}
    with open(mapping_path, newline="") as f:
        reader = csv.DictReader(f)
        if set(reader.fieldnames or []) < {"description", "category"}:
            fail(f"{mapping_path.name} must have columns: description, category")
        for row in reader:
            mapping[row["description"].strip()] = row["category"].strip()

    with open(clean_path, newline="") as f:
        rows = list(csv.DictReader(f))

    unmapped = sorted({r["description"] for r in rows} - mapping.keys())
    if unmapped:
        listing = "\n  ".join(unmapped)
        fail(f"{len(unmapped)} description(s) in {clean_path.name} have no entry in {mapping_path.name}:\n  {listing}")

    legal = load_categories()
    if legal is not None:
        invalid = sorted({c for c in mapping.values() if c != EXCLUDE and c not in legal})
        if invalid:
            fail(f"Categories not present in {CATEGORIES_FILE}: {', '.join(invalid)}")

    excluded = 0
    out_rows = []
    for r in rows:
        category = mapping[r["description"]]
        if category.upper() == EXCLUDE:
            excluded += 1
            continue
        out_rows.append(
            {
                "date": r["date"],
                "description": r["description"],
                "category": category,
                "amount": r["amount"],
            }
        )
    out_rows.sort(key=lambda r: (r["date"], r["description"]))

    stem = clean_path.stem.removesuffix("-clean")
    timestamp = datetime.now().strftime("%Y-%m-%d-%H-%M")
    args.outdir.mkdir(parents=True, exist_ok=True)
    out_path = args.outdir / f"transactions-{stem}-{timestamp}.csv"
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"output file: {out_path}")
    print(f"rows written: {len(out_rows)}  rows excluded: {excluded}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_prepare = sub.add_parser("prepare", help="Clean a raw bank CSV and emit the distinct-merchant list")
    p_prepare.add_argument("file_path", type=Path, help="Path to raw bank CSV")
    p_prepare.add_argument("--workdir", type=Path, default=Path("working"), help="Directory for intermediate files")
    p_prepare.set_defaults(func=cmd_prepare)

    p_finalize = sub.add_parser("finalize", help="Apply a merchant->category mapping and write the outbound CSV")
    p_finalize.add_argument("clean_csv", type=Path, help="Cleaned CSV from prepare")
    p_finalize.add_argument("mapping_csv", type=Path, help="CSV mapping description -> category")
    p_finalize.add_argument("--outdir", type=Path, default=Path("outbound"), help="Directory for the final CSV")
    p_finalize.set_defaults(func=cmd_finalize)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
