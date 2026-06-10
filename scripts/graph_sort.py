"""Sort a worksheet of the OneDrive Excel workbook by date (column A) ascending.

Finds the used range, excludes the header row if one matches the schema, and
applies an in-place server-side sort via the Graph range sort API.
"""

import argparse
import os
import re

import requests
from dotenv import load_dotenv
from auth import get_token

from graph_excel import (
    GRAPH_BASE,
    EXCEL_FILE_NAME,
    EXCEL_WORKSHEET,
    _detect_column_order,
    _get_file_id,
    _get_used_range,
    _get_worksheet_names,
    _open_session,
    _close_session,
)

load_dotenv()


def _column_letter(n: int) -> str:
    """1-based column number -> Excel letters (supports beyond Z)."""
    letters = ""
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def sort_worksheet(worksheet: str, dry_run: bool) -> None:
    token = get_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    file_id = _get_file_id(headers)

    if worksheet not in _get_worksheet_names(headers, file_id):
        raise SystemExit(f"Error: worksheet '{worksheet}' not found.")

    values, last_row = _get_used_range(headers, file_id, worksheet)
    if not values:
        print(f"Worksheet '{worksheet}' is empty — nothing to sort.")
        return

    has_header = _detect_column_order(values[0]) is not None
    first_row = 2 if has_header else 1
    if last_row < first_row + 1:
        print(f"Worksheet '{worksheet}' has fewer than two data rows — nothing to sort.")
        return

    last_col = _column_letter(max(len(row) for row in values))
    address = f"A{first_row}:{last_col}{last_row}"

    if dry_run:
        print(f"[dry-run] Would sort {address} on '{worksheet}' in '{EXCEL_FILE_NAME}' by column A ascending.")
        return

    session_id = _open_session(headers, file_id)
    headers["workbook-session-id"] = session_id
    try:
        url = (
            f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/{worksheet}"
            f"/range(address='{address}')/sort/apply"
        )
        body = {"fields": [{"key": 0, "ascending": True, "sortOn": "Value"}]}
        resp = requests.post(url, headers=headers, json=body)
        resp.raise_for_status()
        _close_session(headers, file_id)
    except Exception:
        try:
            _close_session(headers, file_id)
        except Exception:
            pass
        raise

    print(f"Sorted {address} on '{worksheet}' in '{EXCEL_FILE_NAME}' by date ascending.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worksheet", default=EXCEL_WORKSHEET, help=f"Worksheet name (default: {EXCEL_WORKSHEET})")
    parser.add_argument("--dry-run", action="store_true", help="Show the range that would be sorted but do not write")
    args = parser.parse_args()
    sort_worksheet(args.worksheet, args.dry_run)


if __name__ == "__main__":
    main()
