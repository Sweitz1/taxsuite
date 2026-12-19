"""Backups: one .tar.gz with TaxVault, the suite's settings and a Paperless export.

A backup is checked by reading it back after it is written. Old backups are never deleted.
"""

import datetime
import os
import tarfile
from pathlib import Path

from . import config, stack, vault


def paperless_export() -> bool:
    """Ask Paperless to export every document and its data into its export folder."""
    proc = stack.run("exec", "-T", "paperless", "document_exporter", "../export", capture=True, timeout=3600)
    return proc.returncode == 0


def create(dest_dir: str | None = None, include_paperless: bool = True) -> dict:
    settings = config.load_settings()
    dest = Path(dest_dir or settings["backup_dir"]).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    target = dest / f"taxsuite-backup_{stamp}.tar.gz"

    exported = paperless_export() if include_paperless else False
    sources = [
        (config.vault_path(settings), "TaxVault"),
        (config.CONFIG_DIR, "config"),
    ]
    if exported:
        sources.append((config.DATA_DIR / "paperless" / "export", "paperless-export"))

    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
        for path, name in sources:
            if path.exists():
                tar.add(path, arcname=name)

    with tarfile.open(target, "r:gz") as tar:  # reading it back proves it is complete
        count = sum(1 for m in tar if m.isfile())
    digest = vault._sha256(target)
    target.with_name(target.name + ".sha256").write_text(f"{digest}  {target.name}\n")
    return {"file": str(target), "files": count, "size_mb": round(target.stat().st_size / 1e6, 1),
            "paperless_export": exported}


def list_backups() -> list[dict]:
    dest = Path(config.load_settings()["backup_dir"]).expanduser()
    if not dest.exists():
        return []
    return [{"name": p.name, "size_mb": round(p.stat().st_size / 1e6, 1),
             "when": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
            for p in sorted(dest.glob("taxsuite-backup_*.tar.gz"), reverse=True)]
