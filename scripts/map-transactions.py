import sys
import csv
import re
import argparse
from pathlib import Path
from datetime import datetime

def clean_date(date_str):
    """Convert various date formats to yyyy-MM-dd"""
    formats = [
        "%m/%d/%Y",
        "%m/%d/%y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d/%m/%y",
        "%b %d, %Y",
        "%B %d, %Y",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Could not parse date: {date_str}")


def clean_description(desc):
    """Keep alphanumeric and spaces, limit to 50 chars"""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", "", desc)
    return cleaned[:50]


def clean_amount(amount_str):
    """Convert to decimal, round to hundredths place, return nonnegative"""
    cleaned = re.sub(r"[$,\s]", "", amount_str.strip())
    return abs(round(float(cleaned), 2))


def main():
    parser = argparse.ArgumentParser(description="Map transactions from CSV file")
    parser.add_argument("file_path", type=Path, help="Path to CSV file")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("inbound"),
        help="Output directory for clean CSV (default: inbound)",
    )
    args = parser.parse_args()

    if not args.file_path.exists():
        print(f"Error: File not found: {args.file_path}", file=sys.stderr)
        sys.exit(1)

    output_filename = f"{args.file_path.stem}-clean.csv"
    output_path = args.output / output_filename
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(args.file_path) as infile, open(output_path, "w", newline="") as outfile:
        reader = csv.DictReader(infile)
        required_columns = {"Transaction Date", "Description", "Debit"}
        if not required_columns.issubset(reader.fieldnames or []):
            missing = required_columns - set(reader.fieldnames or [])
            print(
                f"Error: Missing required columns: {', '.join(sorted(missing))}",
                file=sys.stderr,
            )
            sys.exit(1)

        writer = csv.DictWriter(outfile, fieldnames=["date", "description", "amount", "category"])
        writer.writeheader()
        for row in reader:
            if (
                not row["Transaction Date"].strip()
                or not row["Description"].strip()
                or not row["Debit"].strip()
            ):
                continue

            debit = row["Debit"].strip()
            if float(debit) == 0:
                continue

            amount = clean_amount(debit)
            writer.writerow(
                {
                    "date": clean_date(row["Transaction Date"]),
                    "description": clean_description(row["Description"]),
                    "amount": f"{amount:.2f}",
                    "category": "",
                }
            )


if __name__ == "__main__":
    main()
