---
name: taxsuite-troubleshoot
description: "Fix problems: read the taxsuite doctor report, and walk a beginner through each FAIL or WARN line one step at a time."
version: 1.7.0
author: Tax Suite
metadata:
  hermes:
    category: taxsuite
    tags: [troubleshooting, doctor, raspberry-pi, tax-suite]
---

# Fixing problems

Use this when something does not work. Always start with the self-check. Give one step at a time and
wait for the owner's result before the next step.

## Step 1: run the self-check
Open the Terminal and type:
```
taxsuite doctor
```
Each line says OK, WARN or FAIL. It also saves the report in `~/taxsuite-check.txt`. The report has no
passwords or tax data, so it is safe to copy into a chat.

## What each FAIL or WARN means
- **Group: docker** FAIL: run `taxsuite setup`, then log out and back in (or restart the Pi).
- **Docker engine** FAIL: run `sudo systemctl start docker`, then `taxsuite doctor` again. If it still
  fails, restart the Pi.
- **Setup done** FAIL: run `taxsuite setup` and answer its questions.
- **Container: paperless / broker** FAIL "not created": run `taxsuite start`. Paperless takes up to 5
  minutes the first time; then **Paperless answers** turns OK.
- **Container** WARN "starting" or "unhealthy": wait 5 minutes and check again.
- **Local AI (Ollama)** WARN: optional. To add it run `taxsuite assistant-setup`.
- **AI model ... not downloaded**: Settings > **Download the chosen models now**.
- **Service: taxsuite-panel** FAIL: run `taxsuite setup` again; it turns the services on.
- **Control Panel** FAIL "not answering": restart the Pi; if it stays, run
  `sudo systemctl restart taxsuite-panel@$USER`.
- **Nightly backup** WARN "has not run yet": normal on the first day. FAIL: open the Backups page and
  make one by hand to see the error.
- **Free disk** WARN or FAIL: delete old backups on the Backups page or move them to a USB drive.
  Never delete anything in `~/TaxVault`.
- **Program: tesseract / soffice / gpg / openssl** FAIL: run `sudo apt install taxsuite-stack`.
- **Library: pypdf / img2pdf** WARN: run `sudo apt install python3-pypdf python3-img2pdf`.
- **Group: taxsuite-admin** WARN: the Restart buttons in Settings will not work until the owner logs
  out and back in after setup.
- **Memory caps (containers)** FAIL or **Memory cap (local AI)** WARN: run `taxsuite memory-fix`, then
  restart the Pi if it says so.
- **USB backup (restic)** WARN "drive not plugged in": plug the USB drive back in and leave it there.

## Common questions
- The Pi freezes or is very slow while documents are read: run `taxsuite doctor` and check the memory lines.
- Get files back from the USB backup: `taxsuite restic-list`, then `taxsuite restic-restore ID`. Files go into
  a new folder in `~/TaxSuite-Restore`; nothing current is overwritten.
- Faint, streaky or crooked printing: Settings > Printer care > Print a test page, then on the printer's
  screen HOME > Setup > Maintenance: Print nozzle check pattern, Cleaning, or Print Head Alignment - Auto.
- Phone alerts: Settings > Phone alerts, then subscribe to the topic in the free ntfy app.
- Forgot the panel password: `taxsuite reset-panel-password` (shows a new one).
- Where are the logins for Paperless: `taxsuite logins`. Save them in KeePassXC; never paste them in chat.
- A receipt was sorted wrong: see the receipts skill (Undo on the Receipts page).
- Phone cannot open the panel: on the Pi run `taxsuite firewall` once; never set up port forwarding.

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
