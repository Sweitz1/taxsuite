"""GnuCash CSV exports in ~/TaxVault/<YEAR>/05-Ledger/ added up per Income and Expenses account.

In GnuCash: File > Export > Export Transactions to CSV, pick "All accounts" and the
tax year's dates, and save it into that year's 05-Ledger folder.
"""

import csv
import datetime
import io
import re
from pathlib import Path

from . import config

OUTPUT_PREFIX = "category-totals-"
ACCOUNT_COLUMNS = ["Full Account Name", "Account Name", "Account"]
AMOUNT_COLUMNS = ["Amount Num.", "Amount Num", "Value Num.", "Value Num", "Amount"]
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d/%m/%Y", "%d.%m.%Y"]


def ledger_dir(year: int) -> Path:
    return config.vault_path() / str(year) / "05-Ledger"


def _number(text: str) -> float | None:
    text = (text or "").strip().replace(",", "").replace("$", "")
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def _year_of(text: str) -> int | None:
    text = (text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, fmt).year
        except ValueError:
            continue
    m = re.search(r"(19|20)\d{2}", text)
    return int(m.group(0)) if m else None


def _pick(header: list[str], names: list[str]) -> str | None:
    for name in names:
        if name in header:
            return name
    return None


def read_export(text: str, year: int) -> tuple[dict[str, float], int]:
    """Totals per Income:/Expenses: account for one year, and rows skipped."""
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    account_col, amount_col = _pick(header, ACCOUNT_COLUMNS), _pick(header, AMOUNT_COLUMNS)
    if not account_col or not amount_col:
        raise ValueError("This file has no account and amount columns. "
                         "Export it from GnuCash with Export Transactions to CSV.")
    date_col = "Date" if "Date" in header else None
    totals: dict[str, float] = {}
    skipped = 0
    last_date = None
    for row in reader:
        # GnuCash's full export puts the date only on a transaction's first line.
        if date_col and (row.get(date_col) or "").strip():
            last_date = row[date_col]
        account = (row.get(account_col) or "").strip()
        amount = _number(row.get(amount_col, ""))
        if not account.startswith(("Income", "Expenses")):
            continue
        if amount is None or (date_col and _year_of(last_date or "") != year):
            skipped += 1
            continue
        totals[account] = round(totals.get(account, 0.0) + amount, 2)
    return totals, skipped


def summary(year: int) -> dict:
    """Add up every CSV in the year's ledger folder, and write category-totals-<year>.csv."""
    folder = ledger_dir(year)
    result = {"files": [], "income": [], "expenses": [], "problems": [], "skipped": 0}
    if not folder.exists():
        return result
    totals: dict[str, float] = {}
    for path in sorted(folder.glob("*.csv")):
        if path.name.startswith(OUTPUT_PREFIX):
            continue
        try:
            found, skipped = read_export(path.read_text(encoding="utf-8-sig", errors="replace"), year)
        except (ValueError, csv.Error) as exc:
            result["problems"].append(f"{path.name}: {exc}")
            continue
        result["files"].append(path.name)
        result["skipped"] += skipped
        for account, amount in found.items():
            totals[account] = round(totals.get(account, 0.0) + amount, 2)
    for account in sorted(totals):
        # GnuCash stores income as negative amounts; show it as a positive number.
        row = {"account": account, "total": -totals[account] if account.startswith("Income") else totals[account]}
        result["income" if account.startswith("Income") else "expenses"].append(row)
    if totals:
        out = folder / f"{OUTPUT_PREFIX}{year}.csv"
        with out.open("w", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["Account", "Total"])
            for row in result["income"] + result["expenses"]:
                writer.writerow([row["account"], f"{row['total']:.2f}"])
    return result


def save_upload(year: int, filename: str, data: bytes) -> str:
    folder = ledger_dir(year)
    folder.mkdir(parents=True, exist_ok=True)
    clean = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(filename).name).strip() or "gnucash-export.csv"
    if not clean.lower().endswith(".csv") or clean.startswith(OUTPUT_PREFIX):
        return "Only GnuCash .csv exports can be added here."
    target, n = folder / clean, 1
    while target.exists():
        target = folder / f"{Path(clean).stem} ({n}).csv"
        n += 1
    target.write_bytes(data)
    return f"Saved {target.name}."
