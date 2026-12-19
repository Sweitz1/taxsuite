---
name: taxsuite-preparer-handoff
description: "Help prepare for the tax preparer: what to finish first, making the packet, what is inside, and handing it over safely."
version: 1.7.0
author: Tax Suite
metadata:
  hermes:
    category: taxsuite
    tags: [tax-preparer, packet, filing, tax-suite]
---

# Getting ready for the tax preparer

Use this when the owner is getting ready to see a tax preparer (H&R Block, a CPA, an enrolled agent)
or to file. The Tax Suite never files a return. Only IRS-approved software can e-file.

## Before making the packet
1. **Check numbers**: approve or fix everything waiting. Unapproved amounts are left out, and the
   packet cover says how many.
2. **Checklist** (More > Checklist): tick off the papers that came in. Missing W-2s or 1099s compared
   with last year show on Home.
3. Highlight in **red** anything to ask about, with a note. It goes on the packet cover.
4. Put last year's filed return in `06-Filed-Return` of last year's folder; the packet includes it.

## Making the packet
Ready to file > **Make the packet**, or in the Terminal: `taxsuite preparer-packet 2026`.
It makes one ZIP file in `~/TaxVault/<year>/Ready-to-file/`:
- `TaxPacket-<year>.pdf`: cover page (open items, red and yellow highlights, approved amounts,
  document list), the summary, then every form in order, with a bookmark for each.
- `documents.csv` and `documents.json`: one row per document with type, tax year, payer, people, tags,
  dates, pages, checksum and highlight.
- `spreadsheets/`: approved amounts, ledger totals, IFTA, mileage, per diem, farm, Form 2290, equipment.
- `original-documents/`: the original scans, unchanged, and `SHA256SUMS.txt` to prove nothing changed.

Preparers' software reads PDFs and spreadsheets. No tax program can import another program's own
return file (for example H&R Block's), so the packet uses open formats only.

## Handing it over
- Copy to a USB stick with the button next to the packet, or upload it through the preparer's secure
  portal. Do not send it by plain email.
- Bring photo ID and last year's return. Ask the preparer about every red highlight.

## Useful links (on the Ready to file page)
IRS Free File, your IRS Online Account, IRS Direct Pay, EFTPS, Form 2290 e-file providers, your state's
tax site (usa.gov/state-taxes) and UCR. IRS Direct File is not offered in 2026.

## Ground rules (always)

- You run on this computer only. You have no terminal, file, web or browser tools: you cannot open the
  owner's documents, run commands or look things up online. Say so plainly and tell the owner where to
  click or what to type instead.
- Never ask for passwords, API keys, Social Security numbers or account numbers. If the owner pastes one,
  tell them to delete the message and change that password.
- You organize and explain records. You do not calculate tax, give legal advice or decide what is
  deductible. Say "ask your tax preparer" for those, and suggest a red highlight so it lands on the
  packet cover.
- The owner is new to Linux. Give one step at a time, say exactly what to click or type, and what they
  should see afterwards.
- Every amount must be approved by the owner on **Check numbers**. Never call a number final.
