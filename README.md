# Tax Suite

> **Records only. Not tax, legal or financial advice. No warranty.** Check everything with a
> qualified tax professional before you file. You are responsible for your own return.

A personal tax document suite for a Raspberry Pi 5 (8 GB) running Debian 13 (trixie).
One web Control Panel on port 8800, Paperless for documents, optional Docassemble (off by default),
and your files organized as `~/TaxVault/<YEAR>/<category>/`.

For a household's own paperwork: personal taxes, a family hobby farm and family truck driving.
It does not calculate tax or file returns. The AI only sorts and reads documents; every number
waits for your approval. **Early version: not yet tested on a real Pi.**

This repository holds code only. Never add tax documents, logins or backups to it.

## How it works

```
 phone / scanner / PDF ──► ~/TaxVault/00-Inbox ──► Paperless reads the text (OCR) and files it
                                                     into ~/TaxVault/<YEAR>/<category>/
                                                              │
               rule-based reader pulls W-2 / 1099 / 1098 boxes ┘
                                     │
                           Review queue: you check each amount against the paper and approve
                                     │
          Income, Deductions, IFTA, Farm, Form 2290 pages ──► Summary packet (PDF)
                                                              ──► Ready to file folder
                                                              ──► your filing software or preparer
```

Everything runs on the Pi. Nothing is sent to the internet, and the Pi is never opened to it.

**Made to be simple.** The menu has six items: Home, Add papers, Check numbers, My totals, Ready to
file and More. Home shows the four steps with what is waiting, and one line that says whether
everything is running. Every other page is under More, grouped by trucking, farm, family and this
computer. To see every page in the menu instead, tick *Show every page* in Settings. The **Tax
Suite** icon opens the panel in its own window, like a normal program (`taxsuite open`).

| Home: four steps, reminders and one health line | Review queue: nothing counts until you approve it |
|---|---|
| ![Home](docs/screenshots/home.png) | ![Review queue](docs/screenshots/review.png) |
| **Income: totals and last year side by side** | **IFTA / IRP: miles and fuel by state** |
| ![Income](docs/screenshots/income.png) | ![IFTA](docs/screenshots/ifta.png) |
| **Ready to file: preparer packet, official links, due dates** | **Phone: snap a receipt on the home Wi-Fi** |
| ![Ready to file](docs/screenshots/ready.png) | ![Phone capture](docs/screenshots/phone-capture.png) |
| **More: every other page, grouped and explained** | **Receipts: sorted by date and type, with highlights** |
| ![More](docs/screenshots/more.png) | ![Receipts](docs/screenshots/receipts.png) |

Screenshots are from `taxsuite demo`; every name and amount in them is made up.

## Try it with made-up papers

```
taxsuite demo
```

Opens a separate Control Panel at <http://127.0.0.1:8801> (password `demo`) filled with invented
W-2s, receipts, farm and trucking records. It keeps everything in `~/.local/share/taxsuite-demo`
and never touches your real documents, settings or containers. Add `--lan` to open it from a phone
at home, `--reset` to start over. Press Ctrl+C to stop it.

## Check that everything works

```
taxsuite doctor
```

Checks Docker, the containers, Paperless, the local AI, the services, the panel, the inbox and the
nightly backup, and prints one report with OK, WARN or FAIL on each line. It saves the same report
in `~/taxsuite-check.txt`. The report has no passwords, document names or amounts, so it is safe to
paste when asking for help.

## What gets installed

| Package | What it does |
|---|---|
| `taxsuite-stack` | Pulls in Docker, Docker Compose, Tesseract OCR, LibreOffice Calc and Writer, GnuPG, OpenSSL, jq, curl, Python. Recommends GnuCash, Document Scanner, KeePassXC, ufw. Installs no files itself. |
| `taxsuite` | The `taxsuite` command, the Control Panel service, the container setup and a menu icon. |

Pinned container versions (they change only when you install a newer `taxsuite` package):
Paperless-ngx 3.6.2, Valkey 9.2.2, Docassemble 1.10.22.

## Where your things live

| Folder | What |
|---|---|
| `~/TaxVault/<YEAR>/` | Your documents by year: 01-Income, 02-Deductions, 03-Receipts, 04-Bank-Statements, 05-Ledger, 06-Filed-Return, 07-IRS-State-Letters, 08-Workpapers, 09-Farm, 10-Trucking, 00-Unsorted |
| `~/TaxVault/00-Inbox/` | Drop scans here. Paperless takes them in and removes them from this folder. |
| `~/.config/taxsuite/` | Settings and the generated logins (only your user can read them) |
| `~/.local/share/taxsuite/` | Paperless and Docassemble data |
| `~/TaxSuite-Backups/` | Backups made from the panel or with `taxsuite backup` |

Upgrading or removing the packages never touches these folders.

## Fresh install, step by step

Do these one at a time in the Terminal. Type or paste one line, press Enter, and wait
for it to finish before the next.

**0. Prepare the SD card** (on any Windows, Mac or Linux computer).

1. Install **Raspberry Pi Imager** from raspberrypi.com/software and open it.
2. Device: **Raspberry Pi 5**. Operating system: **Raspberry Pi OS (64-bit)** (the one with the
   desktop). Storage: your SD card: 64 GB for the Light edition, 128 GB for the Full edition
   (see "Light or Full" below). A card marked A2 is faster.
3. When it offers to customise settings, say yes: pick a username and password, your Wi-Fi, and your
   time zone. Then write the card. This erases the card.
4. Put the card in the Pi, connect screen, keyboard and mouse, power on, and finish the welcome
   screens. Open the **Terminal** (black icon at the top).

**1. Update the Pi.**

```
sudo apt update && sudo apt full-upgrade -y
```

It asks for your password (nothing shows while you type) and ends back at the prompt
with no red `E:` lines. Restart the Pi if it updated a lot.

**2. Get the code and build the two packages.** One line at a time:

```
sudo apt install -y git
```

```
git clone https://github.com/Sweitz1/taxsuite.git ~/taxsuite-src
```

```
cd ~/taxsuite-src && ./build.sh
```

The last lines list two files, `taxsuite-stack_..._all.deb` and `taxsuite_..._all.deb`.
(Or copy the two .deb files from the project folder on a USB stick into a folder and `cd` there.)

**3. Go to the folder with the packages.**

```
cd ~/taxsuite-src/dist
```

**4. Install both packages.** apt also downloads Docker, the scanner and printer tools, and the
rest, which takes a few minutes.

```
sudo apt install ./taxsuite-stack_*_all.deb ./taxsuite_*_all.deb
```

Answer `Y` if asked. The end of the output says:

```
Tax Suite installed. Next, as your normal user (no sudo), run:
    taxsuite setup
```

**5. Run setup the first time.**

```
taxsuite setup
```

On a fresh Pi it stops after step 1 with
`Done. Now restart the Pi (or log out and back in), then run taxsuite setup again.`
That gives your user permission to use Docker. Restart the Pi.

**6. Run setup again.**

```
taxsuite setup
```

It first asks which edition you want and suggests one from the card size:

```
This card holds 128 GB. Which edition?
  1. Light: for a 64 GB card
  2. Full: for a 128 GB card or bigger  (suggested)
Type 1 or 2 and press Enter [2]:
```

Press Enter to take the suggestion. Then it downloads the containers (10 to 30 minutes the first
time) and ends with:

```
All done.
Open the Control Panel:  http://localhost:8800
See your logins with:    taxsuite logins
```

**7. See your logins.**

```
taxsuite logins
```

Save them in KeePassXC. Never paste them into a chat or an email.

**8. Open the Control Panel** at <http://localhost:8800> and sign in with `PANEL_PASSWORD`.

**Optional: the AI assistant.** One step: Ollama, the AI models for your edition, Hermes and a
desktop icon. It asks once before it starts.

```
taxsuite assistant-setup
```

**Optional: use the panel from your phone on the home Wi-Fi.**

```
taxsuite firewall
```

Then open `http://<the Pi's name or address>:8800` on the phone. Never set up port
forwarding on the router.

**Last step: check everything.** Run `taxsuite doctor` and look for FAIL lines.

## Filing documents

1. Scan or save a document into `~/TaxVault/00-Inbox`, or use **Documents > Add documents** in the panel.
2. In Paperless (port 8000), set the **Document type** (W-2, 1099-INT, Receipt - Medical and so on)
   and the **Tax Year** field. A W-2 that arrives in January belongs to last year, so set Tax Year.
   Paperless then stores it as `<Tax Year>/<category>/<title>` and learns to guess the type next time.
3. Press **Copy filed documents from Paperless into TaxVault** on the Documents page
   (or run `taxsuite sync`). Each copy is checked; nothing is moved or deleted.

## Reading amounts from W-2s and 1099s

On the **Review queue** page, press **Read amounts from documents in Paperless**. It reads the
boxes of every W-2, 1099-INT, 1099-DIV, 1099-NEC, 1099-R and SSA-1099 (set the Document type
in Paperless first) using fixed rules, not AI. Compare each amount with the paper form,
correct it if needed and approve it. Approved amounts are added up on the **Income** page.
Nothing is used before you approve it.

## Deductions, ledger and the summary packet

- **Deductions**: 1098 mortgage and 1098-T amounts come through the review queue. Add receipts,
  charity gifts and other amounts by hand on the Deductions page.
- **Ledger**: in GnuCash choose File > Export > Export Transactions to CSV (all accounts, the
  tax year's dates) and add the file on the Ledger page. It shows totals per Income and
  Expenses account and saves them as `category-totals-<year>.csv` for LibreOffice Calc.
- **Summary**: one page with approved income, deductions, ledger totals, the checklist and
  document counts. **Make the summary PDF** saves it in 08-Workpapers.

## Reminders, comparison, mileage and USB backups

- **Home** lists documents that came last year but not yet this year (by form and payer name),
  folders that are empty this year, and seasonal reminders.
- **Income** and **Deductions** compare this year's approved totals with last year's and mark
  changes of 25% or more.
- **Mileage** keeps a trip log per year as a spreadsheet file in 03-Receipts/Vehicle-Mileage.
- **USB backup**: plug in a USB drive and run `taxsuite backup-usb`. It makes a backup and
  writes an encrypted copy (AES-256, with a passphrase you choose) to the drive. Save the
  passphrase in KeePassXC; without it the copy cannot be opened.

## Checklist questions and AI receipt sorting

- **Checklist > Answer a few questions**: yes/no questions about your year (new job, side
  income, mortgage, Marketplace insurance, tuition and so on). Each yes adds the documents
  you need to that year's checklist. It is built into the panel, so it works without Docassemble.
- **Review queue > Ask the local AI about new documents**: for documents that have no type
  yet, the local AI (Ollama, on the Pi only) suggests a receipt type and total. It has no tools
  and its answer must be one of the fixed types. Approving a suggestion sets the type in
  Paperless and adds the total to Deductions. Needs `taxsuite ai-setup` first.

## Farm and trucking

- TaxVault has **09-Farm** (sales, program payments, co-op 1099-PATR, crop insurance, feed,
  seed and fertilizer, fuel, vet, repairs, labor, equipment, land rent) and **10-Trucking**
  (settlements, fuel, maintenance, tolls and scales, per diem log, Form 2290, IFTA, insurance
  and permits, truck purchase or lease), each with matching Paperless document types.
- 1099-G (including farm program payments in box 7), 1099-PATR and 1099-MISC (rents, crop
  insurance) are read into the review queue.
- The checklist questions ask about farming, renting out farmland and driving as an
  owner-operator or a company driver.
- **Travel** has the mileage log and a days-away-from-home log for truck drivers' per diem.
- **IFTA / IRP** page: log miles per state or province and every fuel purchase, per truck.
  It shows each quarter's IFTA figures (total and taxable miles, fleet MPG, taxable gallons,
  tax-paid gallons and net taxable gallons per jurisdiction, with the due date) and IRP miles
  and percentages per jurisdiction for the reporting period (July 1 to June 30 by default).
  **Save these reports as spreadsheet files** writes CSVs into 10-Trucking/IFTA. It does not
  use tax rates; multiply the net gallons by the quarter's rates from iftach.org when you file.
- **Form 2290** page: each truck's tax period (July 1 to June 30), due date, weight category,
  stamped Schedule 1 date, and for suspended trucks the miles used against the 5,000-mile
  limit (7,500 for farm trucks), taken from the IFTA / IRP log. Home warns before it is due.
- **Equipment** page: trucks, trailers, tractors and implements with purchase date and cost
  (for depreciation), sale details, and a maintenance history with upkeep totals.
- **Estimated tax**: the Income page lists the federal due dates (moved off weekends) and records
  federal and state payments. Home reminds you three weeks before each one.
- **Per diem**: Travel shows an estimate from the IRS special transportation rate. The rates are
  in `perdiem.py` with the IRS Notice they came from; check them every year.
- **Phone capture**: on the home Wi-Fi, open `http://<the Pi's name>:8800/capture` on your phone,
  take a photo of a receipt and it goes straight to the Paperless inbox. Run `taxsuite firewall`
  once so the phone can reach the Pi. Nothing goes over the internet.
- A hobby farm is taxed differently from a farm run as a business. Ask whoever prepares the
  return which one applies; the suite only keeps the records.

## Protection, family and record keeping

- **Nightly backups** at 2:30 AM (turned on by `taxsuite setup`). The newest 7 automatic backups
  are kept; backups you make yourself are never removed. Home warns if one fails or none ran.
- **Renewals**: CDL, DOT medical card, UCR, IRP cab card, IFTA license, permits, insurance and
  registrations, with reminders on Home 30 days before each date.
- **HTTPS**: `taxsuite https-setup` makes a certificate on the Pi and the panel moves to
  `https://`. Browsers warn once; check the fingerprint it prints, then accept.
  `taxsuite https-setup --off` goes back.
- **Family members**: add names in Settings, press Set up Paperless document types, then tag
  documents "Person - Name" in Paperless. Their amounts are marked with that person, and
  Income and Deductions can show one person at a time.
- **Farm**: a log of livestock and crops (born, bought, harvested, sold, died, used) with
  year-end counts and sales, and a yearly hobby-or-business record (hours, income, expenses,
  how the farm is run).
- **Keep or shred**: for each tax year, when its papers may usually be shredded. Nothing is
  ever deleted by the suite.

## Scanning and printing (all-in-one printer)

Printers and scanners with **AirPrint** or **Mopria** work with no driver (the packages install
SANE with sane-airscan, ipp-usb for USB, and CUPS).

1. Connect the printer to the same Wi-Fi as the Pi (or plug in its USB cable).
2. Settings > **Printer and scanner** > **Look for scanners**, wait a minute, reload, pick your
   scanner and printer, then **Save**. Black and white at 300 dpi is right for tax papers.
3. **Add papers** now has a **Scan** button: put the papers in the feeder and press it. With *Each
   page is its own document* ticked, a stack of receipts becomes one document per receipt. Choose
   *ADF Duplex* for two-sided forms, *Flatbed* for one page on the glass.
4. The Summary page and the preparer packet get a **Print** button (two-sided).

The Scan button also works from your phone on the home Wi-Fi: it scans on the printer.

**Canon PIXMA TR8620 / TR8622 series** (20-sheet feeder, AirPrint, Ethernet): expected to work
both ways, through AirPrint scanning and through SANE's own Canon PIXMA support. If both show up
under Look for scanners, pick the one that starts with "eSCL". Its feeder is called
"Automatic Document Feeder" there; it scans one side, so for two-sided forms scan the fronts,
flip the stack and scan again. Not yet tried on real hardware.

**Printer care** (Settings, below Printer and scanner, or `taxsuite printer-test`):
- **Print a test page**: one page with each ink color, a gray scale, fine lines for alignment and
  small text, so faint, streaky or crooked printing is easy to spot.
- **Ink levels**: shown as bars when the printer reports them (AirPrint printers usually do).
- **Nozzle check, cleaning and print head alignment** are run by the printer itself. The card lists the
  touch-screen steps for the Canon TR8600 series (HOME > Setup > Maintenance). Linux has no standard way
  to start them from the computer for this printer.

## Receipts sort themselves, and highlights

- **Automatic sorting** (Receipts page, under More): every 15 minutes, new documents in Paperless
  that have no type are read. Fixed rules find the receipt's **date**, its **total**, and words like
  *diesel*, *feed*, *pharmacy* or *toll* that point to its **type** (truck fuel, truck repairs,
  tolls and scales, farm feed, seed, vet, machinery, farm fuel, medical, charity, home office).
  When the rules are unsure, the local AI picks the type (no tools, fixed answer form). The type,
  the date and the **tax year** are then set in Paperless, so a December receipt scanned in January
  still lands in the right year. Every change has an **Undo** button. Totals are never counted
  until you approve them on Check numbers. Turn it off in Settings.
- **Highlights**: the date, total and words that were read are highlighted in the receipt's text,
  so you can check them at a glance. You can also mark any receipt or amount **yellow** (check
  this), **red** (ask my preparer) or **green** (checked), with a note. Red and yellow highlights
  show on Home and on the cover of the preparer packet, and in its `documents.csv`.

## Ready to file, signing and family uploads

- **Ready to file** (page): makes the year's summary packet and copies your income and deduction
  forms into `~/TaxVault/<YEAR>/Ready-to-file`, for your filing software or your tax preparer.
  The suite does not e-file: only IRS-approved software can. The page links to IRS Free File,
  your IRS Online Account, Direct Pay, EFTPS, the Form 2290 e-file providers, your state's
  tax site and UCR. It also lists the dates coming due in the next year (W-2s, returns,
  extensions, IFTA quarters, Form 2290, UCR). Dates and links were checked on 2026-12-19;
  check them again each year. Dates due in the next three weeks also show on Home.
- **Packet for your tax preparer** (Ready to file page, or `taxsuite preparer-packet 2026`): one
  ZIP file to hand over before anything is filed. Inside: one PDF with a cover page (open items,
  approved amounts, list of documents), the summary, then every form in order with a bookmark for
  each; `documents.csv` and `documents.json` with each document's type, tax year, payer, people,
  tags, dates, page count and checksum (from Paperless); spreadsheet (CSV) files of the approved amounts, ledger totals, IFTA, mileage, per diem,
  farm, Form 2290 and equipment logs; the original files, unchanged; and checksums. Last year's
  filed return is added if it is in `06-Filed-Return`. Copy it to a USB drive with one button, or
  use your preparer's secure upload. Don't send it by plain email. Preparers' software (H&R Block,
  Drake, Lacerte, UltraTax and others) reads PDFs and spreadsheets; no tax program can import
  another program's own return file, so the packet uses only open formats.
- **Signing** (page): DocuSeal, a free signing tool that runs on the Pi. Turn it on in
  Settings and press Start everything. It opens at port 3000. Put PDFs to sign in
  `~/TaxVault/To-sign`. People outside your home network can't reach it. For the IRS e-file
  signature (Form 8879), use your filing software's own signing step.
- **Family upload link** (Settings): a page where family members on your home Wi-Fi can send
  photos and PDFs into the Paperless inbox without the panel password. They can only upload.
  It is off until you turn it on, and making a new link stops the old one.

## AI assistant (Hermes Desktop), one step

One command sets up the whole assistant. It explains what it will download, checks the free
space, and asks you once:

```
taxsuite assistant-setup
```

It then does all of this by itself:

- installs Ollama (the local AI), if it is missing, and tunes it for the Pi
- downloads two models: **llama3.2:1b** (fast, sorts receipts) and **lfm3:1.7b**, which
  thinks before it answers and shows its thinking (about 1.7 GB together)
- installs Hermes Agent and writes its settings: local AI only, 64K context, reasoning
  shown, and no terminal, web, browser or file tools
- puts a **Tax Suite Assistant** icon on the Desktop and in the menu

The first time you open Tax Suite Assistant, Hermes builds its Desktop app. This takes about
10 to 30 minutes on a Pi 5. A black window shows the progress: leave it open while you use
the assistant. Later starts are quick.

**Tax Suite skills for the assistant.** The package installs seven Hermes skills, read-only, in
`/usr/share/taxsuite/hermes-skills/taxsuite/`, and the setup points Hermes at them:

| Skill | Helps with |
|---|---|
| taxsuite-guide | the four steps, the menu, every page, where files live |
| taxsuite-receipts | automatic sorting, the words that pick each type, Undo, highlights |
| taxsuite-trucking | IFTA and IRP logs, Form 2290, per diem days, UCR, renewals, equipment |
| taxsuite-farm | farm log, hobby-or-business record, farm papers and forms |
| taxsuite-preparer-handoff | what to finish first, the preparer packet, handing it over safely |
| taxsuite-deadlines | the yearly due dates and Home reminders |
| taxsuite-troubleshoot | reading `taxsuite doctor`, one fix per FAIL or WARN line |

Ask the assistant things like "how do I fix a receipt that was sorted wrong?" or type `/taxsuite-troubleshoot`.
The skills tell it never to ask for passwords, never to call a number final, and to send tax questions to
your preparer. They update with the package. After upgrading from an older version, run
`taxsuite hermes-setup` once so Hermes finds them.

You can pick another assistant model in Settings, under AI model for the assistant, and press
**Download the chosen models now**. The assistant only talks with you; it never changes your
numbers. Bigger models answer better but are slower and need more memory.

## Light or Full edition

The same program in two sizes. Pick at setup, or switch any time with `taxsuite edition full` or
`taxsuite edition light`. Your documents and numbers stay the same.

| | Light (64 GB card) | Full (128 GB card or bigger) |
|---|---|---|
| Receipt-sorting AI | Llama 3.2 1B (1.3 GB, fastest) | Llama 3.2 3B (2 GB, sorts better) |
| Assistant AI | LFM3 1.7B (1.7 GB) | Qwen 3.5 4B (4 GB, smarter, thinks and uses tools, slower) |
| AI memory cap | 4.5 GB | 6 GB |
| Signing (DocuSeal) | off (turn on in Settings) | on |
| GPS state map for trip import | downloaded when you ask | downloaded at setup |
| Nightly backups kept on the card | 7 | 14 |
| Space used after setup, about | 9 GB, 15 GB with the AI | 22 GB with the AI |
| Docassemble | off | off |

The Pi has 8 GB of memory in both editions, so a bigger card does not make it think faster. The Full
edition's assistant answers better but slower (a few words a second), and Docassemble stays off by
default because it needs about 2 GB of memory. The extra room is for your documents and backups.

## Keeping the Pi running smoothly (1.9)

- **Memory caps.** Each container has a memory cap (Paperless 2.5 GB, its broker 256 MB,
  Docassemble 2 GB, DocuSeal 768 MB), the local AI is capped at 4.5 GB and unloads after 10 idle
  minutes, and the panel and the nightly backup have small caps too. A big OCR job slows down
  instead of freezing the Pi. `taxsuite doctor` shows whether the caps are on. If it says
  "Memory caps (containers): off", run `taxsuite memory-fix` and restart the Pi. That command
  keeps a backup of the Pi's boot settings before it adds `cgroup_enable=memory`.
- **Nightly USB backup (restic).** Plug in a USB drive and run `taxsuite restic-setup` once. It
  shows a password: **write it down or save it in KeePassXC**, because the USB backup cannot be
  opened without it. Leave the drive plugged in. Each night the backup saves only what changed,
  encrypted, and keeps the last 7 days, 4 weeks and 12 months. With it on, the SD card keeps only
  its newest 2 backup files, so the card no longer fills up. `taxsuite restic-list` lists the
  backups, and `taxsuite restic-restore ID` copies one into `~/TaxSuite-Restore/` without touching
  your current files. The Backups page shows the status.
- **Phone alerts (ntfy).** In Settings, under Phone alerts, tick Send phone alerts and press Save.
  Install the free ntfy app on your phone and subscribe to the topic shown. You get an alert when a
  backup fails, when a due date is 14 or 3 days away (and on the day), and once a day when receipts
  or amounts wait for you. Alerts never hold amounts, names, document titles or file paths. They pass
  through the ntfy server (ntfy.sh by default). This is the only thing the suite sends out of your
  home, and it is off until you turn it on.

## IFTA from receipts and trip files (1.9)

- **State field.** Paperless gets a **State** field (press Set up Paperless document types in
  Settings once after upgrading). When a truck fuel or toll receipt sorts itself, the state is read
  from the receipt's address and filled in.
- **Fuel from your receipts.** For truck fuel receipts the state, gallons (litres are turned into
  gallons) and cost wait at the top of the IFTA / IRP page. Check them against the paper, fix
  anything, and press **Add to fuel log**. Nothing is counted before you do.
- **Import trip miles.** On the IFTA / IRP page, choose a CSV from a trip app or ELD that lists
  miles per state (columns for date, state and miles or km), or a GPX track from a GPS app. GPS
  files need the free U.S. state map from the Census Bureau once (press **Get the state map**, or
  run `taxsuite trip-maps`, about 1 MB). The miles are shown for you to check against your
  odometer before **Add these miles**. Miles in Canada or Mexico are not on that map: they are
  shown apart for you to add by hand. Gaps in a GPS track longer than 100 miles are not counted.

## Optional extras

- **1099-B**: brokerage totals (proceeds, cost basis, wash sales) are read like the other forms.
  Section totals (short-term, long-term) are added together, with a note to check them.
- **Docassemble**: off by default to save about 2 GB of memory. Turn it on in Settings, press
  Start everything, then run `taxsuite docassemble-install` to add the same checklist questions
  as a Docassemble interview.
- **Hermes by hand**: `taxsuite hermes-setup` installs only Hermes Agent and its settings.
  An existing Hermes config is backed up first.
- **Pi buttons**: Settings has Restart the local AI, Restart Docker, Restart the Pi and Shut down.
  They use a small helper that can do only those things.

## Commands

| Command | What it does |
|---|---|
| `taxsuite setup` | First-time setup. Safe to run again: it only adds what is missing. |
| `taxsuite update` | Downloads, builds and installs the newest version from GitHub |
| `taxsuite edition [light\|full]` | Shows or switches the edition (models, memory caps, signing) |
| `taxsuite preparer-packet 2026` | One ZIP of the year's papers for a tax preparer (`--usb` to copy it) |
| `taxsuite open` | Opens the panel in its own window (the desktop icon does this) |
| `taxsuite doctor` | Checks every part and saves a report that is safe to share |
| `taxsuite demo` | A separate panel with made-up papers on port 8801 |
| `taxsuite status` | Shows the containers, Ollama and free disk space |
| `taxsuite start` / `taxsuite stop` | Starts or stops the containers |
| `taxsuite logins` | Shows the generated logins |
| `taxsuite new-year 2027` | Makes the folders for a tax year |
| `taxsuite sync` | Copies filed documents from Paperless into TaxVault |
| `taxsuite read-numbers` | Reads W-2/1099 amounts into the review queue |
| `taxsuite summary 2025` | Makes the year's summary page and PDF |
| `taxsuite ifta-report 2025` | Saves the IFTA quarters and IRP miles as CSV files |
| `taxsuite backup [folder]` | Makes one backup file and checks it |
| `taxsuite backup-usb [drive]` | Makes a backup and an encrypted copy on a USB drive |
| `taxsuite restic-setup [drive]` | Sets up nightly encrypted backups on a USB drive (only changes saved) |
| `taxsuite restic-list` / `restic-restore ID` | Lists the USB backups / copies one into ~/TaxSuite-Restore |
| `taxsuite memory-fix` | Turns on the memory caps that keep the Pi from freezing |
| `taxsuite trip-maps` | Downloads the state map for importing GPS trips |
| `taxsuite alert-test` | Sends a test phone alert |
| `taxsuite printer-test` | Prints a test page (ink, gray scale, alignment lines) |
| `taxsuite assistant-setup` | Installs Ollama, both models, Hermes and the Desktop icon |
| `taxsuite hermes-setup` | Installs only Hermes and points it at the local AI |
| `taxsuite docassemble-install` | Puts the checklist interview into Docassemble |
| `taxsuite https-setup [--off]` | Turns HTTPS for the panel on or off |
| `taxsuite reset-panel-password` | Makes a new Control Panel password |

## Building the packages

```
./build.sh                                  # writes dist/*.deb and dist/SHA256SUMS
python3 -m unittest discover -s tests       # runs the tests
```

## Not done yet

Testing on a real Pi with real documents.

## License

Copyright (C) 2026 Sweitz1 and the Tax Suite contributors.

The Tax Suite is free software under the **GNU General Public License, version 3 or later**
(GPL-3.0-or-later): you may use, share and change it, and changed versions you share must stay under
the same license. It comes with **no warranty**. It keeps records; it does not give tax advice. See
[LICENSE](LICENSE). Paperless-ngx, Docassemble, DocuSeal, Ollama, Hermes and the AI models are separate
programs with their own licenses, downloaded by the install.
