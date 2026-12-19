"""Smaller encrypted backups to a USB drive with restic.

restic saves only what changed since the last backup, so a year of nightly backups
takes little more room than one. Everything in the backup is encrypted (AES-256).

  taxsuite restic-setup          once, with the USB drive plugged in
  (nightly at 2:30 AM)           a new snapshot, then old ones thinned out:
                                 the last 7 days, 4 weeks and 12 months are kept
  taxsuite restic-list           the snapshots on the drive
  taxsuite restic-restore ID     copies one snapshot into ~/TaxSuite-Restore/ (never over your files)

The password is made on this Pi and saved in ~/.config/taxsuite/restic-password and in
LOGINS.txt. Write it down or keep it in KeePassXC: without it the USB backup cannot be opened,
for example if the SD card dies.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import config

PASSWORD_FILE = config.CONFIG_DIR / "restic-password"
STATUS = config.DATA_DIR / "last-restic-backup.json"
REPO_NAME = "TaxSuite-restic"
KEEP = ["--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12"]


class ResticError(RuntimeError):
    pass


def installed() -> bool:
    return shutil.which("restic") is not None


def repo(settings: dict | None = None) -> str:
    return (settings or config.load_settings()).get("restic_repo", "")


def configured(settings: dict | None = None) -> bool:
    return bool(repo(settings)) and PASSWORD_FILE.exists()


def password() -> str:
    return PASSWORD_FILE.read_text().strip() if PASSWORD_FILE.exists() else ""


def _env() -> dict:
    env = dict(os.environ)
    env["RESTIC_PASSWORD_FILE"] = str(PASSWORD_FILE)
    env.pop("RESTIC_PASSWORD", None)
    return env


def _run(args: list[str], repo_path: str, timeout: int = 6 * 3600, runner=subprocess.run):
    if not installed():
        raise ResticError("restic is not installed. Run  sudo apt install restic")
    proc = runner(["restic", "--repo", repo_path, *args], capture_output=True, text=True,
                  env=_env(), timeout=timeout)
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise ResticError(lines[-1] if lines else f"restic {args[0]} failed")
    return proc.stdout


def drive_present(repo_path: str) -> bool:
    """The repository's drive is plugged in (its folder exists)."""
    return bool(repo_path) and Path(repo_path).is_dir()


def setup(drive: str, runner=subprocess.run) -> dict:
    """Create the encrypted repository on the drive. Safe to run again: an existing one is kept."""
    drive_path = Path(drive).expanduser()
    if not drive_path.is_dir():
        raise ResticError(f"{drive_path} is not a folder. Is the USB drive plugged in?")
    target = drive_path / REPO_NAME
    new_password = False
    if not PASSWORD_FILE.exists():
        config._private_write(PASSWORD_FILE, config._password(32) + "\n")
        new_password = True
    if (target / "config").exists():
        _run(["cat", "config"], str(target), timeout=300, runner=runner)  # proves the password opens it
        created = False
    else:
        target.mkdir(exist_ok=True)
        _run(["init"], str(target), timeout=300, runner=runner)
        created = True
    settings = config.load_settings()
    settings["restic_repo"] = str(target)
    config.save_settings(settings)
    config.write_logins_file(None)
    return {"repo": str(target), "created": created, "new_password": new_password}


def backup_paths(settings: dict | None = None) -> list[str]:
    settings = settings or config.load_settings()
    paths = [config.vault_path(settings), config.CONFIG_DIR, config.DATA_DIR / "paperless" / "export"]
    return [str(p) for p in paths if p.exists()]


def nightly(settings: dict | None = None, runner=subprocess.run) -> dict:
    """One snapshot, thin out old ones, and a quick check. Never raises; returns a status."""
    settings = settings or config.load_settings()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    target = repo(settings)
    status: dict = {"when": now, "repo": target}
    try:
        if not configured(settings):
            raise ResticError("not set up. Run  taxsuite restic-setup  with the USB drive plugged in")
        if not drive_present(target):
            raise ResticError("the USB drive is not plugged in")
        out = _run(["backup", "--json", "--tag", "nightly", *backup_paths(settings)], target, runner=runner)
        summary = {}
        for line in out.splitlines():
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("message_type") == "summary":
                summary = msg
        _run(["forget", "--prune", "--tag", "nightly", *KEEP], target, runner=runner)
        _run(["check"], target, timeout=3600, runner=runner)
        status.update({"ok": True, "snapshot": summary.get("snapshot_id", "")[:8],
                       "added_mb": round(summary.get("data_added", 0) / 1e6, 1),
                       "files": summary.get("total_files_processed", 0)})
    except (ResticError, OSError, subprocess.TimeoutExpired) as exc:
        status.update({"ok": False, "error": str(exc)})
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(status) + "\n")
    return status


def last_status() -> dict | None:
    try:
        return json.loads(STATUS.read_text())
    except (OSError, ValueError):
        return None


def snapshots(runner=subprocess.run) -> list[dict]:
    target = repo()
    if not configured() or not drive_present(target):
        return []
    rows = json.loads(_run(["snapshots", "--json"], target, timeout=600, runner=runner) or "[]")
    return [{"id": r.get("short_id") or r.get("id", "")[:8], "when": (r.get("time") or "")[:16].replace("T", " "),
             "tags": ", ".join(r.get("tags") or [])} for r in reversed(rows)]


def restore(snapshot_id: str, runner=subprocess.run) -> str:
    """Copy one snapshot into a new folder in ~/TaxSuite-Restore. Your current files are not touched."""
    if not snapshot_id.isalnum() and snapshot_id != "latest":
        raise ResticError("Give the snapshot ID from  taxsuite restic-list  (like 1a2b3c4d), or latest.")
    target = repo()
    if not drive_present(target):
        raise ResticError("Plug in the USB drive with the backup first.")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    dest = Path.home() / "TaxSuite-Restore" / f"{snapshot_id}_{stamp}"
    dest.mkdir(parents=True, exist_ok=False)
    _run(["restore", snapshot_id, "--target", str(dest)], target, runner=runner)
    return str(dest)
