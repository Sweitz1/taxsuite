"""Days-away-from-home log for truck drivers' per diem.

Counts full days and partial days (the day you leave and the day you return).
The IRS sets a special daily rate for transportation workers each year; look it
up when you file. This only counts days.
"""

import csv
import datetime
from pathlib import Path

from . import config

FIELDS = ["id", "leave", "back", "trip", "removed"]


def log_path(year: int) -> Path:
    return config.vault_path() / str(year) / "10-Trucking" / "Per-Diem-Log" / "days-away.csv"


def load(year: int) -> list[dict]:
    path = log_path(year)
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _save(year: int, rows: list[dict]) -> None:
    path = log_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def days(leave: datetime.date, back: datetime.date, year: int) -> tuple[int, int]:
    """(full days, partial days) inside the tax year for one trip."""
    full = partial = 0
    day = leave
    while day <= back:
        if day.year == year:
            if leave == back or day in (leave, back):
                partial += 1
            else:
                full += 1
        day += datetime.timedelta(days=1)
    return full, partial


def add_trip(year: int, leave: str, back: str, trip: str) -> str:
    try:
        start, end = datetime.date.fromisoformat(leave), datetime.date.fromisoformat(back)
    except ValueError:
        return "Enter the dates like 2025-03-14."
    if end < start:
        return "The return date is before the leaving date."
    if (end - start).days > 120:
        return "That trip is longer than 120 days. Enter it in parts."
    if start.year != year and end.year != year:
        return f"That trip is not in {year}."
    rows = load(year)
    rows.append({"id": datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"), "leave": start.isoformat(),
                 "back": end.isoformat(), "trip": trip.strip()[:120], "removed": ""})
    rows.sort(key=lambda r: r["leave"])
    _save(year, rows)
    return "Trip added."


def remove_trip(year: int, trip_id: str) -> str:
    """Marks the trip removed; the line stays in the file."""
    rows = load(year)
    for r in rows:
        if r.get("id") == trip_id and not r.get("removed"):
            r["removed"] = "yes"
            _save(year, rows)
            return "Trip removed."
    return "Nothing to remove."


def totals(year: int) -> dict:
    full = partial = 0
    for r in load(year):
        if r.get("removed"):
            continue
        f, p = days(datetime.date.fromisoformat(r["leave"]), datetime.date.fromisoformat(r["back"]), year)
        full, partial = full + f, partial + p
    return {"full": full, "partial": partial, "trips": sum(1 for r in load(year) if not r.get("removed"))}
