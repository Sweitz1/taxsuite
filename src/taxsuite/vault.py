"""TaxVault: ~/TaxVault/<YEAR>/<category>/ and the copy from Paperless into it.

Files are only ever copied and checked, never moved or deleted.
"""

import datetime
import hashlib
import json
import shutil
from pathlib import Path

from . import config

INBOX = "00-Inbox"

LAYOUT = {
    "01-Income": ["W-2", "1099-NEC", "1099-MISC", "1099-INT", "1099-DIV", "1099-B", "1099-R", "1099-G",
                  "SSA-1099", "Other"],
    "02-Deductions": ["Mortgage-1098", "Property-Tax", "Charity", "Medical", "Education-1098-T", "Retirement"],
    "03-Receipts": ["Business", "Home-Office", "Vehicle-Mileage", "Medical", "Charity"],
    "04-Bank-Statements": [],
    "05-Ledger": [],
    "06-Filed-Return": [],
    "07-IRS-State-Letters": [],
    "08-Workpapers": [],
    "09-Farm": ["Sales-Livestock-Crops", "Program-Payments", "Coop-1099-PATR", "Crop-Insurance", "Feed",
                "Seed-Fertilizer-Chemicals", "Fuel", "Vet-Breeding", "Repairs-Machinery", "Labor",
                "Equipment-Purchases", "Land-Rent"],
    "10-Trucking": ["Settlements", "Fuel", "Maintenance-Repairs", "Tolls-Scales-Parking", "Per-Diem-Log",
                    "Form-2290-HVUT", "IFTA", "Insurance-Permits", "Truck-Purchase-Lease"],
}

# Paperless document type name -> folder inside the year. Names must be unique
# in Paperless, so receipts carry a "Receipt -" prefix.
DOCUMENT_TYPES = {
    "W-2": "01-Income/W-2",
    "1099-NEC": "01-Income/1099-NEC",
    "1099-INT": "01-Income/1099-INT",
    "1099-DIV": "01-Income/1099-DIV",
    "1099-B": "01-Income/1099-B",
    "1099-R": "01-Income/1099-R",
    "SSA-1099": "01-Income/SSA-1099",
    "1099-MISC": "01-Income/1099-MISC",
    "1099-G": "01-Income/1099-G",
    "Income - Other": "01-Income/Other",
    "1098 Mortgage Interest": "02-Deductions/Mortgage-1098",
    "Property Tax Bill": "02-Deductions/Property-Tax",
    "Charity Letter": "02-Deductions/Charity",
    "Medical Statement": "02-Deductions/Medical",
    "1098-T Tuition": "02-Deductions/Education-1098-T",
    "Retirement Contribution": "02-Deductions/Retirement",
    "Receipt - Business": "03-Receipts/Business",
    "Receipt - Home Office": "03-Receipts/Home-Office",
    "Receipt - Vehicle Mileage": "03-Receipts/Vehicle-Mileage",
    "Receipt - Medical": "03-Receipts/Medical",
    "Receipt - Charity": "03-Receipts/Charity",
    "Bank Statement": "04-Bank-Statements",
    "Ledger Export": "05-Ledger",
    "Filed Return": "06-Filed-Return",
    "IRS or State Letter": "07-IRS-State-Letters",
    "Workpaper": "08-Workpapers",
    "Farm - Sales Record": "09-Farm/Sales-Livestock-Crops",
    "Farm - Program Payment Letter": "09-Farm/Program-Payments",
    "1099-PATR": "09-Farm/Coop-1099-PATR",
    "Farm - Crop Insurance": "09-Farm/Crop-Insurance",
    "Farm - Feed": "09-Farm/Feed",
    "Farm - Seed Fertilizer Chemicals": "09-Farm/Seed-Fertilizer-Chemicals",
    "Farm - Fuel": "09-Farm/Fuel",
    "Farm - Vet Breeding": "09-Farm/Vet-Breeding",
    "Farm - Repairs Machinery": "09-Farm/Repairs-Machinery",
    "Farm - Labor": "09-Farm/Labor",
    "Farm - Equipment Purchase": "09-Farm/Equipment-Purchases",
    "Farm - Land Rent": "09-Farm/Land-Rent",
    "Truck - Settlement Statement": "10-Trucking/Settlements",
    "Truck - Fuel Receipt": "10-Trucking/Fuel",
    "Truck - Maintenance Repair": "10-Trucking/Maintenance-Repairs",
    "Truck - Tolls Scales Parking": "10-Trucking/Tolls-Scales-Parking",
    "Form 2290 HVUT": "10-Trucking/Form-2290-HVUT",
    "IFTA Report": "10-Trucking/IFTA",
    "Truck - Insurance Permits": "10-Trucking/Insurance-Permits",
    "Truck - Purchase Lease": "10-Trucking/Truck-Purchase-Lease",
}

UNSORTED = "00-Unsorted"
TAX_YEAR_FIELD = "Tax Year"
STATE_FIELD = "State"  # where a fuel or toll receipt was paid (two letters), for IFTA

DEFAULT_CHECKLIST = [
    "W-2 from each employer",
    "1099-INT / 1099-DIV from each bank or broker",
    "1099-B from each brokerage account",
    "1099-NEC or 1099-K for side income",
    "1099-R for retirement withdrawals",
    "SSA-1099 if receiving Social Security",
    "1098 mortgage interest statement",
    "Property tax bill",
    "Charity receipts and letters",
    "1098-T for tuition",
    "Health insurance form (1095-A/B/C)",
    "Last year's filed return",
    "GnuCash export for the year",
]


def paperless_filename_format() -> str:
    """The Jinja template Paperless uses to file documents into the TaxVault layout.

    The year is the "Tax Year" custom field when set, otherwise the document's date.
    """
    branches = []
    for i, (name, folder) in enumerate(DOCUMENT_TYPES.items()):
        keyword = "if" if i == 0 else "elif"
        branches.append(f'{{% {keyword} document_type == "{name}" %}}{folder}')
    chain = "".join(branches) + "{% else %}" + UNSORTED + "{% endif %}"
    return (
        '{% set ty = custom_fields|get_cf_value("' + TAX_YEAR_FIELD + '", created_year) %}'
        "{{ ty }}/" + chain + "/{{ title }}"
    )


def current_tax_year() -> int:
    # Early in the year people work on last year's return.
    today = datetime.date.today()
    return today.year - 1 if today.month <= 10 else today.year


def ensure_inbox(vault: Path) -> Path:
    inbox = vault / INBOX
    inbox.mkdir(parents=True, exist_ok=True)
    # No README here: Paperless would take it in as a document.
    return inbox


def init_year(year: int, vault: Path | None = None) -> Path:
    vault = vault or config.vault_path()
    ensure_inbox(vault)
    root = vault / str(year)
    for category, subs in LAYOUT.items():
        (root / category).mkdir(parents=True, exist_ok=True)
        for sub in subs:
            (root / category / sub).mkdir(exist_ok=True)
    (root / UNSORTED).mkdir(exist_ok=True)
    checklist = root / "08-Workpapers" / "checklist.json"
    if not checklist.exists():
        checklist.write_text(json.dumps(
            [{"item": text, "done": False, "note": ""} for text in DEFAULT_CHECKLIST], indent=2
        ) + "\n")
    return root


YEARS_BACK = 7  # the year picker and receipt dates go back 7 years (how long records are usually kept)


def recent_years() -> list[int]:
    """This tax year and the 7 before it, newest first."""
    now = current_tax_year()
    return [now - i for i in range(YEARS_BACK + 1)]


def years(vault: Path | None = None) -> list[int]:
    vault = vault or config.vault_path()
    if not vault.exists():
        return []
    return sorted((int(p.name) for p in vault.iterdir() if p.is_dir() and p.name.isdigit()), reverse=True)


def summary(year: int, vault: Path | None = None) -> list[dict]:
    """Count files per category folder for one year."""
    root = (vault or config.vault_path()) / str(year)
    rows = []
    for category in [*LAYOUT, UNSORTED]:
        folder = root / category
        files = [p for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
        files = [p for p in files if p.name != "checklist.json"]
        rows.append({"category": category, "count": len(files),
                     "files": sorted(str(p.relative_to(root)) for p in files)[:200]})
    return rows


def load_checklist(year: int) -> list[dict]:
    path = config.vault_path() / str(year) / "08-Workpapers" / "checklist.json"
    if not path.exists():
        init_year(year)
    return json.loads(path.read_text())


def save_checklist(year: int, items: list[dict]) -> None:
    path = config.vault_path() / str(year) / "08-Workpapers" / "checklist.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2) + "\n")
    tmp.replace(path)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sync_from_paperless(vault: Path | None = None, originals: Path | None = None) -> dict:
    """Copy Paperless's filed originals into TaxVault and check each copy.

    Paperless stores files as <year>/<category>/<title>.<ext> (see
    paperless_filename_format). A file already in the vault with the same
    content is skipped. A different file with the same name is never
    overwritten: the new copy gets a numbered name.
    """
    vault = vault or config.vault_path()
    originals = originals or config.DATA_DIR / "paperless" / "media" / "documents" / "originals"
    result = {"copied": [], "skipped": 0, "failed": [], "not_filed": 0}
    if not originals.exists():
        return result
    for src in sorted(originals.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(originals)
        if len(rel.parts) < 3 or not rel.parts[0].isdigit():
            result["not_filed"] += 1  # stored before the TaxVault layout was set
            continue
        dest = vault / rel
        src_hash = _sha256(src)
        candidate, n = dest, 1
        while candidate.exists():
            if _sha256(candidate) == src_hash:
                break
            candidate = dest.with_name(f"{dest.stem} ({n}){dest.suffix}")
            n += 1
        if candidate.exists():
            result["skipped"] += 1
            continue
        candidate.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, candidate)
        if _sha256(candidate) == src_hash:
            result["copied"].append(str(candidate.relative_to(vault)))
        else:
            result["failed"].append(str(rel))
    return result
