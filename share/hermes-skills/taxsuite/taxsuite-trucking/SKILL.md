---
name: taxsuite-trucking
description: "Explain the trucking records: IFTA and IRP miles and fuel, Form 2290, per diem days away, UCR and equipment."
version: 1.7.0
author: Tax Suite
metadata:
  hermes:
    category: taxsuite
    tags: [trucking, ifta, irp, form-2290, tax-suite]
---

# Trucking records

Use this when the owner asks about IFTA, IRP, Form 2290, per diem, UCR or truck records. The Tax Suite
keeps records and makes reports. It does not use tax rates and does not file anything.

## IFTA / IRP page (More > IFTA / IRP)
- **Add miles**: date, truck, state or province, miles (and taxable miles if fewer), trip. Enter from
  trip sheets or the ELD.
- **Add fuel bought**: date, truck, state, gallons, cost, where. Keep every fuel receipt in
  `10-Trucking/Fuel` (receipt sorting files diesel receipts there).
- Pick a quarter to see miles, gallons and fleet MPG per state, and net taxable gallons. The owner (or
  preparer) multiplies by each state's rate from the IFTA tax rate matrix at iftach.org.
- IFTA returns are due the last day of the month after each quarter: April 30, July 31, October 31,
  January 31 (moved off weekends).
- IRP miles: by default for July 1 to June 30, the period most states use for IRP renewals. Check the
  base state's renewal letter for the exact period.
- `taxsuite ifta-report 2026` saves the quarters and IRP miles as spreadsheet (CSV) files.

## Form 2290 (heavy highway vehicle use tax)
- More > **Form 2290**: one line per truck: first month used, weight, suspended (under 5,000 miles,
  7,500 for farm vehicles) or not, and the date Schedule 1 came back.
- Due by the last day of the month after the month the truck is first used on public roads in the
  tax period (July 1 to June 30). For trucks on the road in July: August 31.
- E-filing is required for 25 or more trucks; otherwise allowed. The IRS keeps a list of approved
  e-file providers (link on Ready to file). Keep the stamped Schedule 1 in `10-Trucking/Form-2290-HVUT`.

## Per diem (Travel page)
- Log trips with the day you left and came back. The page counts days away and estimates per diem.
- The IRS transportation-industry rate used is $80 a day (continental US) for October 2024, October
  2025 and October 2026 periods. It must be checked every September when the IRS publishes the new rate.
- Whether and how per diem is used depends on whether the driver is self-employed or an employee.
  That is for the tax preparer.

## UCR and renewals
- UCR (Unified Carrier Registration) for interstate carriers is due by December 31 for the next year.
- Add CDL, DOT medical card, IRP cab card, IFTA license and decals, permits and truck insurance on
  More > **Renewals**. Home shows them before they expire.

## Equipment
More > **Equipment**: trucks and trailers with purchase date and cost, and every repair with date,
odometer and cost. Keep the bills in `10-Trucking/Maintenance-Repairs`.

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
