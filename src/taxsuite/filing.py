"""Getting ready to file: deadline reminders, the Ready-to-file folder, official links,
the family upload link and the To-sign folder for DocuSeal.

The suite never files anything itself. Only IRS-approved software can e-file a return.
"""

from __future__ import annotations

import datetime
import hashlib
import re
import secrets
import shutil
from pathlib import Path

from . import config, summary

# Dates repeat every year but can move for weekends and holidays.
# Dates and links last checked 2026-12-19. Check them again every year.
DEADLINES_CHECKED = "2026-12-19"
DEADLINES = [
    (1, 31, "Employers and payers must send W-2s and 1099-NEC/MISC", "everyone"),
    (1, 31, "IFTA return for October to December", "trucking"),
    (3, 1, "Farm return and tax, only if farming is two thirds of your income and you skipped estimated payments", "farm"),
    (4, 15, "Federal return, or an extension (Form 4868)", "everyone"),
    (4, 30, "IFTA return for January to March", "trucking"),
    (7, 31, "IFTA return for April to June", "trucking"),
    (8, 31, "Form 2290 for trucks on the road in July", "trucking"),
    (10, 15, "Federal return if you got an extension", "everyone"),
    (10, 31, "IFTA return for July to September", "trucking"),
    (12, 31, "UCR registration for next year (interstate carriers)", "trucking"),
]

LINKS = [
    ("IRS Free File", "https://www.irs.gov/filing/free-file-do-your-federal-taxes-for-free",
     "Free brand-name filing software if your income is under the limit for the year."),
    ("Your IRS Online Account", "https://www.irs.gov/payments/your-online-account",
     "See what you owe, past payments, and copies of forms the IRS has on file."),
    ("IRS Direct Pay", "https://www.irs.gov/payments/direct-pay",
     "Pay tax or estimated tax from a bank account, free."),
    ("EFTPS", "https://www.eftps.gov/",
     "The Treasury's payment system, often used for business and 2290 payments."),
    ("Form 2290 e-file providers", "https://www.irs.gov/e-file-providers/tax-year-2026-form-2290-modernized-e-file-mef-providers",
     "IRS list of approved companies for July 2026 to June 2027. E-filing is required for 25 or more trucks."),
    ("Find your state's tax site", "https://www.usa.gov/state-taxes",
     "State returns, and most states' IFTA and IRP portals."),
    ("Unified Carrier Registration", "https://www.ucr.gov/",
     "Yearly registration for trucks that cross state lines."),
]

ALLOWED = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
MAGIC = (b"%PDF", b"\x89PNG", b"\xff\xd8\xff", b"II*\x00", b"MM\x00*")
FAMILY_TOKEN = config.CONFIG_DIR / "family-upload.token"


def next_business_day(day: datetime.date) -> datetime.date:
    while day.weekday() >= 5:
        day += datetime.timedelta(days=1)
    return day


def upcoming(today: datetime.date | None = None, days: int = 30) -> list[dict]:
    today = today or datetime.date.today()
    out = []
    for year in (today.year, today.year + 1):
        for month, day, what, who in DEADLINES:
            due = next_business_day(datetime.date(year, month, day))
            if 0 <= (due - today).days <= days:
                out.append({"due": due, "what": what, "who": who})
    return sorted(out, key=lambda d: d["due"])


def deadline_reminders(today: datetime.date | None = None) -> list[str]:
    notes = []
    for d in upcoming(today, 21):
        who = "" if d["who"] == "everyone" else f" ({d['who']})"
        notes.append(f"Due {d['due']}{who}: {d['what']}.")
    return notes


def _unique(target: Path) -> Path:
    n = 1
    candidate = target
    while candidate.exists():
        candidate = target.with_name(f"{target.stem} ({n}){target.suffix}")
        n += 1
    return candidate


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ready_folder(year: int) -> Path:
    return config.vault_path() / str(year) / "Ready-to-file"


def prepare(year: int) -> dict:
    """Copy the summary packet and the year's forms into one folder. Never overwrites or deletes."""
    year_dir = config.vault_path() / str(year)
    dest = ready_folder(year)
    dest.mkdir(parents=True, exist_ok=True)
    packet = summary.make_packet(year)
    sources = [Path(packet["pdf"] or packet["html"])]
    for category in ("01-Income", "02-Deductions"):
        folder = year_dir / category
        if folder.exists():
            sources += sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in ALLOWED)
    have = {_sha(p) for p in dest.rglob("*") if p.is_file()}
    copied = 0
    for src in sources:
        digest = _sha(src)
        if digest in have:
            continue
        if year_dir in src.parents and src.parent.name != "08-Workpapers":
            target = dest / src.relative_to(year_dir)
        else:
            target = dest / src.name
        target = _unique(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        if _sha(target) != digest:
            raise OSError(f"Copy of {src.name} did not match the original.")
        have.add(digest)
        copied += 1
    (dest / "READ-ME.txt").write_text(
        f"Tax year {year}: the summary packet and copies of your income and deduction forms.\n"
        "Use them to fill in your filing software or to give to your tax preparer.\n"
        "These are copies. The originals stay in their category folders and in Paperless.\n"
        "Every number in the summary was approved by you in the review queue. Check it against the forms.\n")
    return {"folder": str(dest), "copied": copied, "pdf_error": packet["error"]}


# ---------- family upload link ----------

def family_token() -> str | None:
    try:
        text = FAMILY_TOKEN.read_text().strip()
    except OSError:
        return None
    return text or None


def new_family_token() -> str:
    token = secrets.token_urlsafe(18)
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FAMILY_TOKEN.with_suffix(".tmp")
    tmp.write_text(token + "\n")
    tmp.chmod(0o600)
    tmp.replace(FAMILY_TOKEN)
    return token


def family_link_off() -> None:
    if FAMILY_TOKEN.exists():
        FAMILY_TOKEN.unlink()  # only the link's token file, never a document


def token_ok(given: str) -> bool:
    real = family_token()
    return bool(real) and secrets.compare_digest(given.encode(), real.encode())


def save_to_inbox(files: list[tuple[str, bytes]], prefix: str = "", check_content: bool = False) -> int:
    """Save uploads into the Paperless inbox under new names. Returns how many were saved."""
    inbox = config.vault_path() / "00-Inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    saved = 0
    for name, data in files[:30]:
        clean = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name).name).strip() or "upload"
        if not clean.lower().endswith(ALLOWED):
            continue
        if check_content and not (data or b"").startswith(MAGIC):
            continue
        if prefix:
            clean = f"{prefix} - {clean}"
        target = _unique(inbox / clean)
        target.write_bytes(data or b"")
        saved += 1
    return saved


def clean_name(text: str) -> str:
    return re.sub(r"[^A-Za-z .'-]", "", text or "").strip()[:40]


# ---------- signing ----------

def to_sign_folder() -> Path:
    folder = config.vault_path() / "To-sign"
    folder.mkdir(parents=True, exist_ok=True)
    return folder
