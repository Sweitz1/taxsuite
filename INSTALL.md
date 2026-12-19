# Tax Suite: installation

> **Records only. Not tax, legal or financial advice. No warranty.** Check everything with a
> qualified tax professional before you file.

For a Raspberry Pi 5 (8 GB) with Raspberry Pi OS 64-bit. Version 1.11. You need: the Pi, a 64 GB
(Light) or 128 GB (Full) microSD card, a screen, keyboard and mouse, and internet for the install.
Nothing has been tested on a real Pi yet, so expect a few bumps and send the check report at the end.

## Steps

Do these one at a time in the Terminal. Type or paste one line, press Enter, and wait
for it to finish before the next.

**0. Prepare the SD card** (on any Windows, Mac or Linux computer).

1. Install **Raspberry Pi Imager** from raspberrypi.com/software and open it.
2. Device: **Raspberry Pi 5**. Operating system: **Raspberry Pi OS (64-bit)** (the one with the
   desktop). Storage: your SD card: 64 GB for the Light edition, 128 GB for the Full edition
   (see "Light or Full" at the end). A card marked A2 is faster.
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

Then save the report and send it:

```
taxsuite doctor
```

It saves `taxsuite-check.txt` in your home folder. It has no passwords or tax data. Open it,
copy everything and paste it in the chat.

## After it works (each is optional)

**Memory caps.** If the doctor report says "Memory caps (containers): off":

```
taxsuite memory-fix
```

Restart the Pi when it says so.

**Printer and scanner.** Turn the Canon on (same Wi-Fi or Ethernet). In the Control Panel open
Settings > Printer and scanner, press Look for scanners, pick the scanner (the one starting with
"eSCL") and the printer, press Save. Then under Printer care press Print a test page.

**Nightly USB backup.** Plug in a USB drive and leave it in:

```
taxsuite restic-setup
```

Write the password it shows on paper or save it in KeePassXC.

**Phone alerts.** Settings > Phone alerts: tick Send phone alerts, press Save, install the free
ntfy app on your phone and subscribe to the topic shown.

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
