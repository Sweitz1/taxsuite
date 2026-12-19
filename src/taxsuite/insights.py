"""Missing-document alerts, year-over-year comparison and the mileage log."""

import csv
import datetime
import re
from pathlib import Path

from . import config, extract, vault

MILEAGE_PURPOSES = ["Business", "Medical", "Charity", "Moving (military)"]
MILEAGE_FIELDS = ["id", "date", "purpose", "trip", "miles", "removed"]


def _base_name(title: str) -> str:
    """'Acme Corp W-2 2025' and 'Acme Corp W-2 (2024)' compare as the same document."""
    return re.sub(r"[\s()_.-]+", " ", re.sub(r"\b(19|20)\d{2}\b", "", title.lower())).strip()


def _forms_by_document(year: int) -> dict[tuple, str]:
    found = {}
    for it in extract.load_queue(year):
        if it.get("source") != "rules" or it.get("status") == "removed" or not it.get("form"):
            continue
        found[(it["form"], _base_name(it.get("document", "")))] = it.get("document", "")
    return found


def missing_documents(year: int) -> list[str]:
    """What arrived last year but has not shown up for this year yet."""
    notes = []
    last, this = _forms_by_document(year - 1), _forms_by_document(year)
    this_forms = {form for form, _ in this}
    for (form, base), title in sorted(last.items()):
        if (form, base) not in this:
            hint = " (you have another one, check it is the same payer)" if form in this_forms else ""
            notes.append(f"{form} from last year's \u201c{title}\u201d has not arrived for {year} yet{hint}.")
    last_counts = {r["category"]: r["count"] for r in vault.summary(year - 1)}
    for r in vault.summary(year):
        if last_counts.get(r["category"]) and not r["count"] and r["category"] not in (
                vault.UNSORTED, "06-Filed-Return", "08-Workpapers"):
            notes.append(f"{r['category']} had {last_counts[r['category']]} files last year and none for {year}.")
    return notes


def season_reminder(today: datetime.date | None = None) -> str:
    today = today or datetime.date.today()
    if today.month == 1 or (today.month == 2 and today.day < 20):
        return ("W-2s and most 1099s must be sent by January 31. Brokerage 1099-Bs often come in mid-February "
                "and can be corrected later, so wait for them before filing.")
    if today.month in (2, 3) or (today.month == 4 and today.day <= 15):
        return "The federal filing deadline is usually April 15."
    if today.month == 12:
        return ("Year-end: charity gifts and retirement contributions made by December 31 count for this year. "
                "Export your GnuCash ledger after the year closes.")
    return ""


def compare(year: int, kind: str) -> list[dict]:
    """This year's approved totals next to last year's, per form and box."""
    now = {(g["form"], g["box"]): g for g in extract.income_summary(year, kind)}
    before = {(g["form"], g["box"]): g for g in extract.income_summary(year - 1, kind)}
    rows = []
    for key in list(now) + [k for k in before if k not in now]:
        g = now.get(key) or before[key]
        a = now[key]["total"] if key in now else None
        b = before[key]["total"] if key in before else None
        change = None
        if a is not None and b:
            change = round((a - b) / abs(b) * 100)
        rows.append({"form": g["form"], "field": g["field"], "this": a, "last": b, "change": change})
    return rows


# ---------- mileage ----------

def mileage_path(year: int) -> Path:
    return config.vault_path() / str(year) / "03-Receipts" / "Vehicle-Mileage" / "mileage-log.csv"


def load_mileage(year: int) -> list[dict]:
    path = mileage_path(year)
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _save_mileage(year: int, rows: list[dict]) -> None:
    path = mileage_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MILEAGE_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def add_trip(year: int, date: str, purpose: str, trip: str, miles: str) -> str:
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return "Enter the date like 2025-03-14."
    if day.year != year:
        return f"That date is not in {year}."
    if purpose not in MILEAGE_PURPOSES:
        return "Pick a purpose."
    try:
        value = round(float(miles), 1)
    except ValueError:
        return "Enter the miles as a number, like 12.5."
    if not 0 < value < 5000:
        return "Enter the miles as a number, like 12.5."
    rows = load_mileage(year)
    rows.append({"id": datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"), "date": day.isoformat(),
                 "purpose": purpose, "trip": trip.strip()[:120], "miles": f"{value:.1f}", "removed": ""})
    rows.sort(key=lambda r: r["date"])
    _save_mileage(year, rows)
    return "Trip added."


def remove_trip(year: int, trip_id: str) -> str:
    """Marks a trip removed; the line stays in the file."""
    rows = load_mileage(year)
    for r in rows:
        if r.get("id") == trip_id and not r.get("removed"):
            r["removed"] = "yes"
            _save_mileage(year, rows)
            return "Trip removed."
    return "Nothing to remove."


def mileage_totals(year: int) -> dict[str, float]:
    totals = {p: 0.0 for p in MILEAGE_PURPOSES}
    for r in load_mileage(year):
        if not r.get("removed") and r.get("purpose") in totals:
            totals[r["purpose"]] = round(totals[r["purpose"]] + float(r["miles"]), 1)
    return totals
