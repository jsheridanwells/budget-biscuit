import csv
import os
import sys
import requests
from dotenv import load_dotenv
from auth import get_token

load_dotenv()

EXCEL_FILE_NAME = os.getenv("EXCEL_FILE_NAME")
EXCEL_FILE_PATH = os.getenv("EXCEL_FILE_PATH", "")
EXCEL_WORKSHEET = os.getenv("EXCEL_WORKSHEET", "transactions")
GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def _get_file_id(headers: dict) -> str:
    path = f"{EXCEL_FILE_PATH}/{EXCEL_FILE_NAME}" if EXCEL_FILE_PATH else EXCEL_FILE_NAME
    resp = requests.get(f"{GRAPH_BASE}/me/drive/root:/{path}", headers=headers)
    resp.raise_for_status()
    return resp.json()["id"]


def _open_session(headers: dict, file_id: str) -> str:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/createSession"
    resp = requests.post(url, headers=headers, json={"persistChanges": True})
    resp.raise_for_status()
    return resp.json()["id"]


def _close_session(headers: dict, file_id: str) -> None:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/closeSession"
    resp = requests.post(url, headers=headers)
    resp.raise_for_status()


def _get_worksheet_names(headers: dict, file_id: str) -> list[str]:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets"
    resp = requests.get(url, headers=headers)
    resp.raise_for_status()
    return [ws["name"] for ws in resp.json()["value"]]


def _add_worksheet(headers: dict, file_id: str, name: str) -> None:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/add"
    resp = requests.post(url, headers=headers, json={"name": name})
    resp.raise_for_status()


def _get_next_row(headers: dict, file_id: str) -> tuple[int, bool]:
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/{EXCEL_WORKSHEET}/usedRange(valuesOnly=true)"
    resp = requests.get(url, headers=headers)
    if not resp.ok:
        return 1, True
    return resp.json()["rowCount"] + 1, False


def _write_rows(headers: dict, file_id: str, start_row: int, rows: list[list]) -> None:
    end_row = start_row + len(rows) - 1
    end_col = chr(ord("A") + 3)
    address = f"A{start_row}:{end_col}{end_row}"
    url = f"{GRAPH_BASE}/me/drive/items/{file_id}/workbook/worksheets/{EXCEL_WORKSHEET}/range(address='{address}')"
    resp = requests.patch(url, headers=headers, json={"values": rows})
    resp.raise_for_status()


def append_transactions(csv_path: str) -> None:
    token = get_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    file_id = _get_file_id(headers)

    worksheet_names = _get_worksheet_names(headers, file_id)
    if EXCEL_WORKSHEET not in worksheet_names:
        answer = input(f"Worksheet '{EXCEL_WORKSHEET}' not found. Create it? [y/n]: ").strip().lower()
        if answer != "y":
            print("Exiting.")
            return
        _add_worksheet(headers, file_id, EXCEL_WORKSHEET)

    rows = []
    csv_headers: list[str] = []
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append([row["date"], row["description"], row["amount"], row["category"]])
        csv_headers = list(reader.fieldnames or [])

    if not rows:
        print("No rows to append.")
        return

    print(f"[info] file_id: {file_id}")

    session_id = _open_session(headers, file_id)
    headers["workbook-session-id"] = session_id
    print(f"[info] session_id: {session_id}")

    try:
        next_row, is_empty = _get_next_row(headers, file_id)
        print(f"[info] next_row: {next_row}, is_empty: {is_empty}")

        if is_empty:
            _write_rows(headers, file_id, 1, [csv_headers])
            print("[info] wrote header row")
            next_row = 2

        _write_rows(headers, file_id, next_row, rows)
        print(f"[info] wrote {len(rows)} data rows starting at row {next_row}")

        _close_session(headers, file_id)
        print(f"[info] session closed")
        print(f"Appended {len(rows)} rows to '{EXCEL_WORKSHEET}' in '{EXCEL_FILE_NAME}'.")
    except Exception:
        try:
            _close_session(headers, file_id)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "transactions.csv"
    append_transactions(csv_path)
