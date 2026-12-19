"""taxsuite doctor: check every part and print one report that is safe to share.

The report has no passwords, keys, document names or amounts: only versions, states and paths.
"""

from __future__ import annotations

import datetime
import grp
import os
import platform
import pwd
import shutil
import socket
import subprocess
from pathlib import Path

from . import __version__, backup, config, devices, hermes, paperless, stack, tls

OK, WARN, FAIL, INFO = "OK  ", "WARN", "FAIL", "    "


def _run(*cmd: str, timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def _os_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return platform.system()


def _memory_gb() -> float:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1e6, 1)
    except OSError:
        pass
    return 0.0


def _groups() -> set[str]:
    user = pwd.getpwuid(os.getuid()).pw_name
    return {g.gr_name for g in grp.getgrall() if user in g.gr_mem}


def _listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def _meminfo(key: str) -> int:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


CGROUP_CONTROLLERS = Path("/sys/fs/cgroup/cgroup.controllers")
OLLAMA_DROPIN = Path("/etc/systemd/system/ollama.service.d/taxsuite.conf")


def memory_checks() -> list[tuple[str, str, str]]:
    """Swap, container memory caps (needs the memory cgroup) and the local AI's cap."""
    rows = []
    swap = round(_meminfo("SwapTotal") / 1e6, 1)
    rows.append((OK if swap >= 0.5 else WARN, "Swap", f"{swap} GB" if swap >= 0.5 else
                 f"{swap} GB (little or none). Raspberry Pi OS sets swap up by itself; if this stays, ask for help"))
    try:
        controllers = CGROUP_CONTROLLERS.read_text().split()
    except OSError:
        controllers = []
    rows.append((OK if "memory" in controllers else FAIL, "Memory caps (containers)",
                 "on" if "memory" in controllers else "off in the Pi's boot settings. Run  taxsuite memory-fix  then restart"))
    if shutil.which("ollama"):
        try:
            capped = "MemoryMax" in OLLAMA_DROPIN.read_text()
        except OSError:
            capped = False
        rows.append((OK if capped else WARN, "Memory cap (local AI)", "on" if capped else "off. Run  taxsuite memory-fix"))
    return rows


def checks() -> list[tuple[str, str, str]]:
    """(state, part, detail) rows."""
    rows: list[tuple[str, str, str]] = []
    add = lambda state, part, detail="": rows.append((state, part, detail))  # noqa: E731
    s = config.load_settings()
    user = pwd.getpwuid(os.getuid()).pw_name

    add(INFO, "Tax Suite", f"{__version__}, {s.get('edition', 'light')} edition")
    card = config.card_size_gb()
    if s.get("edition") == "full" and card < config.EDITIONS["full"]["min_card_gb"]:
        add(WARN, "Edition", f"Full edition on a {card:.0f} GB card. Run  taxsuite edition light")
    add(INFO, "System", f"{_os_name()}, {platform.machine()}, Python {platform.python_version()}")
    mem = _memory_gb()
    add(OK if mem >= 7 else WARN, "Memory", f"{mem} GB" + ("" if mem >= 7 else " (8 GB recommended)"))
    free = stack.disk_free_gb(str(Path.home()))
    add(OK if free > 8 else WARN if free > 3 else FAIL, "Free disk", f"{free} GB")
    for state, part, detail in memory_checks():
        add(state, part, detail)

    for cmd, why in (("docker", "containers"), ("tesseract", "OCR"), ("soffice", "summary PDF"),
                     ("gpg", "USB backups"), ("openssl", "HTTPS"), ("ufw", "firewall")):
        found = shutil.which(cmd)
        state = OK if found else (WARN if cmd == "ufw" else FAIL)
        add(state, f"Program: {cmd}", found or f"missing (needed for {why})")

    for mod, pkg in (("pypdf", "python3-pypdf"), ("img2pdf", "python3-img2pdf")):
        try:
            __import__(mod)
            add(OK, f"Library: {mod}", "installed")
        except ImportError:
            add(WARN, f"Library: {mod}", f"missing (preparer packet PDF). Run  sudo apt install {pkg}")

    code, out = _run(*stack.compose_cmd("version", "--short")) if shutil.which("docker") else (1, "no docker")
    add(OK if code == 0 else FAIL, "Docker Compose", out.splitlines()[0] if out else "")

    groups = _groups()
    add(OK if "docker" in groups else FAIL, "Group: docker",
        "yes" if "docker" in groups else "no. Run  taxsuite setup  then sign out and back in")
    add(OK if "taxsuite-admin" in groups else WARN, "Group: taxsuite-admin",
        "yes" if "taxsuite-admin" in groups else "no (the Pi buttons in Settings will not work)")

    if shutil.which("docker"):
        code, out = _run("docker", "info", "--format", "{{.ServerVersion}}")
        add(OK if code == 0 else FAIL, "Docker engine", out if code == 0 else
            "not reachable. Try  sudo systemctl start docker  or sign out and back in")

    add(OK if config.STACK_ENV.exists() else FAIL, "Setup done", "yes" if config.STACK_ENV.exists()
        else "no. Run  taxsuite setup")
    want = {"broker", "paperless"} | {p for p in ("docassemble", "docuseal") if s.get(p)}
    running = {r["service"]: r for r in stack.status()}
    for name in sorted(want):
        r = running.get(name)
        if not r:
            add(FAIL, f"Container: {name}", "not created. Run  taxsuite start")
        else:
            good = r["state"] == "running" and r["health"] in ("", "healthy")
            add(OK if good else WARN, f"Container: {name}", r["status"] or r["state"])
    answers = paperless.ready()
    add(OK if answers else FAIL, "Paperless answers", "yes" if answers else
        "no (it can take 5 minutes after starting)")

    ai = stack.ollama_status(s)
    if not ai["running"]:
        add(WARN, "Local AI (Ollama)", "not running. Run  taxsuite assistant-setup")
    else:
        for m in dict.fromkeys([s["ollama_model"], s["assistant_model"]]):
            add(OK if m in ai["models"] else WARN, f"AI model: {m}", "downloaded" if m in ai["models"]
                else "not downloaded")
    add(OK if hermes.installed() else INFO, "Hermes assistant", "installed" if hermes.installed() else "not installed")

    for unit in (f"taxsuite-panel@{user}.service", f"taxsuite-backup@{user}.timer"):
        code, out = _run("systemctl", "is-active", unit, timeout=10)
        add(OK if out == "active" else FAIL, f"Service: {unit.split('@')[0]}", (out.splitlines() or ["unknown"])[0][:70])
    port = int(s["panel_port"])
    add(OK if _listening(port) else FAIL, "Control Panel", f"port {port}, {'HTTPS' if tls.enabled() else 'HTTP'}"
        + ("" if _listening(port) else ", not answering"))
    add(OK if Path("/etc/sudoers.d/taxsuite").exists() else WARN, "Pi buttons helper",
        "installed" if Path("/etc/sudoers.d/taxsuite").exists() else "missing")

    if not devices.can_scan():
        add(WARN, "Scanner tools", "missing. Run  sudo apt install sane-utils sane-airscan ipp-usb")
    else:
        add(OK if s.get("scanner_device") else INFO, "Scanner", s.get("scanner_device") or "none picked (Settings > Printer and scanner)")
    if not devices.can_print():
        add(WARN, "Printer tools", "missing. Run  sudo apt install cups cups-browsed")
    elif s.get("printer"):
        here = s["printer"] in devices.printers()
        add(OK if here else WARN, "Printer", s["printer"] + ("" if here else " (not found now: is it on?)"))
    else:
        add(INFO, "Printer", "none picked (Settings > Printer and scanner)")

    vault = config.vault_path(s)
    inbox = vault / "00-Inbox"
    add(OK if inbox.is_dir() and os.access(inbox, os.W_OK) else FAIL, "Inbox folder",
        str(inbox) + ("" if inbox.is_dir() else " (missing)"))
    st = backup.auto_status()
    if st is None:
        add(WARN, "Nightly backup", "has not run yet")
    else:
        add(OK if st.get("ok") else FAIL, "Nightly backup", f"last {st['when'][:16]}"
            + ("" if st.get("ok") else ", failed"))
    from . import notify, restic
    if not restic.installed():
        add(INFO, "USB backup (restic)", "not installed (optional). Run  sudo apt install restic")
    elif not restic.configured(s):
        add(INFO, "USB backup (restic)", "not set up (optional). Run  taxsuite restic-setup")
    else:
        rs = restic.last_status()
        here = restic.drive_present(restic.repo(s))
        if rs is None:
            add(WARN if not here else INFO, "USB backup (restic)", "set up, none made yet"
                + ("" if here else ", drive not plugged in"))
        else:
            add(OK if rs.get("ok") and here else WARN, "USB backup (restic)", f"last {rs['when'][:16]}"
                + ("" if rs.get("ok") else ", failed") + ("" if here else ", drive not plugged in"))
    add(OK if notify.enabled(s) else INFO, "Phone alerts", "on" if notify.enabled(s) else "off (optional, Settings)")
    return rows


def report() -> tuple[str, int]:
    rows = checks()
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"Tax Suite self-check, {when}", ""]
    lines += [f"[{state}] {part:<28} {detail}" for state, part, detail in rows]
    fails = sum(1 for r in rows if r[0] == FAIL)
    warns = sum(1 for r in rows if r[0] == WARN)
    lines += ["", f"{fails} problem(s), {warns} warning(s). This report has no passwords or tax data."]
    return "\n".join(lines), fails


def save(text: str) -> Path:
    path = Path.home() / "taxsuite-check.txt"
    path.write_text(text + "\n")
    return path

