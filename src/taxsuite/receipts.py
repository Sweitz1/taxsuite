"""Automatic receipt sorting: date, type and total.

For each new document in Paperless that has no type yet:
  1. Fixed rules read the date, the total and words like "diesel", "feed" or "pharmacy".
  2. If the rules are unsure, the local AI (no tools, fixed answer form) picks the type.
  3. Sorting is done right away: the type, the date and the Tax Year are set in Paperless,
     so the receipt is filed in the right year and folder. Every change can be undone.
  4. The total is NOT counted yet: it waits in the review queue for the owner to approve.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from . import ai, config, extract, ifta, paperless, vault

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_PATTERNS = [
    ("ymd", re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    ("mdy", re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})\b")),
    ("mon_d_y", re.compile(r"\b" + MON + r"\s+(\d{1,2}),?\s+(\d{4})\b", re.I)),
    ("d_mon_y", re.compile(r"\b(\d{1,2})[- ]" + MON + r"[- ,]+(\d{4}|\d{2})\b", re.I)),
]
TOTAL = re.compile(r"(?i)\b(grand\s+total|total\s+due|amount\s+due|balance\s+due|amount\s+paid|total\s+sale|total)\b"
                   r"(?![-\s]*(?:savings|saved|items|qty|quantity|tax\b))[^\n\d$]{0,25}\$?\s?(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})")
SUBTOTAL = re.compile(r"(?i)sub\s*-?\s*total")

# Words that point to one receipt type. Each type must exist in Paperless (see vault.DOCUMENT_TYPES).
RULES = {
    "Truck - Fuel Receipt": ["diesel", "def fluid", "reefer fuel", "pilot", "flying j", "love's", "loves travel",
                             "petro", "travelcenters", "truck stop", "truckstop"],
    "Truck - Maintenance Repair": ["truck repair", "tire", "tires", "alignment", "oil change", "brake", "brakes",
                                   "freightliner", "peterbilt", "kenworth", "mack trucks", "volvo trucks", "truck wash"],
    "Truck - Tolls Scales Parking": ["toll", "tolls", "e-zpass", "ezpass", "cat scale", "scale ticket", "weigh station",
                                     "truck parking", "parking"],
    "Farm - Feed": ["feed", "hay", "mineral", "tractor supply", "rural king", "grain", "bale", "bales", "livestock"],
    "Farm - Seed Fertilizer Chemicals": ["seed", "fertilizer", "herbicide", "pesticide", "lime", "roundup", "nitrogen"],
    "Farm - Vet Breeding": ["veterinary", "veterinarian", "vet clinic", "animal hospital", "vaccine", "breeding", "semen"],
    "Farm - Repairs Machinery": ["john deere", "kubota", "new holland", "case ih", "tractor parts", "baler", "hydraulic"],
    "Farm - Fuel": ["farm diesel", "off-road diesel", "dyed diesel", "propane"],
    "Receipt - Medical": ["pharmacy", "rx", "prescription", "cvs", "walgreens", "rite aid", "clinic", "dental",
                          "dentist", "urgent care", "hospital", "optometrist", "copay"],
    "Receipt - Charity": ["donation", "donated", "thank you for your gift", "tax-deductible", "church", "goodwill",
                          "salvation army", "no goods or services"],
    "Receipt - Home Office": ["office supplies", "staples", "office depot", "printer", "toner", "ink cartridge"],
}
_RULE_RE = {t: [re.compile(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", re.I) for w in words]
            for t, words in RULES.items()}
# A more specific phrase wins over a general one ("dyed diesel" is farm fuel, not truck fuel).
_SPECIFIC = {"Farm - Fuel": 3}

# Receipt types that get the State field (where it was paid) for IFTA.
STATE_TYPES = {"Truck - Fuel Receipt", "Truck - Tolls Scales Parking"}
FUEL_TYPE = "Truck - Fuel Receipt"
STATE_NAMES = {
    "alabama": "AL", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO", "connecticut": "CT",
    "delaware": "DE", "florida": "FL", "georgia": "GA", "idaho": "ID", "illinois": "IL", "indiana": "IN",
    "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO",
    "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH",
    "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "alaska": "AK", "hawaii": "HI",
    "district of columbia": "DC", "alberta": "AB", "british columbia": "BC", "manitoba": "MB",
    "new brunswick": "NB", "newfoundland and labrador": "NL", "nova scotia": "NS", "ontario": "ON",
    "prince edward island": "PE", "quebec": "QC", "saskatchewan": "SK",
}
CANADA_POSTAL = r"[A-Z]\d[A-Z] ?\d[A-Z]\d"
STATE_PATTERNS = [
    # "Amarillo, TX 79101" or "AMARILLO TX 79101-1234": a two-letter code before a ZIP code
    re.compile(r"\b([A-Z]{2})\.?\s+(\d{5})(?:-\d{4})?\b"),
    # "Calgary, AB T2E 7H7": a province before a Canadian postal code
    re.compile(r"\b([A-Z]{2})\.?\s+" + CANADA_POSTAL + r"\b"),
    # "State: TX"
    re.compile(r"(?i)\b(?:state|st|prov(?:ince)?)\s*[:#]\s*([A-Z]{2})\b"),
    # "Columbus OH" or "Columbus, OH" alone on a line (a town, then the state)
    re.compile(r"(?m)^[ \t]*[A-Za-z][A-Za-z .'-]{1,30}?,?[ \t]+([A-Z]{2})[ \t]*$"),
]
NOT_TOWN = re.compile(r"(?i)\b(total|tax|sale|change|cash|approved|thank|due|paid|card|visa|debit|credit|balance)\b")
NOT_ADDRESS = {"store", "pump", "id", "unit", "trans", "transaction", "invoice", "no", "number", "terminal",
               "site", "loc", "location", "auth", "ref", "card", "acct", "account", "truck", "tractor", "trailer"}
GALLONS = [
    re.compile(r"(?i)(\d{1,4}\.\d{1,3})\s*(?:gal(?:lons?)?|gl)\b"),
    re.compile(r"(?i)\b(?:gallons?|gal|volume|qty|quantity)\s*[:#]?\s*(\d{1,4}\.\d{1,3})\b"),
]
LITRES = re.compile(r"(?i)(\d{1,4}\.\d{1,3})\s*(?:l|ltr|litres?|liters?)\b")
LITRES_PER_GALLON = 3.785411784

LOG_NAME = "sorted-receipts.json"
SEEN = config.DATA_DIR / "receipts-seen.json"
MAX_PER_RUN = 15


def _valid(day: datetime.date, today: datetime.date) -> bool:
    return today - datetime.timedelta(days=366 * (vault.YEARS_BACK + 1)) <= day <= today + datetime.timedelta(days=1)


def find_date(text: str, today: datetime.date | None = None) -> tuple[str, tuple[int, int]] | None:
    """The receipt's date as YYYY-MM-DD and where it was found. A date right after "date" is preferred."""
    today = today or datetime.date.today()
    found = []
    for kind, pat in DATE_PATTERNS:
        for m in pat.finditer(text):
            g = m.groups()
            try:
                if kind == "ymd":
                    y, mo, d = int(g[0]), int(g[1]), int(g[2])
                elif kind == "mdy":
                    mo, d, y = int(g[0]), int(g[1]), int(g[2])
                elif kind == "mon_d_y":
                    mo, d, y = MONTHS[g[0][:3].lower()], int(g[1]), int(g[2])
                else:
                    d, mo, y = int(g[0]), MONTHS[g[1][:3].lower()], int(g[2])
                if y < 100:
                    y += 2000
                day = datetime.date(y, mo, d)
            except (ValueError, KeyError):
                continue
            if _valid(day, today):
                near = text[max(0, m.start() - 25):m.start()].lower()
                found.append((0 if "date" in near else 1, m.start(), day.isoformat(), (m.start(), m.end())))
    if not found:
        return None
    best = min(found)
    return best[2], best[3]


def find_total(text: str) -> tuple[str, tuple[int, int]] | None:
    """The amount on the last "total" line that is not a subtotal."""
    best = None
    for m in TOTAL.finditer(text):
        line_start = text.rfind("\n", 0, m.start()) + 1
        if SUBTOTAL.search(text[line_start:m.end()]):
            continue
        amount = extract.parse_amount(f"{m.group(2)}.{m.group(3)}")
        if amount is not None and 0 < amount < 1_000_000:
            best = (f"{amount:,.2f}", (m.start(2), m.end(3)))
    return best


def find_type(text: str) -> tuple[str | None, list[tuple[int, int]]]:
    """The receipt type the words point to, or None when there is no clear winner."""
    scores, spans = {}, {}
    for t, pats in _RULE_RE.items():
        for p in pats:
            for m in p.finditer(text):
                scores[t] = scores.get(t, 0) + _SPECIFIC.get(t, 1)
                spans.setdefault(t, []).append((m.start(), m.end()))
    if not scores:
        return None, []
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None, []
    return ranked[0][0], spans[ranked[0][0]]


def find_state(text: str) -> tuple[str, tuple[int, int]] | None:
    """The state or province the receipt was paid in, from its address (the first one found)."""
    for pat in STATE_PATTERNS:
        for m in pat.finditer(text):
            code = m.group(1).upper()
            before = text[text.rfind("\n", 0, m.start()) + 1:m.start()].rstrip().lower()
            last_word = re.split(r"[^a-z#.]+", before)[-1] if before else ""
            if last_word.rstrip(".") in NOT_ADDRESS or before.endswith("#"):
                continue  # "Store ID 12345", "Pump # OR 4", not an address
            if pat is STATE_PATTERNS[-1] and NOT_TOWN.search(m.group(0)):
                continue  # "TOTAL OK" is not a town
            if code in ifta.ALL:
                return code, (m.start(1), m.end(1))
    low = text.lower()
    best = None
    for name, code in STATE_NAMES.items():
        m = re.search(r"(?<![a-z])" + name + r"(?![a-z])", low)
        if m and (best is None or m.start() < best[1][0]):
            best = (code, (m.start(), m.end()))
    return best


def find_gallons(text: str) -> tuple[str, tuple[int, int]] | None:
    """Gallons bought (litres are turned into gallons)."""
    for pat in GALLONS:
        m = pat.search(text)
        if m:
            value = float(m.group(1))
            if 0.1 <= value <= 2000:
                return f"{value:.3f}", (m.start(1), m.end(1))
    m = LITRES.search(text)
    if m:
        value = float(m.group(1)) / LITRES_PER_GALLON
        if 0.1 <= value <= 2000:
            return f"{value:.3f}", (m.start(1), m.end(1))
    return None


def classify(text: str, today: datetime.date | None = None) -> dict:
    date = find_date(text, today)
    total = find_total(text)
    kind, kind_spans = find_type(text) if total else (None, [])  # no total: probably not a receipt
    marks = ([date[1]] if date else []) + ([total[1]] if total else []) + kind_spans[:3]
    return {"type": kind, "date": date[0] if date else "", "total": total[0] if total else "",
            "how": "rules" if kind else "", "marks": marks}


def snippet(text: str, marks: list[tuple[int, int]], width: int = 400) -> dict:
    """A short piece of the text around what was found, with the found parts' positions in it."""
    if not marks:
        return {"text": text[:width], "marks": []}
    start = max(0, min(a for a, _ in marks) - 60)
    end = min(len(text), max(max(b for _, b in marks) + 60, start + 120))
    end = min(end, start + width * 2)
    rel = sorted((a - start, b - start) for a, b in marks if a >= start and b <= end)
    return {"text": text[start:end], "marks": rel}


# ---------- the log of automatic sorting (for the Receipts page and Undo) ----------

def log_path(year: int) -> Path:
    return config.vault_path() / str(year) / "08-Workpapers" / LOG_NAME


def load_log(year: int) -> list[dict]:
    try:
        return json.loads(log_path(year).read_text())
    except (OSError, ValueError):
        return []


def save_log(year: int, entries: list[dict]) -> None:
    path = log_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=1) + "\n")
    tmp.replace(path)


def receipts(year: int, kind: str = "") -> list[dict]:
    rows = [e for e in load_log(year) if not e.get("undone") and (not kind or e["type"] == kind)]
    return sorted(rows, key=lambda e: (e.get("date") or "0000", e.get("doc_id", 0)), reverse=True)


def _seen() -> set[int]:
    try:
        return set(json.loads(SEEN.read_text()))
    except (OSError, ValueError):
        return set()


def _mark_seen(doc_id: int) -> None:
    ids = _seen() | {doc_id}
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    tmp = SEEN.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(ids)))
    tmp.replace(SEEN)


def auto_sort(asker=None, client=None, today: datetime.date | None = None) -> dict:
    """Sort new untyped documents in Paperless. Returns counts."""
    client = client or paperless
    settings = config.load_settings()
    if asker is None and settings.get("auto_sort_ai", True) and ai_ready(settings):
        asker = ai.ask_full
    result = {"looked_at": 0, "sorted": 0, "not_receipts": 0, "unsure": 0}
    for doc in client.untyped_documents(MAX_PER_RUN * 3):
        item_id = f"ai{doc['id']}"
        if doc["id"] in _seen() or (doc["year"] and any(i.get("id") == item_id for i in extract.load_queue(doc["year"]))):
            continue
        if result["looked_at"] >= MAX_PER_RUN:
            break
        result["looked_at"] += 1
        text = doc["content"] or ""
        found = classify(text, today)
        if not found["type"] and asker is not None:
            try:
                answer = asker(text)
            except OSError:
                answer = None
            if answer and answer.get("category") in ai.RECEIPT_TYPES:
                found["type"], found["how"] = answer["category"], "local AI"
                found["total"] = found["total"] or answer.get("total", "")
                found["date"] = found["date"] or answer.get("date", "")
        year = int(found["date"][:4]) if found["date"] else doc["year"]
        if year is None:
            continue
        _mark_seen(doc["id"])
        items = extract.load_queue(year)
        if not found["type"]:
            # Kept as "skipped" so the document is not looked at again.
            items.append({"id": item_id, "doc_id": doc["id"], "document": doc["title"], "form": ai.FORM,
                          "box": ai.NOT_RECEIPT, "field": "Not sorted: no clear receipt type", "value": "",
                          "amount": None, "note": "", "source": "rules", "status": "skipped",
                          "added": datetime.datetime.now().isoformat(timespec="seconds")})
            extract.save_queue(year, items)
            result["unsure" if found["total"] else "not_receipts"] += 1
            continue
        state = find_state(text) if found["type"] in STATE_TYPES else None
        if state:
            found["marks"].append(state[1])
        gallons = find_gallons(text) if found["type"] == FUEL_TYPE else None
        if gallons:
            found["marks"].append(gallons[1])
        before = client.get_document(doc["id"])
        client.sort_document(doc["id"], found["type"], found["date"] or None, year,
                             **({"state": state[0]} if state else {}))
        if found["type"] == FUEL_TYPE:
            # Gallons are a number for the IFTA report, so they wait on the IFTA page for the owner.
            ifta.suggest_fuel(year, doc["id"], doc["title"], found["date"], state[0] if state else "",
                              gallons[0] if gallons else "", found["total"])
        entries = load_log(year)
        entries.append({"doc_id": doc["id"], "title": doc["title"], "type": found["type"], "date": found["date"],
                        "total": found["total"], "state": state[0] if state else "", "how": found["how"], "snippet": snippet(text, found["marks"]),
                        "before": before, "when": datetime.datetime.now().isoformat(timespec="seconds")})
        save_log(year, entries)
        items = extract.load_queue(year)
        items.append({"id": item_id, "doc_id": doc["id"], "document": doc["title"], "form": ai.FORM,
                      "box": found["type"], "field": f"Sorted as: {found['type']}"
                      + (f", dated {found['date']}" if found["date"] else ""),
                      "value": found["total"], "amount": extract.parse_amount(found["total"]) if found["total"] else None,
                      "note": f"Sorted automatically by {found['how']}.", "source": found["how"], "status": "pending",
                      "added": datetime.datetime.now().isoformat(timespec="seconds")})
        extract.save_queue(year, items)
        result["sorted"] += 1
    return result


def undo(year: int, doc_id: int, client=None) -> str:
    client = client or paperless
    entries = load_log(year)
    entry = next((e for e in entries if e["doc_id"] == doc_id and not e.get("undone")), None)
    if entry is None:
        return "That receipt was not sorted automatically, or it was already undone."
    client.restore_document(doc_id, entry.get("before") or {})
    entry["undone"] = datetime.datetime.now().isoformat(timespec="seconds")
    save_log(year, entries)
    items = extract.load_queue(year)
    for it in items:
        if it.get("id") == f"ai{doc_id}" and it.get("status") == "pending":
            it["status"] = "skipped"  # not asked again; sort it by hand in Paperless
    extract.save_queue(year, items)
    ifta.skip_fuel_suggestion(year, doc_id)
    return f"Undone. {entry['title']} is unsorted again; set its type by hand in Paperless."


def ai_ready(settings: dict) -> bool:
    from . import stack
    try:
        return stack.ollama_status(settings)["has_model"]
    except Exception:
        return False
