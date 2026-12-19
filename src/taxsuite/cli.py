"""The `taxsuite` command."""

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import __version__, backup, tls, config, docassemble, ifta, extract, hermes, paperless, stack, summary, vault


def say(text: str = "") -> None:
    print(text, flush=True)


def step(n: int, total: int, text: str) -> None:
    say(f"\n[{n}/{total}] {text}")


def yes(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def tuning_action(settings: dict | None = None) -> str:
    s = settings or config.load_settings()
    return "ollama-tuning-full" if s.get("edition") == "full" else "ollama-tuning"


def choose_edition(args, settings: dict) -> dict:
    """Light or Full. Asked once at the first setup; the card size gives the suggestion."""
    wanted = getattr(args, "edition", None)
    if not wanted and config.SETTINGS_FILE.exists() and "edition" in json.loads(config.SETTINGS_FILE.read_text()):
        return settings  # already chosen; change it later with  taxsuite edition
    if not wanted:
        size = config.card_size_gb()
        suggested = config.suggested_edition(size)
        say(f"This card holds {size:.0f} GB. Which edition?")
        for n, (name, e) in enumerate(config.EDITIONS.items(), start=1):
            mark = "  (suggested)" if name == suggested else ""
            say(f"  {n}. {e['label']}{mark}")
            say(f"     {e['about']}")
        try:
            answer = input(f"Type 1 or 2 and press Enter [{1 if suggested == 'light' else 2}]: ").strip()
        except EOFError:
            answer = ""
        wanted = {"1": "light", "2": "full"}.get(answer, suggested)
    settings = config.apply_edition(settings, wanted)
    say(f"Edition: {wanted}. You can switch later with  taxsuite edition light  or  taxsuite edition full")
    return settings


def cmd_edition(args) -> int:
    settings = config.load_settings()
    if not args.name:
        e = settings.get("edition", "light")
        say(f"Edition: {e}. {config.EDITIONS[e]['about']}")
        return 0
    settings = config.apply_edition(settings, args.name)
    config.save_settings(settings)
    say(f"Switched to the {args.name} edition. {config.EDITIONS[args.name]['about']}")
    if hermes.installed():
        hermes.write_config(settings)
    if shutil.which("ollama"):
        subprocess.run(["sudo", "/usr/lib/taxsuite/taxsuite-helper", tuning_action(settings)])
        for model in dict.fromkeys([settings["ollama_model"], settings["assistant_model"]]):
            say(f"Downloading {model} (if it is not here yet)...")
            subprocess.run(["ollama", "pull", model])
    if args.name == "full":
        _get_trip_map()
    say("Applying it to the containers...")
    stack.up()
    return 0


def _get_trip_map() -> None:
    from . import trips
    if trips.have_map():
        return
    try:
        trips.download_map()
        say("The GPS state map for trip imports is ready.")
    except (OSError, ValueError) as exc:
        say(f"Could not get the GPS state map now ({exc}). The IFTA page has a button for it.")


def cmd_setup(args) -> int:
    """First-time setup. Safe to run again: it only adds what is missing."""
    total = 6
    user = getpass.getuser()
    if os.geteuid() == 0:
        say("Run this as your normal user, without sudo:  taxsuite setup")
        return 1

    step(1, total, "Checking Docker")
    if not shutil.which("docker"):
        say("Docker is not installed. Install the taxsuite-stack package first.")
        return 1
    if not config.user_in_docker_group():
        say(f"Your user '{user}' is not allowed to use Docker yet. Adding it now (asks for your password).")
        if subprocess.run(["sudo", "usermod", "-aG", "docker", user]).returncode != 0:
            return 1
        say("Done. Now restart the Pi (or log out and back in), then run  taxsuite setup  again.")
        return 0
    say("OK")

    step(2, total, "Choosing the edition, creating settings, logins and TaxVault folders")
    settings = choose_edition(args, config.load_settings())
    config.save_settings(settings)
    created = config.ensure_secrets()
    docassemble.ensure_api_key()
    this_year = vault.current_tax_year()
    for y in vault.recent_years():  # this year and the 7 before it
        vault.init_year(y)
    stack.ensure_data_dirs(settings)
    say(f"TaxVault: {config.vault_path(settings)}  (years {this_year - vault.YEARS_BACK} to {this_year})")
    say("New logins created for: " + (", ".join(created) if created else "none (kept the existing ones)"))

    step(3, total, "Downloading and starting the containers (the first time takes 10 to 30 minutes)")
    if stack.pull() != 0 or stack.up() != 0:
        say("Docker reported an error above. Copy the last 20 lines and ask for help.")
        return 1

    step(4, total, "Waiting for Paperless to finish starting")
    if not paperless.wait_ready(900, on_wait=lambda: say("  still starting...")):
        say("Paperless did not answer within 15 minutes. Run  taxsuite status  and ask for help.")
        return 1
    result = paperless.bootstrap()
    say(f"OK. Added {len(result['document_types'])} document types and the Tax Year field.")

    step(5, total, "Starting the Control Panel (asks for your password)")
    if subprocess.run(["id", "-nG", user], capture_output=True, text=True).stdout.split().count("taxsuite-admin") == 0:
        subprocess.run(["sudo", "usermod", "-aG", "taxsuite-admin", user])  # for the power buttons
    unit = f"taxsuite-panel@{user}.service"
    if subprocess.run(["sudo", "systemctl", "enable", "--now", unit]).returncode != 0:
        say(f"Could not start {unit}.")
        return 1
    timer = f"taxsuite-backup@{user}.timer"
    if subprocess.run(["sudo", "systemctl", "enable", "--now", timer]).returncode == 0:
        say(f"Nightly backups at 2:30 AM are on (the newest {backup.keep_auto(settings)} are kept).")
    desktop = Path.home() / "Desktop"
    if desktop.is_dir() and not (desktop / "taxsuite.desktop").exists():
        shutil.copy("/usr/share/applications/taxsuite.desktop", desktop / "taxsuite.desktop")
        (desktop / "taxsuite.desktop").chmod(0o755)
    say("OK")

    step(6, total, "Checking the local AI")
    ai = stack.ollama_status(settings)
    if ai["has_model"]:
        say(f"OK, {settings['ollama_model']} is ready.")
    elif settings.get("edition") == "full":
        say("The Full edition uses the AI assistant. When you are ready (it downloads about 6 GB), run:")
        say("  taxsuite assistant-setup")
    else:
        say("Not set up yet. That is optional for now. When you want it, run:  taxsuite assistant-setup")
    if settings.get("edition") == "full":
        _get_trip_map()

    say("\nAll done.")
    say(f"Open the Control Panel:  http://localhost:{settings['panel_port']}")
    say("See your logins with:    taxsuite logins")
    return 0


def cmd_status(args) -> int:
    rows = stack.status()
    if not rows:
        say("No containers found. Run:  taxsuite start")
    for r in rows:
        say(f"{r['service']:<12} {r['status'] or r['state']}")
    ai = stack.ollama_status()
    say(f"{'ollama':<12} " + ("running, models: " + ", ".join(ai["models"]) if ai["running"] else "not running"))
    say(f"{'disk free':<12} {stack.disk_free_gb(str(Path.home()))} GB")
    return 0


def cmd_logins(args) -> int:
    if not config.LOGINS_FILE.exists():
        say("No logins file. Run  taxsuite setup  first, or  taxsuite reset-panel-password.")
        return 1
    say(config.LOGINS_FILE.read_text())
    return 0


def install_ollama(ask: bool = True) -> bool:
    if shutil.which("ollama"):
        return True
    cache = Path.home() / ".cache" / "taxsuite"
    cache.mkdir(parents=True, exist_ok=True)
    script = cache / "ollama-install.sh"
    say("Downloading Ollama's official install script to a file first.")
    urllib.request.urlretrieve("https://ollama.com/install.sh", script)
    say(f"Saved {script} ({script.stat().st_size} bytes). You can read it with:  less {script}")
    if ask and not yes("Run it now? It installs Ollama as a system service and asks for your password."):
        return False
    return subprocess.run(["sh", str(script)]).returncode == 0


def cmd_assistant_setup(args) -> int:
    """Everything for the AI assistant in one go: Ollama, models, Hermes, its settings and an icon."""
    settings = config.load_settings()
    fast, thinker = settings["ollama_model"], settings["assistant_model"]
    sizes = {m: hermes.MODELS.get(m, {}).get("size_gb", 2) for m in (fast, thinker)}
    free = stack.disk_free_gb(str(Path.home()))
    say("This sets up the AI assistant on this computer. It downloads:")
    if not shutil.which("ollama"):
        say("  - Ollama, the program that runs the AI (from ollama.com)")
    say(f"  - {fast} for sorting receipts (about {sizes[fast]} GB)")
    if thinker != fast:
        say(f"  - {thinker}, a model that thinks before answering, for the assistant (about {sizes[thinker]} GB)")
    if not hermes.installed():
        say("  - Hermes Agent and Hermes Desktop (from hermes-agent.nousresearch.com)")
    say("Everything runs on this computer. The assistant gets no terminal, web or file tools.")
    if free < sum(sizes.values()) + 4:
        say(f"Only {free} GB of disk is free. Free up some space first.")
        return 1
    if not args.yes and not yes("Go ahead?"):
        return 0
    total = 5

    step(1, total, "Ollama")
    if not install_ollama(ask=False):
        say("Ollama did not install. Copy the last lines above and ask for help.")
        return 1
    subprocess.run(["sudo", "/usr/lib/taxsuite/taxsuite-helper", tuning_action()])

    step(2, total, "Downloading the AI models (this is the slow part)")
    for model in dict.fromkeys([fast, thinker]):
        if subprocess.run(["ollama", "pull", model]).returncode != 0:
            say(f"Could not download {model}.")
            return 1

    step(3, total, "Hermes Agent")
    if not hermes.installed():
        script = hermes.download_installer()
        say(f"Saved the Hermes install script as {script}. Running it now.")
        if hermes.run_installer(script) != 0:
            say("Hermes did not install. Copy the last lines above and ask for help.")
            return 1

    step(4, total, "Hermes settings")
    backup_file = hermes.write_config(settings)
    if backup_file:
        say(f"Saved your old Hermes settings as {backup_file}")
    say(f"Hermes uses {thinker} on this computer and shows its thinking.")

    step(5, total, "Desktop icon")
    for path in hermes.add_desktop_icons():
        say(f"Made {path}")

    say("\nAll done. Open 'Tax Suite Assistant' from the Desktop or the menu.")
    say("The first time, Hermes builds its desktop app, which can take 10 to 30 minutes on a Pi.")
    say("You can also chat in the Terminal with:  hermes")
    return 0


def cmd_ai_setup(args) -> int:
    settings = config.load_settings()
    if not shutil.which("ollama"):
        cache = Path.home() / ".cache" / "taxsuite"
        cache.mkdir(parents=True, exist_ok=True)
        script = cache / "ollama-install.sh"
        say("Ollama is not installed. Downloading its official install script to a file first.")
        urllib.request.urlretrieve("https://ollama.com/install.sh", script)
        say(f"Saved {script} ({script.stat().st_size} bytes). You can read it with:  less {script}")
        if not yes("Run it now? It installs Ollama as a system service and asks for your password."):
            return 0
        if subprocess.run(["sh", str(script)]).returncode != 0:
            return 1
    say("Tuning Ollama for an 8 GB Pi (one model at a time, smaller memory use)...")
    subprocess.run(["sudo", "/usr/lib/taxsuite/taxsuite-helper", tuning_action()])
    model = settings["ollama_model"]
    say(f"Downloading the {model} model (about 1.3 GB)...")
    return subprocess.run(["ollama", "pull", model]).returncode


def cmd_hermes_setup(args) -> int:
    settings = config.load_settings()
    if not stack.ollama_status(settings)["has_model"]:
        say("Set up the local AI first:  taxsuite ai-setup")
        return 1
    if not hermes.installed():
        say("Hermes is not installed. Downloading its official install script to a file first.")
        script = hermes.download_installer()
        say(f"Saved {script} ({script.stat().st_size} bytes). You can read it with:  less {script}")
        if not yes("Run it now? It installs Hermes in your home folder."):
            return 0
        if hermes.run_installer(script) != 0:
            return 1
    backup_file = hermes.write_config(settings)
    if backup_file:
        say(f"Saved your old Hermes settings as {backup_file}")
    say(f"Hermes now uses {settings['ollama_model']} on this Pi, with no terminal, web or file tools.")
    say("Start it with:  hermes     (open a new Terminal window first if 'hermes' is not found)")
    return 0


def cmd_docassemble_install(args) -> int:
    try:
        url = docassemble.install()
    except RuntimeError as exc:
        say(str(exc))
        say(f"The file is also saved as {config.DATA_DIR / docassemble.FILENAME} for uploading by hand.")
        return 1
    say(f"Installed. Open:  {url}")
    return 0


def cmd_open(args) -> int:
    """The desktop icon runs this: the panel in its own window, without browser bars."""
    s = config.load_settings()
    url = f"{'https' if tls.enabled() else 'http'}://localhost:{s['panel_port']}/"
    for name in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge"):
        exe = shutil.which(name)
        if exe:
            profile = config.CONFIG_DIR / "app-window"
            profile.mkdir(parents=True, exist_ok=True)
            subprocess.Popen([exe, f"--app={url}", "--class=TaxSuite", f"--user-data-dir={profile}",
                              "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return 0
    return subprocess.call(["xdg-open", url])


def cmd_packet(args) -> int:
    from . import preparer
    say("Making the packet. This can take a few minutes...")
    r = preparer.build(args.year)
    say(f"Made {r['file']} ({r['size_mb']} MB): {r['documents']} documents, {r['in_pdf']} in the PDF, "
        f"{r['spreadsheets']} spreadsheets.")
    for rel, why in r["skipped"].items():
        say(f"  Only in the ZIP: {rel} ({why})")
    for note in r["notes"]:
        say("  Note: " + note)
    if args.usb:
        say("Copied to " + preparer.copy_to_usb(r["file"], args.usb))
    return 0


def cmd_doctor(args) -> int:
    from . import doctor
    text, fails = doctor.report()
    say(text)
    path = doctor.save(text)
    say("")
    say(f"Saved to {path}. Open that file, copy everything and paste it in the chat.")
    return 1 if fails else 0


def cmd_memory_fix(args) -> int:
    """Turn on the memory caps: the kernel's memory controller, and the local AI's cap."""
    from . import doctor
    changed = False
    try:
        has_memory = "memory" in doctor.CGROUP_CONTROLLERS.read_text().split()
    except OSError:
        has_memory = False
    if has_memory:
        say("Container memory caps: already on.")
    else:
        say("Turning on container memory caps in the Pi's boot settings (a backup copy is kept)...")
        if subprocess.run(["sudo", "/usr/lib/taxsuite/taxsuite-helper", "memory-cgroup"]).returncode != 0:
            return 1
        changed = True
    if shutil.which("ollama"):
        say("Setting the local AI's memory cap...")
        subprocess.run(["sudo", "/usr/lib/taxsuite/taxsuite-helper", tuning_action()])
    config.write_stack_env(config.load_settings())
    if changed:
        say("")
        say("Done. Restart the Pi (Settings > Pi > Restart, or  sudo reboot ), then run  taxsuite doctor  again.")
    else:
        say("Applying the caps to the containers...")
        stack.up()
        say("Done.")
    return 0


def cmd_restic_setup(args) -> int:
    from . import restic
    if not restic.installed():
        say("restic is not installed. Run:  sudo apt install restic")
        return 1
    drives = backup.usb_drives()
    dest = args.drive or (drives[0] if len(drives) == 1 else None)
    if not dest:
        say("Plug in one USB drive, or name it:  taxsuite restic-setup /media/<you>/<drive>")
        say("Drives found: " + (", ".join(drives) or "none"))
        return 1
    try:
        made = restic.setup(dest)
    except restic.ResticError as exc:
        say(str(exc))
        return 1
    say(("Made" if made["created"] else "Found") + f" the encrypted USB backup in {made['repo']}")
    if made["new_password"]:
        say("")
        say("Its password (also in  taxsuite logins ). Write it on paper or save it in KeePassXC NOW.")
        say("Without it the USB backup cannot be opened, for example if the SD card dies:")
        say("")
        say("    " + restic.password())
        say("")
    say("Leave the drive plugged in. The first USB backup runs tonight at 2:30 AM.")
    say("To make one now:  taxsuite backup --auto")
    return 0


def cmd_restic_list(args) -> int:
    from . import restic
    try:
        snaps = restic.snapshots()
    except restic.ResticError as exc:
        say(str(exc))
        return 1
    if not snaps:
        say("No snapshots to show. Is the USB drive plugged in, and was  taxsuite restic-setup  run?")
        return 1
    for s in snaps:
        say(f"{s['id']}  {s['when']}  {s['tags']}")
    return 0


def cmd_restic_restore(args) -> int:
    from . import restic
    try:
        dest = restic.restore(args.snapshot)
    except (restic.ResticError, FileExistsError) as exc:
        say(str(exc))
        return 1
    say(f"Copied into {dest}. Your current files were not touched.")
    return 0


def cmd_trip_maps(args) -> int:
    from . import trips
    say("Downloading the U.S. state map from the Census Bureau (about 1 MB)...")
    try:
        say("Saved " + trips.download_map())
    except (OSError, ValueError) as exc:
        say(f"Could not get it: {exc}")
        return 1
    return 0


def cmd_alert_test(args) -> int:
    from . import notify
    s = config.load_settings()
    if not s.get("ntfy_topic"):
        say("Turn on phone alerts in Settings first.")
        return 1
    ok = notify.send("Tax Suite test", "Phone alerts work.", 3, "white_check_mark", s, force=True)
    say("Sent. Check the ntfy app on your phone." if ok else "Could not send. Is the Pi online?")
    return 0 if ok else 1


UPDATE_URL = "https://github.com/Sweitz1/taxsuite/archive/refs/heads/main.zip"


def cmd_update(args) -> int:
    """Download the newest Tax Suite from GitHub, build both packages and install them."""
    import re
    import zipfile
    work = Path.home() / "taxsuite-update"
    work.mkdir(exist_ok=True)
    archive = work / "taxsuite.zip"
    say("Downloading the newest Tax Suite from GitHub...")
    urllib.request.urlretrieve(UPDATE_URL, archive)
    src = work / "taxsuite-main"
    if src.exists():
        shutil.rmtree(src)  # only the build folder this command made last time
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    match = re.search(r'__version__ = "([^"]+)"', (src / "src/taxsuite/__init__.py").read_text())
    new = match.group(1) if match else "?"
    say(f"Installed: {__version__}. Newest: {new}.")
    if new == __version__ and not args.force:
        say("You already have the newest version.")
        return 0
    say("Building the packages...")
    if subprocess.run(["bash", "build.sh"], cwd=src).returncode != 0:
        say("The build failed. Copy the last lines above and ask for help.")
        return 1
    debs = [f"./taxsuite-stack_{new}_all.deb", f"./taxsuite_{new}_all.deb"]
    say("Installing (asks for your password)...")
    if subprocess.run(["sudo", "apt", "install", "-y", *debs], cwd=src / "dist").returncode != 0:
        say("apt reported an error above. Copy the last lines and ask for help.")
        return 1
    say(f"Done. You now have version {new}. Reload the Control Panel page.")
    return 0


def cmd_firewall(args) -> int:
    """Let other devices on the home network reach the panel, and nobody else."""
    if not shutil.which("ufw"):
        say("ufw is not installed; nothing to do.")
        return 0
    port = str(config.load_settings()["panel_port"])
    for net in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"):
        subprocess.run(["sudo", "ufw", "allow", "from", net, "to", "any", "port", port, "proto", "tcp"])
    say("Done. Note: Docker opens ports 8000, 8080 and 3000 itself. Keep router port forwarding off.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="taxsuite", description="Personal tax document suite")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("setup", help="first-time setup (safe to run again)")
    p.add_argument("--edition", choices=list(config.EDITIONS), help="light (64 GB card) or full (128 GB card)")
    p.set_defaults(func=cmd_setup)
    p = sub.add_parser("edition", help="show or switch the edition: light (64 GB card) or full (128 GB card)")
    p.add_argument("name", nargs="?", choices=list(config.EDITIONS))
    p.set_defaults(func=cmd_edition)
    sub.add_parser("status", help="show what is running").set_defaults(func=cmd_status)
    sub.add_parser("start", help="start the containers").set_defaults(func=lambda a: stack.up())
    sub.add_parser("stop", help="stop the containers").set_defaults(func=lambda a: stack.down())
    sub.add_parser("logins", help="show the generated logins").set_defaults(func=cmd_logins)
    sub.add_parser("ai-setup", help="install Ollama and the AI model").set_defaults(func=cmd_ai_setup)
    sub.add_parser("hermes-setup", help="install Hermes and point it at the local AI").set_defaults(
        func=cmd_hermes_setup)
    p = sub.add_parser("assistant-setup", help="one step: Ollama, AI models, Hermes and Hermes Desktop")
    p.add_argument("--yes", action="store_true", help="do not ask before starting")
    p.set_defaults(func=cmd_assistant_setup)
    sub.add_parser("docassemble-install", help="put the checklist interview into Docassemble").set_defaults(
        func=cmd_docassemble_install)
    sub.add_parser("firewall", help="allow the panel on the home network").set_defaults(func=cmd_firewall)
    sub.add_parser("open", help="open the Control Panel in its own app window").set_defaults(func=cmd_open)
    p = sub.add_parser("preparer-packet", help="make one ZIP of the year's papers for a tax preparer")
    p.add_argument("year", type=int)
    p.add_argument("--usb", default="", help="also copy it to this USB drive folder, e.g. /media/me/USB")
    p.set_defaults(func=cmd_packet)
    p = sub.add_parser("doctor", help="check every part and print a report that is safe to share")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("update", help="download, build and install the newest version from GitHub")
    p.add_argument("--force", action="store_true", help="reinstall even if the version is the same")
    p.set_defaults(func=cmd_update)
    sub.add_parser("memory-fix", help="turn on the memory caps that keep the Pi from freezing").set_defaults(
        func=cmd_memory_fix)
    p = sub.add_parser("restic-setup", help="set up nightly encrypted backups on a USB drive")
    p.add_argument("drive", nargs="?", help="the drive's folder, e.g. /media/you/USB")
    p.set_defaults(func=cmd_restic_setup)
    sub.add_parser("restic-list", help="list the backups on the USB drive").set_defaults(func=cmd_restic_list)
    p = sub.add_parser("restic-restore", help="copy one USB backup into ~/TaxSuite-Restore")
    p.add_argument("snapshot", help="its ID from  taxsuite restic-list, or latest")
    p.set_defaults(func=cmd_restic_restore)
    sub.add_parser("trip-maps", help="download the state map used to import GPS trips").set_defaults(
        func=cmd_trip_maps)
    sub.add_parser("printer-test", help="print a test page (ink, gray scale, alignment lines)").set_defaults(
        func=lambda a: say(__import__("taxsuite.devices", fromlist=["x"]).print_test_page(
            config.load_settings().get("printer", ""))) or 0)
    sub.add_parser("alert-test", help="send a test phone alert").set_defaults(func=cmd_alert_test)
    p = sub.add_parser("demo", help="open a separate panel with made-up sample papers (port 8801)")
    p.add_argument("--lan", action="store_true", help="let phones and other computers at home open it")
    p.add_argument("--reset", action="store_true", help="start over with fresh sample data")
    p.set_defaults(func=lambda a: __import__("taxsuite.demo", fromlist=["run"]).run(
        (["--lan"] if a.lan else []) + (["--reset"] if a.reset else [])))

    p = sub.add_parser("new-year", help="create the folders for a tax year")
    p.add_argument("year", type=int)
    p.set_defaults(func=lambda a: say(str(vault.init_year(a.year))) or 0)

    sub.add_parser("sync", help="copy filed documents from Paperless into TaxVault").set_defaults(
        func=lambda a: say(str(vault.sync_from_paperless())) or 0)

    sub.add_parser("read-numbers", help="read W-2/1099 amounts into the review queue").set_defaults(
        func=lambda a: say(str({k: v for k, v in extract.read_from_paperless().items()})) or 0)

    p = sub.add_parser("summary", help="make the year's summary packet (HTML and PDF)")
    p.add_argument("year", type=int)
    p.set_defaults(func=lambda a: say(str(summary.make_packet(a.year))) or 0)

    p = sub.add_parser("ifta-report", help="save the year's IFTA quarters and IRP miles as CSV files")
    p.add_argument("year", type=int)
    p.add_argument("--truck", default="")
    p.set_defaults(func=lambda a: say("\n".join(ifta.save_reports(a.year, a.truck)) or "Nothing to save yet.") or 0)

    p = sub.add_parser("backup", help="make a backup file")
    p.add_argument("dest", nargs="?", help="folder to write it to (default ~/TaxSuite-Backups)")
    p.add_argument("--auto", action="store_true", help="the nightly backup (keeps the newest 7 automatic ones, 2 with a USB backup)")

    def do_backup(a):
        if a.auto:
            status = backup.auto_backup()
            say(str(status))
            return 0 if status["ok"] else 1
        say(str(backup.create(a.dest)))
        return 0
    p.set_defaults(func=do_backup)

    def https(a):
        user = getpass.getuser()
        if a.off:
            tls.disable()
            say("HTTPS is off. Restarting the panel...")
        else:
            if not shutil.which("openssl"):
                say("openssl is not installed.")
                return 1
            fp = tls.create()
            say("Made a certificate for this computer. When the browser warns, check that it shows this")
            say("SHA-256 fingerprint, then accept it once:")
            say("  " + fp)
            say(f"The panel is now at https://localhost:{config.load_settings()['panel_port']}  (note the s)")
        return subprocess.run(["sudo", "systemctl", "restart", f"taxsuite-panel@{user}.service"]).returncode
    p = sub.add_parser("https-setup", help="turn on HTTPS for the panel on the home network")
    p.add_argument("--off", action="store_true", help="go back to plain HTTP")
    p.set_defaults(func=https)

    def usb(a):
        drives = backup.usb_drives()
        dest = a.drive or (drives[0] if len(drives) == 1 else None)
        if not dest:
            say("Plug in one USB drive, or name it:  taxsuite backup-usb /media/<you>/<drive>")
            say("Drives found: " + (", ".join(drives) or "none"))
            return 1
        say("Making the backup...")
        made = backup.create()
        say(f"Made {made['file']}. Now type a passphrase for the USB copy (twice).")
        say("Save the passphrase in KeePassXC. Without it the USB copy cannot be opened.")
        try:
            say("Encrypted copy saved: " + backup.encrypt_copy(made["file"], dest))
        except RuntimeError as exc:
            say(str(exc))
            return 1
        return 0
    p = sub.add_parser("backup-usb", help="make a backup and an encrypted copy on a USB drive")
    p.add_argument("drive", nargs="?", help="the drive's folder, e.g. /media/you/USB")
    p.set_defaults(func=usb)

    def reset(a):
        config.reset_panel_password()
        say("New panel password saved. See it with:  taxsuite logins")
        return 0
    sub.add_parser("reset-panel-password", help="make a new Control Panel password").set_defaults(func=reset)

    p = sub.add_parser("panel", help="run the Control Panel (systemd does this)")
    p.add_argument("--port", type=int)
    p.set_defaults(func=lambda a: __import__("taxsuite.panel", fromlist=["serve"]).serve(a.port) or 0)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except paperless.PaperlessError as exc:
        say(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
