"""Hermes Agent, pointed at the local AI with a tax-safe tool set.

Hermes is a general assistant. Here it gets no terminal, no web, no browser and no
file tools, so it cannot run commands, go online or open your tax documents.
You can change that later with `hermes tools`, knowing what it allows.
"""

import datetime
import shutil
import subprocess
import urllib.request
from pathlib import Path

from . import config

INSTALLER = "https://hermes-agent.nousresearch.com/install.sh"
CONFIG = Path.home() / ".hermes" / "config.yaml"
SAFE_TOOLSETS = ["todo", "memory", "skills"]
CONTEXT = 65536  # Hermes needs at least 64K tokens of context


def config_text(settings: dict) -> str:
    base = settings["ollama_url"].rstrip("/") + "/v1"
    tools = ", ".join(SAFE_TOOLSETS)
    return f"""# Written by "taxsuite hermes-setup" on {datetime.date.today()}.
# Your previous file, if there was one, is saved next to this one.
model:
  provider: "custom"
  base_url: "{base}"
  default: "{settings['ollama_model']}"
  ollama_num_ctx: {CONTEXT}

# No terminal, web, browser or file tools: Hermes cannot run commands, go online
# or read your documents. Change with `hermes tools` only if you understand the risk.
platform_toolsets:
  cli: [{tools}]
"""


def write_config(settings: dict | None = None) -> str | None:
    """Write Hermes's config. Backs up an existing one first. Returns the backup's path."""
    settings = settings or config.load_settings()
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if CONFIG.exists():
        backup = CONFIG.with_name(f"config.yaml.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(CONFIG, backup)
    CONFIG.write_text(config_text(settings))
    return str(backup) if backup else None


def download_installer() -> Path:
    cache = Path.home() / ".cache" / "taxsuite"
    cache.mkdir(parents=True, exist_ok=True)
    script = cache / "hermes-install.sh"
    urllib.request.urlretrieve(INSTALLER, script)
    return script


def installed() -> bool:
    return shutil.which("hermes") is not None or (Path.home() / ".local" / "bin" / "hermes").exists()


def run_installer(script: Path) -> int:
    return subprocess.run(["bash", str(script)]).returncode
