"""Paths, settings and generated logins for one Pi owner.

Everything the suite writes lives in the owner's home folder:
  ~/.config/taxsuite/        settings, generated logins (mode 600)
  ~/.local/share/taxsuite/   container data (Paperless database and files, Docassemble)
  ~/TaxVault/                the owner's documents, by year and category
Package upgrades and removal never touch these folders.
"""

import grp
import hashlib
import json
import os
import pwd
import secrets
import string
from pathlib import Path

SHARE = Path(os.environ.get("TAXSUITE_SHARE", "/usr/share/taxsuite"))
COMPOSE_FILE = SHARE / "compose" / "docker-compose.yml"

HOME = Path.home()
CONFIG_DIR = Path(os.environ.get("TAXSUITE_CONFIG", HOME / ".config" / "taxsuite"))
DATA_DIR = Path(os.environ.get("TAXSUITE_DATA", HOME / ".local" / "share" / "taxsuite"))
DEMO = os.environ.get("TAXSUITE_DEMO") == "1"  # taxsuite demo: made-up data, no containers

SETTINGS_FILE = CONFIG_DIR / "settings.json"
STACK_ENV = CONFIG_DIR / "stack.env"
PAPERLESS_SECRETS = CONFIG_DIR / "paperless-secrets.env"
DOCASSEMBLE_SECRETS = CONFIG_DIR / "docassemble-secrets.env"
PANEL_AUTH = CONFIG_DIR / "panel-auth.json"
LOGINS_FILE = CONFIG_DIR / "LOGINS.txt"

PAPERLESS_ADMIN = "owner"
DOCASSEMBLE_ADMIN = "owner@taxsuite.home"

def system_timezone() -> str:
    """The Pi's or PC's own time zone, so nothing is hard-wired to one place."""
    try:
        link = os.readlink("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    try:
        return Path("/etc/timezone").read_text().strip() or "UTC"
    except OSError:
        return "UTC"


DEFAULTS = {
    "vault": str(HOME / "TaxVault"),
    "timezone": system_timezone(),
    "bind": "0.0.0.0",
    "docassemble": False,
    "docuseal": False,
    "all_menus": False,
    "auto_sort": True,
    "auto_sort_ai": True,
    "scanner_device": "",
    "scan_source": "ADF",
    "scan_sources": [],
    "scan_resolution": 300,
    "scan_mode": "Gray",
    "printer": "",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2:1b",       # fast model for sorting receipts
    "assistant_model": "lfm3:1.7b",      # reasoning model (thinking + tools) for Hermes
    "backup_dir": str(HOME / "TaxSuite-Backups"),
    "restic_repo": "",                   # encrypted backups on a USB drive (taxsuite restic-setup)
    "ntfy_on": False,                    # phone alerts with the free ntfy app
    "ntfy_server": "https://ntfy.sh",
    "ntfy_topic": "",
    "panel_port": 8800,
    "people": [],
    "edition": "light",                  # "light" (64 GB card) or "full" (128 GB card or bigger)  # family members whose documents are kept here, e.g. ["Albert", "Mary"]
}


# The two editions. Same program; Full turns on more and uses bigger AI models.
# The Pi still has 8 GB of memory either way, so Docassemble stays off by default in both.
EDITIONS = {
    "light": {"label": "Light: for a 64 GB card", "min_card_gb": 32, "keep_auto": 7,
              "settings": {"ollama_model": "llama3.2:1b", "assistant_model": "lfm3:1.7b", "docuseal": False},
              "about": "Small, fast AI models (about 3 GB). Signing (DocuSeal) off. 7 nightly backups kept."},
    "full": {"label": "Full: for a 128 GB card or bigger", "min_card_gb": 100, "keep_auto": 14,
             "settings": {"ollama_model": "llama3.2:3b", "assistant_model": "qwen3.5:4b", "docuseal": True},
             "about": "Bigger, smarter AI models (about 6 GB; slower answers), signing (DocuSeal) on, "
                      "the GPS state map ready, 14 nightly backups kept."},
}


def apply_edition(settings: dict, name: str) -> dict:
    """Set the edition and its defaults. Returns the changed settings (not saved)."""
    if name not in EDITIONS:
        raise ValueError(f"Unknown edition {name!r}: use light or full.")
    settings = dict(settings)
    settings["edition"] = name
    settings.update(EDITIONS[name]["settings"])
    return settings


def card_size_gb(path: str = "/") -> float:
    """The size of the card (or disk) the system runs from."""
    import shutil as _sh
    return round(_sh.disk_usage(path).total / 1e9, 1)


def suggested_edition(size_gb: float | None = None) -> str:
    size_gb = card_size_gb() if size_gb is None else size_gb
    return "full" if size_gb >= EDITIONS["full"]["min_card_gb"] else "light"


def _private_write(path: Path, text: str) -> None:
    """Write a file only the owner can read, without ever leaving it readable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_settings() -> dict:
    data = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        data.update(json.loads(SETTINGS_FILE.read_text()))
    return data


def save_settings(settings: dict) -> None:
    clean = {k: settings[k] for k in DEFAULTS if k in settings}
    _private_write(SETTINGS_FILE, json.dumps(clean, indent=2) + "\n")
    write_stack_env(clean)


def vault_path(settings: dict | None = None) -> Path:
    return Path((settings or load_settings())["vault"]).expanduser()


# Memory caps for the containers on an 8 GB Pi (about 5.5 GB at most with everything on,
# leaving room for the desktop, the panel and the local AI, which has its own cap).
MEMORY_LIMITS = {"TS_MEM_PAPERLESS": "2560m", "TS_MEM_BROKER": "256m",
                 "TS_MEM_DOCASSEMBLE": "2g", "TS_MEM_DOCUSEAL": "768m"}


def write_stack_env(settings: dict) -> None:
    """Values docker compose fills into the shipped compose file."""
    user = pwd.getpwuid(os.getuid())
    lines = {
        "TS_CONFIG": str(CONFIG_DIR),
        "TS_DATA": str(DATA_DIR),
        "TS_VAULT": str(vault_path(settings)),
        "TS_UID": str(user.pw_uid),
        "TS_GID": str(user.pw_gid),
        "TS_TZ": settings["timezone"],
        "TS_BIND": settings["bind"],
    }
    lines.update(MEMORY_LIMITS)
    profiles = [p for p in ("docassemble", "docuseal") if settings.get(p)]
    lines["COMPOSE_PROFILES"] = ",".join(profiles)
    _private_write(STACK_ENV, "".join(f"{k}={v}\n" for k, v in lines.items()))


def _password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def hash_password(password: str, salt: str | None = None) -> dict:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 300_000)
    return {"salt": salt, "hash": digest.hex(), "iterations": 300_000}


def check_password(password: str) -> bool:
    if not PANEL_AUTH.exists():
        return False
    stored = json.loads(PANEL_AUTH.read_text())
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(stored["salt"]), stored["iterations"]
    )
    return secrets.compare_digest(digest.hex(), stored["hash"])


def read_env(path: Path) -> dict:
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip()
    return out


def paperless_login() -> tuple[str, str]:
    env = read_env(PAPERLESS_SECRETS)
    return env.get("PAPERLESS_ADMIN_USER", PAPERLESS_ADMIN), env.get("PAPERLESS_ADMIN_PASSWORD", "")


def ensure_secrets() -> list[str]:
    """Create any missing logins. Never replaces one that exists. Returns what was created."""
    created = []
    if not PAPERLESS_SECRETS.exists():
        _private_write(
            PAPERLESS_SECRETS,
            f"PAPERLESS_SECRET_KEY={secrets.token_urlsafe(64)}\n"
            f"PAPERLESS_ADMIN_USER={PAPERLESS_ADMIN}\n"
            f"PAPERLESS_ADMIN_PASSWORD={_password()}\n",
        )
        created.append("Paperless")
    if not DOCASSEMBLE_SECRETS.exists():
        _private_write(
            DOCASSEMBLE_SECRETS,
            f"DA_ADMIN_EMAIL={DOCASSEMBLE_ADMIN}\n"
            f"DA_ADMIN_PASSWORD={_password()}\n",
        )
        created.append("Docassemble")
    panel_password = None
    if not PANEL_AUTH.exists():
        panel_password = _password(16)
        _private_write(PANEL_AUTH, json.dumps(hash_password(panel_password)) + "\n")
        created.append("Control Panel")
    if created:
        write_logins_file(panel_password)
    return created


def reset_panel_password() -> str:
    password = _password(16)
    _private_write(PANEL_AUTH, json.dumps(hash_password(password)) + "\n")
    write_logins_file(password)
    return password


def write_logins_file(panel_password: str | None) -> None:
    """A private note of the generated logins, for the owner to copy into KeePassXC."""
    previous = read_env(LOGINS_FILE) if LOGINS_FILE.exists() else {}
    paperless = read_env(PAPERLESS_SECRETS)
    docassemble = read_env(DOCASSEMBLE_SECRETS)
    panel = panel_password or previous.get("PANEL_PASSWORD", "(unchanged, see an older copy)")
    text = (
        "# Tax Suite logins, created on this Pi. Only your user can read this file.\n"
        "# Copy them into KeePassXC, then you may delete this file.\n"
        "# Do not paste these anywhere else, including chats.\n"
        f"PANEL_URL=http://localhost:{load_settings()['panel_port']}\n"
        "PANEL_USER=owner\n"
        f"PANEL_PASSWORD={panel}\n"
        "PAPERLESS_URL=http://localhost:8000\n"
        f"PAPERLESS_USER={paperless.get('PAPERLESS_ADMIN_USER', '')}\n"
        f"PAPERLESS_PASSWORD={paperless.get('PAPERLESS_ADMIN_PASSWORD', '')}\n"
        "DOCASSEMBLE_URL=http://localhost:8080\n"
        f"DOCASSEMBLE_USER={docassemble.get('DA_ADMIN_EMAIL', '')}\n"
        f"DOCASSEMBLE_PASSWORD={docassemble.get('DA_ADMIN_PASSWORD', '')}\n"
    )
    restic_file = CONFIG_DIR / "restic-password"
    if restic_file.exists():
        text += ("# USB backup (restic). Write this one down too: the USB backup cannot be opened without it.\n"
                 f"USB_BACKUP_PASSWORD={restic_file.read_text().strip()}\n")
    _private_write(LOGINS_FILE, text)


def user_in_docker_group() -> bool:
    try:
        docker_gid = grp.getgrnam("docker").gr_gid
    except KeyError:
        return False
    return docker_gid in os.getgroups()
