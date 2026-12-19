"""Form 2290, equipment and maintenance, and estimated tax payments. Records and reminders only.

Files (spreadsheet-friendly CSV, lines are never deleted, only marked removed):
  ~/TaxVault/Trucks/form-2290.csv
  ~/TaxVault/Equipment/assets.csv and maintenance.csv
  ~/TaxVault/<YEAR>/08-Workpapers/estimated-payments.csv
"""

import calendar
import csv
import datetime
from pathlib import Path

from . import config, ifta

F2290_FIELDS = ["id", "period", "truck", "vin", "first_used", "weight", "suspended", "schedule1", "note", "removed"]
ASSET_FIELDS = ["id", "name", "kind", "bought", "cost", "sold", "sold_for", "note", "removed"]
SERVICE_FIELDS = ["id", "asset", "date", "meter", "work", "cost", "removed"]
PAYMENT_FIELDS = ["id", "date", "quarter", "who", "amount", "confirmation", "removed"]
ASSET_KINDS = ["Truck", "Trailer", "Tractor", "Farm implement", "Vehicle", "Building", "Other"]
SUSPENDED = {"no": None, "yes": 5000, "agricultural": 7500}  # mileage limits for suspended vehicles


# ---------- small CSV store ----------

def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _save(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def _add(path: Path, fields: list[str], row: dict) -> None:
    rows = _load(path)
    rows.append({"id": datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"), "removed": "", **row})
    _save(path, fields, rows)


def _remove(path: Path, fields: list[str], entry_id: str) -> str:
    rows = _load(path)
    for r in rows:
        if r.get("id") == entry_id and not r.get("removed"):
            r["removed"] = "yes"
            _save(path, fields, rows)
            return "Removed."
    return "Nothing to remove."


def _live(path: Path) -> list[dict]:
    return [r for r in _load(path) if not r.get("removed")]


def _date(text: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(text.strip())
    except (ValueError, AttributeError):
        return None


def _money(text: str) -> float | None:
    try:
        value = float(str(text).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None
    return value if 0 <= value < 10_000_000 else None


# ---------- Form 2290 ----------

def f2290_path() -> Path:
    return config.vault_path() / "Trucks" / "form-2290.csv"


def period_of(day: datetime.date) -> int:
    """The 2290 tax period runs July 1 to June 30; it is named by the year it starts."""
    return day.year if day.month >= 7 else day.year - 1


def f2290_due(first_used: str) -> datetime.date:
    """Due by the last day of the month after the month the truck was first used in the period."""
    year, month = map(int, first_used.split("-")[:2])
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def add_2290(truck: str, vin: str, first_used: str, weight: str, suspended: str,
             schedule1: str = "", note: str = "") -> str:
    try:
        first = datetime.date.fromisoformat(first_used.strip()[:7] + "-01")
    except ValueError:
        return "Enter the month first used like 2025-07."
    if suspended not in SUSPENDED:
        return "Pick whether the truck is suspended."
    if schedule1.strip() and _date(schedule1) is None:
        return "Enter the Schedule 1 date like 2025-08-20, or leave it empty."
    _add(f2290_path(), F2290_FIELDS, {
        "period": str(period_of(first)), "truck": truck.strip()[:30] or "Truck 1", "vin": vin.strip().upper()[:17],
        "first_used": first.strftime("%Y-%m"), "weight": weight.strip()[:10], "suspended": suspended,
        "schedule1": schedule1.strip(), "note": note.strip()[:120]})
    return "Saved."


def set_schedule1(entry_id: str, date: str) -> str:
    if _date(date) is None:
        return "Enter the date like 2025-08-20."
    rows = _load(f2290_path())
    for r in rows:
        if r.get("id") == entry_id and not r.get("removed"):
            r["schedule1"] = date.strip()
            _save(f2290_path(), F2290_FIELDS, rows)
            return "Saved the Schedule 1 date."
    return "Not found."


def remove_2290(entry_id: str) -> str:
    return _remove(f2290_path(), F2290_FIELDS, entry_id)


def f2290_status(today: datetime.date | None = None) -> list[dict]:
    today = today or datetime.date.today()
    out = []
    for r in _live(f2290_path()):
        period = int(r["period"])
        start, end = datetime.date(period, 7, 1), datetime.date(period + 1, 6, 30)
        due = f2290_due(r["first_used"])
        limit = SUSPENDED.get(r["suspended"])
        miles = ifta.irp_report(start, end, r["truck"])["total_miles"]
        note = ""
        if not r["schedule1"]:
            note = f"Not filed yet. Due {due}." if today <= due else f"Overdue since {due}."
        if limit:
            share = miles / limit
            if share >= 1:
                note += (f" Went over the {limit:,} mile limit for a suspended truck: the tax is now due by the end "
                         "of the month after the month it went over.")
            elif share >= 0.8:
                note += f" {miles:,.0f} of {limit:,} suspended miles used."
        out.append({**r, "start": start.isoformat(), "end": end.isoformat(), "due": due.isoformat(),
                    "miles": miles, "limit": limit, "note": note.strip()})
    return sorted(out, key=lambda r: (r["period"], r["truck"]), reverse=True)


# ---------- equipment ----------

def assets_path() -> Path:
    return config.vault_path() / "Equipment" / "assets.csv"


def service_path() -> Path:
    return config.vault_path() / "Equipment" / "maintenance.csv"


def add_asset(name: str, kind: str, bought: str, cost: str, note: str = "") -> str:
    if not name.strip():
        return "Give it a name, like Peterbilt 579 or John Deere 5075E."
    if kind not in ASSET_KINDS:
        return "Pick what kind it is."
    if _date(bought) is None:
        return "Enter the purchase date like 2021-05-10."
    price = _money(cost)
    if price is None:
        return "Enter the cost as a number, like 85000."
    _add(assets_path(), ASSET_FIELDS, {"name": name.strip()[:60], "kind": kind, "bought": bought.strip(),
                                       "cost": f"{price:.2f}", "sold": "", "sold_for": "", "note": note.strip()[:120]})
    return "Saved."


def sell_asset(entry_id: str, sold: str, sold_for: str) -> str:
    price = _money(sold_for)
    if _date(sold) is None or price is None:
        return "Enter the sale date like 2025-09-01 and the price as a number."
    rows = _load(assets_path())
    for r in rows:
        if r.get("id") == entry_id and not r.get("removed"):
            r["sold"], r["sold_for"] = sold.strip(), f"{price:.2f}"
            _save(assets_path(), ASSET_FIELDS, rows)
            return "Saved the sale. Keep the bill of sale in TaxVault."
    return "Not found."


def remove_asset(entry_id: str) -> str:
    return _remove(assets_path(), ASSET_FIELDS, entry_id)


def assets() -> list[dict]:
    rows = _live(assets_path())
    totals = {}
    for s in _live(service_path()):
        totals[s["asset"]] = totals.get(s["asset"], 0.0) + float(s["cost"] or 0)
    for r in rows:
        r["service_total"] = round(totals.get(r["id"], 0.0), 2)
    return sorted(rows, key=lambda r: r["bought"], reverse=True)


def add_service(asset_id: str, date: str, meter: str, work: str, cost: str) -> str:
    if asset_id not in {a["id"] for a in _live(assets_path())}:
        return "Pick the truck or machine."
    if _date(date) is None:
        return "Enter the date like 2025-03-14."
    price = _money(cost or "0")
    if price is None:
        return "Enter the cost as a number, or leave it empty."
    _add(service_path(), SERVICE_FIELDS, {"asset": asset_id, "date": date.strip(), "meter": meter.strip()[:20],
                                          "work": work.strip()[:160], "cost": f"{price:.2f}"})
    return "Saved."


def remove_service(entry_id: str) -> str:
    return _remove(service_path(), SERVICE_FIELDS, entry_id)


def services(asset_id: str = "") -> list[dict]:
    rows = [s for s in _live(service_path()) if not asset_id or s["asset"] == asset_id]
    return sorted(rows, key=lambda s: s["date"], reverse=True)


# ---------- estimated tax ----------

def payments_path(year: int) -> Path:
    return config.vault_path() / str(year) / "08-Workpapers" / "estimated-payments.csv"


def _next_business_day(day: datetime.date) -> datetime.date:
    while day.weekday() >= 5:
        day += datetime.timedelta(days=1)
    return day


def estimated_due_dates(year: int) -> list[tuple[int, datetime.date]]:
    """Federal 1040-ES due dates for a tax year, moved off weekends. Holidays can move them one more day."""
    dates = [datetime.date(year, 4, 15), datetime.date(year, 6, 15), datetime.date(year, 9, 15),
             datetime.date(year + 1, 1, 15)]
    return [(i + 1, _next_business_day(d)) for i, d in enumerate(dates)]


def add_payment(year: int, date: str, quarter: str, who: str, amount: str, confirmation: str = "") -> str:
    if _date(date) is None:
        return "Enter the date like 2025-04-15."
    if quarter not in ("1", "2", "3", "4"):
        return "Pick the quarter."
    if who not in ("Federal", "State"):
        return "Pick Federal or State."
    value = _money(amount)
    if value is None or value == 0:
        return "Enter the amount as a number, like 1500."
    _add(payments_path(year), PAYMENT_FIELDS, {"date": date.strip(), "quarter": quarter, "who": who,
                                               "amount": f"{value:.2f}", "confirmation": confirmation.strip()[:60]})
    return "Saved."


def remove_payment(year: int, entry_id: str) -> str:
    return _remove(payments_path(year), PAYMENT_FIELDS, entry_id)


def payments(year: int) -> list[dict]:
    return sorted(_live(payments_path(year)), key=lambda r: r["date"])


def payment_totals(year: int) -> dict:
    out = {"Federal": 0.0, "State": 0.0}
    for p in payments(year):
        out[p["who"]] = round(out.get(p["who"], 0.0) + float(p["amount"]), 2)
    return out


# ---------- reminders for the Home page ----------

def reminders(today: datetime.date | None = None) -> list[str]:
    today = today or datetime.date.today()
    notes = []
    for year in (today.year - 1, today.year):
        paid = {p["quarter"] for p in payments(year) if p["who"] == "Federal"}
        for quarter, due in estimated_due_dates(year):
            if 0 <= (due - today).days <= 21 and str(quarter) not in paid:
                notes.append(f"Estimated tax payment {quarter} for {year} is due {due} (if you make them).")
    for r in f2290_status(today):
        if r["note"] and (not r["schedule1"] or r["limit"]):
            notes.append(f"Form 2290, {r['truck']} ({r['period']}-{int(r['period']) + 1}): {r['note']}")
    return notes
