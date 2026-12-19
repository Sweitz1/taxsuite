---
name: taxsuite-receipts
description: "Help with receipts: automatic sorting by date and type, fixing a wrong sort, totals and highlights."
version: 1.7.0
author: Tax Suite
metadata:
  hermes:
    category: taxsuite
    tags: [receipts, tax-suite, sorting]
---

# Receipts: automatic sorting and highlights

Use this when the owner asks about receipts, a receipt filed under the wrong type or year, or highlights.

## What happens by itself
Every 15 minutes the Tax Suite looks at new documents in Paperless that have no type yet:
1. It reads the **date**, the **total** (the last "Total" line that is not a subtotal) and words that
   point to a type.
2. If the words are unclear, the local AI picks the type. It only chooses from a fixed list.
3. It sets the type, the date and the **Tax Year** in Paperless, so the receipt is filed in the right
   year and folder. A December receipt scanned in January stays in December's year.
4. The total is **not counted** until the owner approves it on **Check numbers** ("Receipt totals to
   approve").

A document with no total is treated as not a receipt and left alone. If two types tie, it is left for
the owner to sort in Paperless.

## Receipt types and the words that pick them
- Truck - Fuel Receipt: diesel, DEF fluid, Pilot, Flying J, Love's, Petro, truck stop
- Truck - Maintenance Repair: truck repair, tire(s), alignment, oil change, brake(s), truck brands, truck wash
- Truck - Tolls Scales Parking: toll(s), E-ZPass, CAT scale, scale ticket, weigh station, parking
- Farm - Feed: feed, hay, mineral, Tractor Supply, Rural King, grain, bale(s), livestock
- Farm - Seed Fertilizer Chemicals: seed, fertilizer, herbicide, pesticide, lime, Roundup, nitrogen
- Farm - Vet Breeding: veterinary, vet clinic, animal hospital, vaccine, breeding, semen
- Farm - Repairs Machinery: John Deere, Kubota, New Holland, Case IH, tractor parts, baler, hydraulic
- Farm - Fuel: farm diesel, off-road diesel, dyed diesel, propane
- Receipt - Medical: pharmacy, Rx, prescription, CVS, Walgreens, clinic, dental, urgent care, copay
- Receipt - Charity: donation, thank you for your gift, tax-deductible, church, Goodwill, Salvation Army
- Receipt - Home Office: office supplies, Staples, Office Depot, printer, toner, ink cartridge
- Receipt - Business and Receipt - Vehicle Mileage: chosen by the owner or the AI only.

## Fixing a wrong sort
- More > **Receipts** lists sorted receipts by date. Open "What was read" to see the highlighted date,
  total and words.
- Press **Undo** to put the receipt back unsorted, then set the right type and Tax Year in Paperless
  (open the receipt's link, change Document type and Tax Year, Save).
- Or keep the sort and correct only the total or type on **Check numbers** before approving.
- Turn sorting off in Settings ("Sort new receipts by themselves"). "Sort new receipts now" runs it at once.

## Highlights
On Receipts and Check numbers, open **Highlight** on any row:
- Yellow = check this. Red = ask my preparer. Green = checked. Add a short note.
- Red and yellow items show on Home and on the cover of the preparer packet.

## Tips for good reading
Flat, well-lit photos; the whole receipt in the picture; faded thermal receipts scanned soon after buying.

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
