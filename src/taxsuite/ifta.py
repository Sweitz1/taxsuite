"""IFTA and IRP records: miles and fuel by state or province, per truck.

Records and reports only. The quarterly IFTA report gives miles and gallons per
jurisdiction; multiply the net taxable gallons by that quarter's rates from the
IFTA tax rate matrix (iftach.org) when you file. The IRP report gives miles per
jurisdiction for the registration's reporting period.

Files, in ~/TaxVault/<YEAR>/10-Trucking/IFTA/ (the year of each entry's date):
  miles-by-state.csv   date, truck, jurisdiction, total miles, taxable miles, trip
  fuel-purchases.csv   date, truck, jurisdiction, gallons, cost, vendor
"""

import csv
import datetime
from pathlib import Path

from . import config

US = ["AL", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "ID", "IL", "IN", "IA", "KS", "KY", "LA",
      "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND",
      "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"]
CANADA = ["AB", "BC", "MB", "NB", "NL", "NS", "ON", "PE", "QC", "SK"]
IFTA_MEMBERS = US + CANADA                  # Alaska, Hawaii and DC are not IFTA members
IRP_MEMBERS = sorted(US + ["DC"]) + CANADA  # DC is an IRP member
OTHER = ["AK", "HI", "YT", "NT", "NU", "MX"]  # miles there still count toward total miles
ALL = sorted(set(IRP_MEMBERS + OTHER))

MILES_FIELDS = ["id", "date", "truck", "jurisdiction", "miles", "taxable_miles", "trip", "removed"]
FUEL_FIELDS = ["id", "date", "truck", "jurisdiction", "gallons", "cost", "vendor", "removed"]


def folder(year: int) -> Path:
    return config.vault_path() / str(year) / "10-Trucking" / "IFTA"


def _path(year: int, kind: str) -> Path:
    return folder(year) / ("miles-by-state.csv" if kind == "miles" else "fuel-purchases.csv")


def load(year: int, kind: str) -> list[dict]:
    path = _path(year, kind)
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _save(year: int, kind: str, rows: list[dict]) -> None:
    path = _path(year, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MILES_FIELDS if kind == "miles" else FUEL_FIELDS,
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def _number(text: str, low: float, high: float) -> float | None:
    try:
        value = float(str(text).replace(",", "").strip())
    except ValueError:
        return None
    return value if low <= value <= high else None


def _new_id() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")


def _check_common(date: str, jurisdiction: str):
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return None, None, "Enter the date like 2025-03-14."
    j = jurisdiction.strip().upper()
    if j not in ALL:
        return None, None, "Pick a state or province."
    return day, j, None


def add_miles(date: str, truck: str, jurisdiction: str, miles: str, taxable: str = "", trip: str = "") -> str:
    day, j, error = _check_common(date, jurisdiction)
    if error:
        return error
    total = _number(miles, 0.1, 5000)
    if total is None:
        return "Enter the miles as a number, like 312."
    taxable_miles = total if not str(taxable).strip() else _number(taxable, 0, total)
    if taxable_miles is None:
        return "Taxable miles must be a number no larger than the total miles."
    rows = load(day.year, "miles")
    rows.append({"id": _new_id(), "date": day.isoformat(), "truck": truck.strip()[:30] or "Truck 1",
                 "jurisdiction": j, "miles": f"{total:.1f}", "taxable_miles": f"{taxable_miles:.1f}",
                 "trip": trip.strip()[:120], "removed": ""})
    rows.sort(key=lambda r: r["date"])
    _save(day.year, "miles", rows)
    return f"Added {total:,.1f} miles in {j}."


def add_fuel(date: str, truck: str, jurisdiction: str, gallons: str, cost: str = "", vendor: str = "") -> str:
    day, j, error = _check_common(date, jurisdiction)
    if error:
        return error
    gal = _number(gallons, 0.1, 2000)
    if gal is None:
        return "Enter the gallons as a number, like 120.5."
    price = _number(cost, 0, 100000) if str(cost).strip() else None
    if str(cost).strip() and price is None:
        return "Enter the cost as a number, like 455.10, or leave it empty."
    rows = load(day.year, "fuel")
    rows.append({"id": _new_id(), "date": day.isoformat(), "truck": truck.strip()[:30] or "Truck 1",
                 "jurisdiction": j, "gallons": f"{gal:.3f}", "cost": f"{price:.2f}" if price is not None else "",
                 "vendor": vendor.strip()[:80], "removed": ""})
    rows.sort(key=lambda r: r["date"])
    _save(day.year, "fuel", rows)
    return f"Added {gal:,.3f} gallons bought in {j}."


def remove(year: int, kind: str, entry_id: str) -> str:
    """Marks an entry removed; the line stays in the file."""
    rows = load(year, kind)
    for r in rows:
        if r.get("id") == entry_id and not r.get("removed"):
            r["removed"] = "yes"
            _save(year, kind, rows)
            return "Removed."
    return "Nothing to remove."


def _entries(kind: str, start: datetime.date, end: datetime.date, truck: str = "") -> list[dict]:
    rows = []
    for year in range(start.year, end.year + 1):
        for r in load(year, kind):
            if r.get("removed"):
                continue
            day = datetime.date.fromisoformat(r["date"])
            if start <= day <= end and (not truck or r["truck"] == truck):
                rows.append(r)
    return rows


def trucks(year: int) -> list[str]:
    names = {r["truck"] for kind in ("miles", "fuel") for y in (year - 1, year) for r in load(y, kind)}
    return sorted(names)


def quarter_dates(year: int, quarter: int) -> tuple[datetime.date, datetime.date]:
    start = datetime.date(year, 3 * quarter - 2, 1)
    end = datetime.date(year + 1, 1, 1) if quarter == 4 else datetime.date(year, 3 * quarter + 1, 1)
    return start, end - datetime.timedelta(days=1)


def ifta_report(year: int, quarter: int, truck: str = "") -> dict:
    """Miles and gallons per IFTA jurisdiction for one quarter (no tax dollars)."""
    start, end = quarter_dates(year, quarter)
    miles = _entries("miles", start, end, truck)
    fuel = _entries("fuel", start, end, truck)
    total_miles = sum(float(r["miles"]) for r in miles)
    total_gallons = sum(float(r["gallons"]) for r in fuel)
    mpg = round(total_miles / total_gallons, 2) if total_gallons else None
    by = {}
    for r in miles:
        j = by.setdefault(r["jurisdiction"], {"miles": 0.0, "taxable_miles": 0.0, "paid_gallons": 0.0})
        j["miles"] += float(r["miles"])
        j["taxable_miles"] += float(r["taxable_miles"])
    for r in fuel:
        j = by.setdefault(r["jurisdiction"], {"miles": 0.0, "taxable_miles": 0.0, "paid_gallons": 0.0})
        j["paid_gallons"] += float(r["gallons"])
    rows = []
    for code in sorted(by):
        j = by[code]
        taxable_gallons = round(j["taxable_miles"] / mpg, 3) if mpg else None
        rows.append({
            "jurisdiction": code, "member": code in IFTA_MEMBERS,
            "miles": round(j["miles"], 1), "taxable_miles": round(j["taxable_miles"], 1),
            "taxable_gallons": taxable_gallons, "paid_gallons": round(j["paid_gallons"], 3),
            "net_gallons": round(taxable_gallons - j["paid_gallons"], 3) if taxable_gallons is not None else None,
        })
    return {"year": year, "quarter": quarter, "start": start.isoformat(), "end": end.isoformat(),
            "truck": truck or "All trucks", "total_miles": round(total_miles, 1),
            "total_gallons": round(total_gallons, 3), "mpg": mpg, "rows": rows,
            "due": _ifta_due(year, quarter)}


def _ifta_due(year: int, quarter: int) -> str:
    return {1: f"{year}-04-30", 2: f"{year}-07-31", 3: f"{year}-10-31", 4: f"{year + 1}-01-31"}[quarter]


def irp_report(start: datetime.date, end: datetime.date, truck: str = "") -> dict:
    """Miles per jurisdiction for an IRP reporting period (often July 1 to June 30)."""
    miles = _entries("miles", start, end, truck)
    by = {}
    for r in miles:
        by[r["jurisdiction"]] = by.get(r["jurisdiction"], 0.0) + float(r["miles"])
    total = sum(by.values())
    rows = [{"jurisdiction": code, "member": code in IRP_MEMBERS, "miles": round(m, 1),
             "percent": round(m / total * 100, 2) if total else 0.0} for code, m in sorted(by.items())]
    return {"start": start.isoformat(), "end": end.isoformat(), "truck": truck or "All trucks",
            "total_miles": round(total, 1), "rows": rows}


def default_irp_period(year: int) -> tuple[datetime.date, datetime.date]:
    return datetime.date(year - 1, 7, 1), datetime.date(year, 6, 30)


def save_reports(year: int, truck: str = "") -> list[str]:
    """Write each quarter's IFTA report and the IRP report as CSV files for LibreOffice Calc."""
    out = []
    folder(year).mkdir(parents=True, exist_ok=True)
    suffix = f"-{truck.replace(' ', '_')}" if truck else ""
    for q in (1, 2, 3, 4):
        rep = ifta_report(year, q, truck)
        if not rep["rows"]:
            continue
        path = folder(year) / f"ifta-{year}-Q{q}{suffix}.csv"
        with path.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Jurisdiction", "IFTA member", "Total miles", "Taxable miles", "Taxable gallons",
                        "Tax-paid gallons", "Net taxable gallons"])
            for r in rep["rows"]:
                w.writerow([r["jurisdiction"], "yes" if r["member"] else "no", r["miles"], r["taxable_miles"],
                            r["taxable_gallons"], r["paid_gallons"], r["net_gallons"]])
            w.writerow([])
            w.writerow(["Total miles", rep["total_miles"], "Total gallons", rep["total_gallons"], "MPG", rep["mpg"]])
        out.append(path.name)
    start, end = default_irp_period(year)
    rep = irp_report(start, end, truck)
    if rep["rows"]:
        path = folder(year) / f"irp-miles-{start}_to_{end}{suffix}.csv"
        with path.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Jurisdiction", "IRP member", "Miles", "Percent"])
            for r in rep["rows"]:
                w.writerow([r["jurisdiction"], "yes" if r["member"] else "no", r["miles"], r["percent"]])
            w.writerow(["Total", "", rep["total_miles"], 100])
        out.append(path.name)
    return out


# ---------- fuel read from sorted receipts (waits for the owner) ----------
# Automatic receipt sorting reads the state and gallons from truck fuel receipts.
# They wait here until the owner checks them on the IFTA page and adds them to the fuel log.

SUGGESTIONS = "fuel-from-receipts.json"


def _suggestions_path(year: int) -> Path:
    return folder(year) / SUGGESTIONS


def load_suggestions(year: int) -> list[dict]:
    import json
    try:
        return json.loads(_suggestions_path(year).read_text())
    except (OSError, ValueError):
        return []


def _save_suggestions(year: int, rows: list[dict]) -> None:
    import json
    path = _suggestions_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1) + "\n")
    tmp.replace(path)


def suggest_fuel(year: int, doc_id: int, title: str, date: str, state: str, gallons: str, cost: str) -> None:
    rows = load_suggestions(year)
    if any(r["doc_id"] == doc_id for r in rows):
        return
    rows.append({"id": f"r{doc_id}", "doc_id": doc_id, "title": title[:80], "date": date, "jurisdiction": state,
                 "gallons": gallons, "cost": cost.replace(",", ""), "status": "pending",
                 "added": datetime.datetime.now().isoformat(timespec="seconds")})
    _save_suggestions(year, rows)


def pending_fuel(year: int) -> list[dict]:
    return [r for r in load_suggestions(year) if r.get("status") == "pending"]


def skip_fuel_suggestion(year: int, doc_id: int | None = None, sid: str = "") -> str:
    rows = load_suggestions(year)
    for r in rows:
        if r.get("status") == "pending" and (r["doc_id"] == doc_id or r["id"] == sid):
            r["status"] = "skipped"
            _save_suggestions(year, rows)
            return "Skipped. Nothing was added to the fuel log."
    return "Nothing to skip."


def accept_fuel(year: int, sid: str, date: str, truck: str, jurisdiction: str, gallons: str, cost: str) -> str:
    """The owner checked (and maybe corrected) one receipt's fuel and adds it to the fuel log."""
    rows = load_suggestions(year)
    row = next((r for r in rows if r["id"] == sid and r.get("status") == "pending"), None)
    if row is None:
        return "That receipt was already added or skipped."
    msg = add_fuel(date, truck, jurisdiction, gallons, cost, row["title"])
    if not msg.startswith("Added"):
        return msg
    row.update({"status": "added", "date": date, "jurisdiction": jurisdiction.strip().upper(), "gallons": gallons,
                "truck": truck, "reviewed": datetime.datetime.now().isoformat(timespec="seconds")})
    _save_suggestions(year, rows)
    return msg


def add_imported_miles(rows: list[dict], truck: str, trip: str) -> tuple[int, list[str]]:
    """Add rows of {date, jurisdiction, miles} (from a trip import the owner checked)."""
    added, problems = 0, []
    for r in rows:
        msg = add_miles(r["date"], truck, r["jurisdiction"], str(r["miles"]), "", trip)
        if msg.startswith("Added"):
            added += 1
        else:
            problems.append(f"{r['date']} {r['jurisdiction']}: {msg}")
    return added, problems
