"""Read box amounts from W-2, 1099 and SSA-1099 text, using rules only (no AI).

Paperless has already turned each scan into text. This finds each box's label
and the amount that belongs to it, and puts the result in the year's review
queue. Nothing read here is used until the owner approves it.
"""

import collections
import datetime
import json
import re
from pathlib import Path

from . import config

WITHHELD = r"federal\s*income\s*tax\s*withheld"

# form -> list of (box, label shown to the owner, regex for the printed label)
FORMS = {
    "W-2": [
        ("1", "Wages, tips, other compensation", r"wages,?\s*tips,?\s*(and\s*)?other\s*comp"),
        ("2", "Federal income tax withheld", WITHHELD),
        ("3", "Social security wages", r"social\s*security\s*wages"),
        ("4", "Social security tax withheld", r"social\s*security\s*tax\s*withheld"),
        ("5", "Medicare wages and tips", r"medicare\s*wages\s*and\s*tips"),
        ("6", "Medicare tax withheld", r"medicare\s*tax\s*withheld"),
        ("16", "State wages, tips, etc.", r"state\s*wages,?\s*tips"),
        ("17", "State income tax", r"state\s*income\s*tax"),
    ],
    "1099-INT": [
        ("1", "Interest income", r"(?<!tax-exempt\s)interest\s*income"),
        ("3", "Interest on U.S. Savings Bonds and Treasury obligations", r"interest\s*on\s*u\.?\s*s\.?\s*savings\s*bonds"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "1099-DIV": [
        ("1a", "Total ordinary dividends", r"total\s*ordinary\s*dividends"),
        ("1b", "Qualified dividends", r"qualified\s*dividends"),
        ("2a", "Total capital gain distributions", r"total\s*capital\s*gain\s*distr"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "1099-NEC": [
        ("1", "Nonemployee compensation", r"nonemployee\s*compensation"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "1099-B": [
        ("1d", "Proceeds (total)", r"total\s*proceeds|proceeds\s*total"),
        ("1e", "Cost or other basis (total)", r"total\s*cost\s*(or\s*other\s*)?basis|cost\s*basis\s*total"),
        ("1g", "Wash sale loss disallowed (total)", r"(total\s*)?wash\s*sale\s*loss\s*disallowed"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "1099-MISC": [
        ("1", "Rents", r"(?<![a-z])rents(?![a-z])"),
        ("2", "Royalties", r"royalties"),
        ("3", "Other income", r"(?<![a-z])other\s*income"),
        ("4", "Federal income tax withheld", WITHHELD),
        ("9", "Crop insurance proceeds", r"crop\s*insurance\s*proceeds"),
    ],
    "1099-G": [
        ("1", "Unemployment compensation", r"unemployment\s*compensation"),
        ("2", "State or local income tax refunds", r"state\s*or\s*local\s*income\s*tax\s*refunds"),
        ("4", "Federal income tax withheld", WITHHELD),
        ("7", "Agriculture payments", r"agricultur(e|al)\s*payments"),
    ],
    "1099-PATR": [
        ("1", "Patronage dividends", r"(?<!non)patronage\s*dividends"),
        ("2", "Nonpatronage distributions", r"nonpatronage\s*distributions"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "1099-R": [
        ("1", "Gross distribution", r"gross\s*distribution"),
        ("2a", "Taxable amount", r"taxable\s*amount(?!\s*not)"),
        ("4", "Federal income tax withheld", WITHHELD),
    ],
    "SSA-1099": [
        ("5", "Net benefits", r"net\s*benefits"),
        ("6", "Voluntary federal income tax withheld", r"voluntary\s*federal\s*income\s*tax\s*withheld"),
    ],
    "1098 Mortgage Interest": [
        ("1", "Mortgage interest received", r"mortgage\s*interest\s*received"),
        ("5", "Mortgage insurance premiums", r"mortgage\s*insurance\s*premiums"),
        ("6", "Points paid on purchase", r"points\s*paid\s*on\s*purchase"),
        ("10", "Real estate taxes (if shown)", r"(real\s*estate|property)\s*tax(es)?(?!\s*id)"),
    ],
    "1098-T Tuition": [
        ("1", "Payments received for qualified tuition", r"payments\s*received\s*for\s*qualified\s*tuition"),
        ("5", "Scholarships or grants", r"scholarships\s*or\s*grants"),
    ],
}

DEDUCTION_FORMS = {"1098 Mortgage Interest", "1098-T Tuition"}
BY_HAND = "Entered by hand"
HAND_CATEGORIES = ["Property tax", "Charity (cash)", "Charity (goods)", "Medical and dental",
                   "Education", "Retirement contributions", "Home office", "Vehicle mileage",
                   "Business expense", "Farm expense", "Truck expense", "Other deduction"]


def kind_of(item: dict) -> str:
    form = item.get("form", "")
    if form == "AI suggestion":
        return "suggestion"  # counted only through the deduction it creates when approved
    return "deduction" if form in DEDUCTION_FORMS or form == BY_HAND else "income"

# Forms whose totals come in several sections that are added together.
SECTIONED = {"1099-B"}

# Amounts must have cents, so box numbers, years and ID numbers are not mistaken for money.
AMOUNT = re.compile(r"(?<![\d.,])\$?\s?(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})(?![\d])")
MAX_GAP = 250  # characters between a label and its amount


def parse_amount(text: str) -> float | None:
    clean = text.replace("$", "").replace(",", "").strip()
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", clean):
        return None
    return round(float(clean), 2)


def read_form(form: str, text: str) -> list[dict]:
    """Return [{box, label, value, amount, note}] for the boxes found in one document."""
    if form not in FORMS:
        return []
    low = text.lower()
    events = []
    for box, label, pattern in FORMS[form]:
        for m in re.finditer(pattern, low):
            events.append((m.end(), "label", box))
    for m in AMOUNT.finditer(text):
        events.append((m.start(), "amount", f"{m.group(1)}.{m.group(2)}"))
    events.sort(key=lambda e: (e[0], e[1] != "label"))

    # Labels wait in line; each amount goes to the oldest waiting label nearby.
    # That handles both "label amount label amount" and "label label / amount amount" layouts.
    found = collections.defaultdict(list)
    waiting: list[tuple[int, str]] = []
    for pos, kind, value in events:
        waiting = [(p, b) for p, b in waiting if pos - p <= MAX_GAP]
        if kind == "label":
            if all(b != value for _, b in waiting):
                waiting.append((pos, value))
        elif waiting:
            _, box = waiting.pop(0)
            found[box].append(value)

    labels = {box: label for box, label, _ in FORMS[form]}
    out = []
    for box, label, _ in FORMS[form]:
        values = found.get(box)
        if not values:
            continue
        counts = collections.Counter(values)
        value, _ = counts.most_common(1)[0]
        note = ""
        if form in SECTIONED and len(counts) > 1:
            # Brokerage statements have one total per section (short-term, long-term, ...).
            value = f"{sum(parse_amount(v) for v in counts):,.2f}"
            note = ("Added up the section totals " + ", ".join(counts) +
                    ". Check this against the summary page of the brokerage statement.")
        elif len(counts) > 1:
            others = ", ".join(v for v in counts if v != value)
            note = f"Also saw {others}. Check against the paper form."
        out.append({"box": box, "label": labels[box], "value": value,
                    "amount": parse_amount(value), "note": note})
    return out


# ---------- review queue ----------

def queue_path(year: int) -> Path:
    return config.vault_path() / str(year) / "08-Workpapers" / "review-queue.json"


def load_queue(year: int) -> list[dict]:
    path = queue_path(year)
    return json.loads(path.read_text()) if path.exists() else []


def save_queue(year: int, items: list[dict]) -> None:
    path = queue_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2) + "\n")
    tmp.replace(path)


def add_to_queue(year: int, doc_id: int, title: str, form: str, results: list[dict], person: str = "") -> int:
    """Add new readings. A box already in the queue (in any state) is left alone."""
    items = load_queue(year)
    known = {i.get("id") for i in items}
    added = 0
    for r in results:
        item_id = f"p{doc_id}-{form}-{r['box']}"
        if item_id in known:
            continue
        items.append({
            "id": item_id, "doc_id": doc_id, "document": title, "form": form,
            "box": r["box"], "field": f"Box {r['box']}: {r['label']}",
            "value": r["value"], "amount": r["amount"], "note": r["note"],
            "source": "rules", "status": "pending", "person": person,
            "added": datetime.datetime.now().isoformat(timespec="seconds"),
        })
        added += 1
    if added:
        save_queue(year, items)
    return added


def review(year: int, item_id: str, approve: bool, value: str | None = None, person: str | None = None) -> str:
    """Approve (optionally with a corrected value) or reject one item. Returns a message."""
    items = load_queue(year)
    for it in items:
        if it.get("id") != item_id or it.get("status") != "pending":
            continue
        if approve and it.get("form") == "AI suggestion":
            return "Approve suggestions with their own Approve button."
        if person is not None:
            it["person"] = person.strip()[:40]
        if approve:
            if value is not None and value.strip() != it["value"]:
                amount = parse_amount(value)
                if amount is None:
                    return "That value is not an amount like 1234.56. Nothing was saved."
                it["corrected_from"] = it["value"]
                it["value"], it["amount"] = f"{amount:,.2f}", amount
            it["status"] = "approved"
        else:
            it["status"] = "rejected"
        it["reviewed"] = datetime.datetime.now().isoformat(timespec="seconds")
        save_queue(year, items)
        return "Approved." if approve else "Rejected."
    return "That item was already reviewed."


def add_by_hand(year: int, category: str, description: str, amount_text: str, person: str = "") -> str:
    """An amount the owner typed in (a receipt, a charity gift). It counts as approved."""
    amount = parse_amount(amount_text)
    if category not in HAND_CATEGORIES:
        return "Pick a category."
    if amount is None:
        return "That is not an amount like 1234.56. Nothing was saved."
    items = load_queue(year)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    items.append({
        "id": "h" + datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"), "doc_id": None,
        "document": description[:120] or category, "form": BY_HAND, "box": category,
        "field": category, "value": f"{amount:,.2f}", "amount": amount, "note": "",
        "source": "you", "status": "approved", "added": now, "reviewed": now, "person": person.strip()[:40],
    })
    save_queue(year, items)
    return "Added."


def remove_by_hand(year: int, item_id: str) -> str:
    items = load_queue(year)
    for it in items:
        if it.get("id") == item_id and it.get("source") == "you" and it.get("status") == "approved":
            it["status"] = "removed"
            save_queue(year, items)
            return "Removed."
    return "Nothing to remove."


def income_summary(year: int, kind: str = "income", person: str = "") -> list[dict]:
    """Approved amounts added up per form and box, with the documents behind each."""
    groups: dict[tuple, dict] = {}
    for it in load_queue(year):
        if it.get("status") != "approved" or not isinstance(it.get("amount"), (int, float)):
            continue
        if kind_of(it) != kind:
            continue
        if person and it.get("person", "") != person:
            continue
        key = (it.get("form", ""), it.get("box", ""))
        g = groups.setdefault(key, {"form": key[0], "box": key[1],
                                    "field": it.get("field", ""), "total": 0.0, "documents": []})
        g["total"] = round(g["total"] + it["amount"], 2)
        g["documents"].append({"document": it.get("document", ""), "value": it.get("value", ""),
                               "id": it.get("id"), "by_hand": it.get("source") == "you"})
    order = {form: i for i, form in enumerate([*FORMS, BY_HAND])}
    boxes = {form: [b for b, _, _ in rows] for form, rows in FORMS.items()}
    boxes[BY_HAND] = HAND_CATEGORIES
    return sorted(groups.values(), key=lambda g: (
        order.get(g["form"], 99),
        boxes.get(g["form"], []).index(g["box"]) if g["box"] in boxes.get(g["form"], []) else 99))


def read_from_paperless() -> dict:
    """Read every W-2, 1099 and SSA-1099 in Paperless into the review queues."""
    from . import paperless, vault  # here, so this module can be tested without them

    result = {"documents": 0, "added": 0, "no_numbers": [], "no_tax_year": 0}
    for doc in paperless.documents_with_text(list(FORMS)):
        if doc["year"] is None:
            continue
        result["documents"] += 1
        if not doc["has_tax_year"]:
            result["no_tax_year"] += 1
        found = read_form(doc["type"], doc["content"])
        if not found:
            result["no_numbers"].append(doc["title"])
            continue
        vault.init_year(doc["year"])
        result["added"] += add_to_queue(doc["year"], doc["id"], doc["title"], doc["type"], found,
                                        doc.get("person", ""))
    return result
