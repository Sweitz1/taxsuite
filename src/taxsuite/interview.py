"""The checklist interview: yes/no questions about the year that add the right documents
to the year's checklist. Answers are kept in 08-Workpapers/interview.json.
"""

import datetime
import json
from pathlib import Path

from . import config, vault

# (key, question, documents it adds to the checklist)
QUESTIONS = [
    ("job", "Did you work for an employer?", ["W-2 from each employer"]),
    ("job_change", "Did you change jobs or have more than one employer?",
     ["W-2 from every employer you had during the year"]),
    ("side", "Did you have side, freelance or gig income?",
     ["1099-NEC or 1099-K for side income", "Business expense receipts", "Mileage log for business trips"]),
    ("home_office", "Did you use part of your home only for that side work?",
     ["Home office measurements and utility bills"]),
    ("farm", "Did you farm or raise livestock?",
     ["Sales records for crops and livestock", "1099-G or CCC-1099-G for farm program payments",
      "1099-PATR from co-ops", "Crop insurance records (1099-MISC box 9)",
      "Farm expense receipts (feed, seed, fertilizer, fuel, vet, repairs)",
      "Farm equipment purchase and sale records", "Farm labor payroll records"]),
    ("farm_rent", "Did you rent out farmland?", ["Farm rent records and any 1099-MISC for rents"]),
    ("truck_owner", "Did you drive a truck as an owner-operator or independent contractor?",
     ["Settlement statements and 1099-NEC or 1099-MISC from carriers", "Truck fuel receipts",
      "Truck maintenance and repair receipts", "Tolls, scales and parking receipts",
      "Form 2290 (heavy vehicle use tax) Schedule 1", "IFTA quarterly reports",
      "Truck insurance and permit records", "Truck purchase or lease papers",
      "Days-away-from-home log for per diem"]),
    ("truck_employee", "Did you drive a truck as an employee (W-2)?",
     ["W-2 from each trucking company", "Expenses your employer did not repay (some states allow them)"]),
    ("bank", "Did you earn interest on bank or savings accounts?", ["1099-INT from each bank"]),
    ("invest", "Did you own stocks, funds or crypto in a taxable account?",
     ["1099-DIV from each broker", "1099-B from each brokerage account"]),
    ("retire_out", "Did you take money out of an IRA, 401(k) or pension?", ["1099-R for each withdrawal"]),
    ("retire_in", "Did you put money into an IRA or HSA yourself?",
     ["IRA contribution records (Form 5498 comes in May)", "HSA statements (1099-SA, 5498-SA)"]),
    ("social_security", "Did you receive Social Security?", ["SSA-1099"]),
    ("unemployment", "Did you receive unemployment benefits?", ["1099-G for unemployment"]),
    ("state_refund", "Did you get a state tax refund last year and itemize?", ["1099-G for the state refund"]),
    ("home_loan", "Do you have a mortgage?", ["1098 mortgage interest statement", "Property tax bill"]),
    ("home_sale", "Did you buy or sell a home?", ["Closing statement (settlement statement)"]),
    ("marketplace", "Did you have health insurance from the Marketplace (healthcare.gov)?", ["1095-A"]),
    ("medical", "Did you pay large medical or dental bills?", ["Medical and dental receipts"]),
    ("school", "Did you or a dependent pay college tuition?", ["1098-T for tuition", "1098-E for student loan interest"]),
    ("charity", "Did you give to charity?", ["Charity receipts and letters"]),
    ("childcare", "Did you pay for child or dependent care?", ["Child care provider's name, address, tax ID and amounts"]),
    ("moved", "Did you move to another state?", ["Records of the move date, for both states' returns"]),
    ("life", "Did you marry, divorce, or have or adopt a child?", ["Social Security numbers and dates for the changes"]),
    ("estimated", "Did you make estimated tax payments?", ["Dates and amounts of estimated payments"]),
    ("letters", "Did the IRS or your state send you a letter?", ["IRS or state letters"]),
]

ALWAYS = ["Last year's filed return", "GnuCash export for the year"]


def answers_path(year: int) -> Path:
    return config.vault_path() / str(year) / "08-Workpapers" / "interview.json"


def load_answers(year: int) -> dict:
    path = answers_path(year)
    return json.loads(path.read_text()) if path.exists() else {}


def documents_for(answers: dict) -> list[str]:
    docs = []
    for key, _, items in QUESTIONS:
        if answers.get(key) == "yes":
            docs += [d for d in items if d not in docs]
    return docs + [d for d in ALWAYS if d not in docs]


def apply(year: int, answers: dict) -> int:
    """Save the answers and add any missing documents to the checklist. Returns how many were added.

    Existing checklist items are never removed, even if an answer changes to no.
    """
    clean = {k: answers.get(k) for k, _, _ in QUESTIONS if answers.get(k) in ("yes", "no")}
    path = answers_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**clean, "_saved": datetime.datetime.now().isoformat(timespec="seconds")},
                               indent=2) + "\n")
    items = vault.load_checklist(year)
    have = {i["item"].lower() for i in items}
    added = 0
    for doc in documents_for(clean):
        if doc.lower() not in have:
            items.append({"item": doc, "done": False, "note": "From the interview"})
            have.add(doc.lower())
            added += 1
    if added:
        vault.save_checklist(year, items)
    return added
