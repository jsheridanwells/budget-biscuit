"""Append a categorized transactions CSV to the OneDrive Excel worksheet.

Before appending, reads the worksheet's existing rows and skips any incoming
transaction whose (date, description, amount) already exists. The diff is a
multiset: if the workbook holds one copy of a transaction and the CSV holds
two, one still uploads.
"""

import argparse
import csv
import os
import re
import sys
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv
from auth import get_token

load_dotenv()

EXCEL_FILE_NAME = os.getenv("EXCEL_FILE_NAME")
EXCEL_FILE_PATH = os.getenv("EXCEL_FILE_PATH", "")
EXCEL_WORKSHEET = os.getenv("EXCEL_WORKSHEET", "transactions")
GRAPH_BASE = "https://graph.microsoft.com/v1.0"

SCHEMA_COLUMNS = ["date", "description", "category", "amount"]
EXCEL_EPOCH = datetime(1899, 12, 30)
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y"]


def _norm_desc(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _parse_date_cell(value) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        # Excel stores dates as day serials; strings written via the API get coerced.
        if float(value).is_integer() and 35000 <= value <= 80000:
            return (EXCEL_EPOCH + timedelta(days=int(value))).strftime("%Y-%m-%d")
        return None
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_amount_cell(value) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return f"{abs(round(float(value), 2)):.2f}"
    text = re.sub(r"[$,\s]", "", str(value).strip())
    try:
        return f"{abs(round(float(text), 2)):.2f}"
    except ValueError:
        return None


def _row_signature(cells: list) -> dict:
    """Interpret every cell each way so matching survives any column order."""
    dates, amounts, texts = set(), set(), set()
    for cell in cells:
        if cell is None or cell == "":
            continue
        if (date := _parse_date_cell(cell)) is not None:
            dates.add(date)
        if (amount := _parse_amount_cell(cell)) is not None:
            amounts.add(amount)
        if isinstance(cell, str) and (text := _norm_desc(cell)):
            texts.add(text)
    return {"dates": dates, "amounts": amounts, "texts": texts, "remaining": 1}


def _get_file_id(headers: dict) -> str:
    path = f"{EXCEL_FILE_PATH}/{EXCEL_FILE_NAME}" if EXCEL_FILE_PATH else EXCEL_FILE_NAME
    resp = requests.get(f"{GRAPH_BASE}/me/drive/root:/{path}", headers=headers)
    resp.raise_for_status()
    return resp.json()["id"]


def _get_worksheet_names(headers: dict, file_id: str) -> list[str]:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets"
    resp = requests.get(url, headers=headers)
    resp.raise_for_status()
    return [ws["name"] for ws in resp.json()["value"]]


def _add_worksheet(headers: dict, file_id: str, name: str) -> None:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/add"
    resp = requests.post(url, headers=headers, json={"name": name})
    resp.raise_for_status()


def _open_session(headers: dict, file_id: str) -> str:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/createSession"
    resp = requests.post(url, headers=headers, json={"persistChanges": True})
    resp.raise_for_status()
    return resp.json()["id"]


def _close_session(headers: dict, file_id: str) -> None:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/closeSession"
    resp = requests.post(url, headers=headers)
    resp.raise_for_status()


def _get_used_range(headers: dict, file_id: str, worksheet: str) -> tuple[list[list], int]:
    """Return (cell values, last used row number). Empty sheet -> ([], 0)."""
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/{worksheet}/usedRange(valuesOnly=true)"
    resp = requests.get(url, headers=headers)
    if not resp.ok:
        return [], 0
    data = resp.json()
    values = data.get("values") or []
    if all(cell in (None, "") for row in values for cell in row):
        return [], 0
    match = re.search(r"(\d+)$", data.get("address", ""))
    last_row = int(match.group(1)) if match else len(values)
    return values, last_row


def _detect_column_order(header_row: list) -> list[str] | None:
    names = [str(c).strip().casefold() for c in header_row]
    if set(SCHEMA_COLUMNS) <= set(names):
        return [n for n in names if n in SCHEMA_COLUMNS]
    return None


def _write_rows(headers: dict, file_id: str, worksheet: str, start_row: int, rows: list[list]) -> None:
    end_row = start_row + len(rows) - 1
    end_col = chr(ord("A") + len(rows[0]) - 1)
    address = f"A{start_row}:{end_col}{end_row}"
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/{worksheet}/range(address='{address}')"
    resp = requests.patch(url, headers=headers, json={"values": rows})
    resp.raise_for_status()


def _diff_rows(csv_rows: list[dict], existing_values: list[list]) -> tuple[list[dict], list[dict]]:
    """Split incoming rows into (new, duplicate) against the worksheet contents."""
    index: dict[tuple[str, str], list[dict]] = {}
    for cells in existing_values:
        sig = _row_signature(cells)
        for date in sig["dates"]:
            for amount in sig["amounts"]:
                index.setdefault((date, amount), []).append(sig)

    new_rows, duplicates = [], []
    for row in csv_rows:
        key = (row["date"], f"{float(row['amount']):.2f}")
        desc = _norm_desc(row["description"])
        match = next(
            (sig for sig in index.get(key, []) if sig["remaining"] > 0 and desc in sig["texts"]),
            None,
        )
        if match:
            match["remaining"] -= 1
            duplicates.append(row)
        else:
            new_rows.append(row)
    return new_rows, duplicates


def append_transactions(csv_path: str, worksheet: str, dry_run: bool, create_worksheet: bool) -> None:
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        missing = set(SCHEMA_COLUMNS) - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"Error: {csv_path} is missing columns: {', '.join(sorted(missing))}")
        csv_rows = list(reader)

    if not csv_rows:
        print("No rows to append.")
        return

    token = get_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    file_id = _get_file_id(headers)

    sheet_exists = worksheet in _get_worksheet_names(headers, file_id)
    if not sheet_exists and not create_worksheet and not dry_run:
        sys.exit(f"Error: worksheet '{worksheet}' not found. Re-run with --create-worksheet to add it.")

    existing_values, last_row = ([], 0) if not sheet_exists else _get_used_range(headers, file_id, worksheet)

    column_order = SCHEMA_COLUMNS
    data_values = existing_values
    if existing_values:
        detected = _detect_column_order(existing_values[0])
        if detected:
            column_order = detected
            data_values = existing_values[1:]

    new_rows, duplicates = _diff_rows(csv_rows, data_values)

    if duplicates:
        print(f"Skipping {len(duplicates)} row(s) already in '{worksheet}':")
        for row in duplicates:
            print(f"  {row['date']}  {row['description']}  {row['amount']}")

    if not new_rows:
        print(f"Nothing to append — all {len(csv_rows)} row(s) already in '{worksheet}'.")
        return

    if dry_run:
        print(f"[dry-run] Would append {len(new_rows)} row(s) to '{worksheet}' in '{EXCEL_FILE_NAME}':")
        for row in new_rows:
            print(f"  {row['date']}  {row['description']}  {row['category']}  {row['amount']}")
        return

    if not sheet_exists:
        _add_worksheet(headers, file_id, worksheet)
        print(f"[info] created worksheet '{worksheet}'")

    payload = [
        [float(row[col]) if col == "amount" else row[col] for col in column_order]
        for row in new_rows
    ]

    session_id = _open_session(headers, file_id)
    headers["workbook-session-id"] = session_id
    try:
        next_row = last_row + 1
        if last_row == 0:
            _write_rows(headers, file_id, worksheet, 1, [column_order])
            next_row = 2
        _write_rows(headers, file_id, worksheet, next_row, payload)
        _close_session(headers, file_id)
    except Exception:
        try:
            _close_session(headers, file_id)
        except Exception:
            pass
        raise

    print(f"Appended {len(new_rows)} row(s) to '{worksheet}' in '{EXCEL_FILE_NAME}' (skipped {len(duplicates)} duplicate(s)).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", help="Categorized CSV to append")
    parser.add_argument("--worksheet", default=EXCEL_WORKSHEET, help=f"Worksheet name (default: {EXCEL_WORKSHEET})")
    parser.add_argument("--dry-run", action="store_true", help="Diff against the worksheet but do not write")
    parser.add_argument("--create-worksheet", action="store_true", help="Create the worksheet if it does not exist")
    args = parser.parse_args()
    append_transactions(args.csv_path, args.worksheet, args.dry_run, args.create_worksheet)


if __name__ == "__main__":
    main()
