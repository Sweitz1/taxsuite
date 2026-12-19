"""Hermes Agent, pointed at the local AI with a tax-safe tool set.

Hermes is a general assistant. Here it gets no terminal, no web, no browser and no
file tools, so it cannot run commands, go online or open your tax documents.
You can change that later with `hermes tools`, knowing what it allows.
"""

import datetime
import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

from . import config

INSTALLER = "https://hermes-agent.nousresearch.com/install.sh"
CONFIG = Path.home() / ".hermes" / "config.yaml"
SAFE_TOOLSETS = ["todo", "memory", "skills"]
CONTEXT = 65536  # Hermes needs at least 64K tokens of context
SKILLS_DIR = config.SHARE / "hermes-skills"


# Models that fit an 8 GB Pi, checked on the Ollama library in December 2026.
# Hermes needs a model with tool support and at least 64K context.
MODELS = {
    "lfm3:1.7b": {"label": "LFM3 1.7B: thinks before answering, uses tools (recommended)", "size_gb": 1.7,
                  "thinking": True, "context": 262144},
    "llama3.2:1b": {"label": "Llama 3.2 1B: fastest, no thinking step", "size_gb": 1.3,
                    "thinking": False, "context": 131072},
    "llama3.2:3b": {"label": "Llama 3.2 3B: better answers, slower, no thinking step", "size_gb": 2.0,
                    "thinking": False, "context": 131072},
    "qwen3.5:4b": {"label": "Qwen 3.5 4B: smartest, thinks and uses tools, slowest (Full edition)", "size_gb": 4.0,
                   "thinking": True, "context": 262144},
}


def config_text(settings: dict) -> str:
    base = settings["ollama_url"].rstrip("/") + "/v1"
    tools = ", ".join(SAFE_TOOLSETS)
    model = settings.get("assistant_model") or settings["ollama_model"]
    return f"""# Written by "taxsuite assistant-setup" on {datetime.date.today()}.
# Hermes Desktop and the hermes command both read this file.
# Your previous file, if there was one, is saved next to this one.
model:
  provider: "custom"
  base_url: "{base}"
  default: {json.dumps(model)}
  ollama_num_ctx: {CONTEXT}

agent:
  reasoning_effort: "medium"

display:
  show_reasoning: true

# No terminal, web, browser or file tools: Hermes cannot run commands, go online
# or read your documents. Change with `hermes tools` only if you understand the risk.
platform_toolsets:
  cli: [{tools}]

# Tax Suite skills (how to use the suite, receipts, trucking, farm, preparer, due dates,
# fixing problems). Installed read-only by the taxsuite package, updated with it.
skills:
  external_dirs:
    - {json.dumps(str(SKILLS_DIR))}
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


def binary() -> str | None:
    found = shutil.which("hermes")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "hermes"
    return str(local) if local.exists() else None


def installed() -> bool:
    return binary() is not None


DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=Tax Suite Assistant
Comment=Hermes Desktop on this computer's own AI
Exec={exe} desktop
Icon=taxsuite
Terminal=true
Categories=Office;Utility;
"""


def add_desktop_icons() -> list[str]:
    """Menu entry and Desktop icon that open Hermes Desktop."""
    exe = binary()
    if not exe:
        return []
    made = []
    text = DESKTOP_ENTRY.format(exe=exe)
    for folder in (Path.home() / ".local" / "share" / "applications", Path.home() / "Desktop"):
        if folder.parent.exists():
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "taxsuite-assistant.desktop"
            path.write_text(text)
            path.chmod(0o755)
            made.append(str(path))
    return made


def run_installer(script: Path) -> int:
    return subprocess.run(["bash", str(script)]).returncode
