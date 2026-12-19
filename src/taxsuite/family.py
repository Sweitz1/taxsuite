"""Family members, renewals, farm records and how long to keep records."""

import csv
import datetime
import json
import re
from pathlib import Path

from . import config, vault

# ---------- family members ----------

TAG_PREFIX = "Person - "


def people() -> list[str]:
    return [p for p in config.load_settings().get("people", []) if p]


def set_people(text: str) -> list[str]:
    names = []
    for part in re.split(r"[,\n]", text):
        name = re.sub(r"[^\w .'-]", "", part).strip()[:40]
        if name and name not in names:
            names.append(name)
    s = config.load_settings()
    s["people"] = names[:12]
    config.save_settings(s)
    return s["people"]


# ---------- CSV helpers ----------

def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _save(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def _new_id() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")


def _date(text: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(text).strip())
    except ValueError:
        return None


# ---------- renewals ----------

RENEWAL_KINDS = ["CDL", "DOT medical card", "UCR", "IRP cab card", "IFTA license and decals", "Oversize or other permit",
                 "Truck insurance", "Farm insurance", "Vehicle registration", "Trailer registration",
                 "Pesticide applicator license", "Other"]
RENEWAL_FIELDS = ["id", "kind", "name", "person", "expires", "note", "removed"]


def renewals_path() -> Path:
    return config.vault_path() / "Renewals" / "renewals.csv"


def add_renewal(kind: str, name: str, person: str, expires: str, note: str = "") -> str:
    if kind not in RENEWAL_KINDS:
        return "Pick what it is."
    if _date(expires) is None:
        return "Enter the expiration date like 2026-05-31."
    rows = _load(renewals_path())
    rows.append({"id": _new_id(), "kind": kind, "name": name.strip()[:60], "person": person.strip()[:40],
                 "expires": expires.strip(), "note": note.strip()[:120], "removed": ""})
    _save(renewals_path(), RENEWAL_FIELDS, rows)
    return "Saved."


def renew(entry_id: str, new_expires: str) -> str:
    if _date(new_expires) is None:
        return "Enter the new expiration date like 2027-05-31."
    rows = _load(renewals_path())
    for r in rows:
        if r["id"] == entry_id and not r.get("removed"):
            r["note"] = (r.get("note", "") + f" Renewed; was {r['expires']}.").strip()[:200]
            r["expires"] = new_expires.strip()
            _save(renewals_path(), RENEWAL_FIELDS, rows)
            return "Saved the new date."
    return "Not found."


def remove_renewal(entry_id: str) -> str:
    rows = _load(renewals_path())
    for r in rows:
        if r["id"] == entry_id and not r.get("removed"):
            r["removed"] = "yes"
            _save(renewals_path(), RENEWAL_FIELDS, rows)
            return "Removed."
    return "Nothing to remove."


def renewals(today: datetime.date | None = None) -> list[dict]:
    today = today or datetime.date.today()
    out = []
    for r in _load(renewals_path()):
        if r.get("removed"):
            continue
        days = (_date(r["expires"]) - today).days
        state = "expired" if days < 0 else ("soon" if days <= 30 else "ok")
        out.append({**r, "days": days, "state": state})
    return sorted(out, key=lambda r: r["expires"])


def renewal_reminders(today: datetime.date | None = None) -> list[str]:
    notes = []
    for r in renewals(today):
        who = f" ({r['person']})" if r["person"] else ""
        label = f"{r['kind']}{': ' + r['name'] if r['name'] else ''}{who}"
        if r["state"] == "expired":
            notes.append(f"{label} expired on {r['expires']}.")
        elif r["state"] == "soon":
            notes.append(f"{label} expires on {r['expires']}, in {r['days']} days.")
    return notes


# ---------- farm records ----------

FARM_FIELDS = ["id", "date", "kind", "item", "change", "quantity", "unit", "amount", "note", "removed"]
FARM_CHANGES = {"Born": 1, "Bought": 1, "Harvested": 1, "Sold": -1, "Died": -1, "Used or fed": -1,
                "Count correction": 0}
FARM_UNITS = ["head", "bushels", "tons", "bales", "pounds", "dozen", "other"]


def farm_path(year: int) -> Path:
    return config.vault_path() / str(year) / "09-Farm" / "farm-log.csv"


def add_farm(date: str, kind: str, item: str, change: str, quantity: str, unit: str,
             amount: str = "", note: str = "") -> str:
    day = _date(date)
    if day is None:
        return "Enter the date like 2025-05-01."
    if kind not in ("Livestock", "Crop"):
        return "Pick livestock or crop."
    if change not in FARM_CHANGES:
        return "Pick what happened."
    if unit not in FARM_UNITS or not item.strip():
        return "Enter what it is and pick a unit."
    try:
        qty = float(quantity)
    except ValueError:
        return "Enter the quantity as a number."
    if change != "Count correction" and qty <= 0:
        return "Enter the quantity as a number above zero."
    money = ""
    if str(amount).strip():
        try:
            money = f"{float(str(amount).replace(',', '').replace('$', '')):.2f}"
        except ValueError:
            return "Enter the amount as a number, or leave it empty."
    rows = _load(farm_path(day.year))
    rows.append({"id": _new_id(), "date": day.isoformat(), "kind": kind, "item": item.strip()[:40],
                 "change": change, "quantity": f"{qty:g}", "unit": unit, "amount": money,
                 "note": note.strip()[:120], "removed": ""})
    rows.sort(key=lambda r: r["date"])
    _save(farm_path(day.year), FARM_FIELDS, rows)
    return "Saved."


def remove_farm(year: int, entry_id: str) -> str:
    rows = _load(farm_path(year))
    for r in rows:
        if r["id"] == entry_id and not r.get("removed"):
            r["removed"] = "yes"
            _save(farm_path(year), FARM_FIELDS, rows)
            return "Removed."
    return "Nothing to remove."


def farm_entries(year: int) -> list[dict]:
    return [r for r in _load(farm_path(year)) if not r.get("removed")]


def farm_inventory(year: int) -> list[dict]:
    """Counts at the end of the year from this year's log (a count correction sets the number)."""
    stock: dict[tuple, dict] = {}
    for r in farm_entries(year):
        key = (r["kind"], r["item"], r["unit"])
        s = stock.setdefault(key, {"kind": r["kind"], "item": r["item"], "unit": r["unit"], "count": 0.0,
                                   "sold": 0.0, "sales": 0.0, "bought": 0.0})
        qty = float(r["quantity"])
        if r["change"] == "Count correction":
            s["count"] = qty
        else:
            s["count"] += FARM_CHANGES[r["change"]] * qty
        if r["change"] == "Sold":
            s["sold"] += qty
            s["sales"] += float(r["amount"] or 0)
        if r["change"] == "Bought":
            s["bought"] += float(r["amount"] or 0)
    return sorted(stock.values(), key=lambda s: (s["kind"], s["item"]))


HOBBY_FIELDS = ["hours", "income", "expenses", "separate_account", "business_plan", "records_kept",
                "advice_sought", "note"]


def hobby_path() -> Path:
    return config.vault_path() / "Farm-Business-Record.json"


def hobby_record() -> dict:
    try:
        return json.loads(hobby_path().read_text())
    except (OSError, ValueError):
        return {}


def save_hobby_year(year: int, form: dict) -> str:
    data = hobby_record()
    entry = {}
    for key in ("hours", "income", "expenses"):
        text = str(form.get(key, "")).replace(",", "").replace("$", "").strip()
        if text:
            try:
                entry[key] = round(float(text), 2)
            except ValueError:
                return f"Enter {key} as a number."
    for key in ("separate_account", "business_plan", "records_kept", "advice_sought"):
        entry[key] = form.get(key) == "on"
    entry["note"] = str(form.get("note", ""))[:300]
    data[str(year)] = entry
    hobby_path().parent.mkdir(parents=True, exist_ok=True)
    hobby_path().write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return "Saved."


def profit_years(last: int, span: int = 5) -> dict:
    data = hobby_record()
    years = [y for y in range(last - span + 1, last + 1) if str(y) in data
             and "income" in data[str(y)] and "expenses" in data[str(y)]]
    profit = [y for y in years if data[str(y)]["income"] > data[str(y)]["expenses"]]
    return {"years": years, "profit": profit}


# ---------- how long to keep records ----------

def retention(today: datetime.date | None = None) -> list[dict]:
    """For each tax year folder: when its papers may usually be shredded. Nothing is ever deleted here.

    Common IRS guidance: 3 years after filing; 6 years if income was underreported by more
    than 25%; 7 years for a bad debt or worthless securities. Filed returns, and records for
    property and equipment you still own (until 3 years after selling it), are kept longer.
    """
    today = today or datetime.date.today()
    rows = []
    for year in sorted(vault.years()):
        filed_dir = config.vault_path() / str(year) / "06-Filed-Return"
        files = [p for p in filed_dir.glob("*") if p.is_file()] if filed_dir.exists() else []
        filed = min((datetime.date.fromtimestamp(p.stat().st_mtime) for p in files), default=None)
        due = datetime.date(year + 1, 4, 15)
        start = max(filed, due) if filed else due  # a return filed early counts as filed on the due date
        day = min(start.day, 28) if start.month == 2 else start.day
        three, seven = datetime.date(start.year + 3, start.month, day), datetime.date(start.year + 7, start.month, day)
        rows.append({"year": year, "filed": filed.isoformat() if filed else "", "three": three.isoformat(),
                     "seven": seven.isoformat(), "past_three": today >= three, "past_seven": today >= seven})
    return rows
