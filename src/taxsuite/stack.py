"""The containers: Paperless, its broker and (optionally) Docassemble, via docker compose."""

import json
import shutil
import subprocess
import urllib.error
import urllib.request

from . import config

PROJECT = "taxsuite"


def compose_cmd(*args: str) -> list[str]:
    return [
        "docker", "compose",
        "--project-name", PROJECT,
        "--env-file", str(config.STACK_ENV),
        "-f", str(config.COMPOSE_FILE),
        *args,
    ]


def run(*args: str, capture: bool = False, timeout: int | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(compose_cmd(*args), text=True, capture_output=capture, timeout=timeout)


def ensure_data_dirs(settings: dict) -> None:
    vault = config.vault_path(settings)
    for sub in ["paperless/data", "paperless/media", "paperless/export", "valkey", "docassemble", "docuseal"]:
        (config.DATA_DIR / sub).mkdir(parents=True, exist_ok=True)
    (vault / "00-Inbox").mkdir(parents=True, exist_ok=True)
    (vault / "To-sign").mkdir(parents=True, exist_ok=True)


def up() -> int:
    if config.DEMO:
        return 1  # the demo never starts or stops real containers
    settings = config.load_settings()
    config.write_stack_env(settings)
    ensure_data_dirs(settings)
    return run("up", "-d", "--remove-orphans").returncode


def down() -> int:
    if config.DEMO:
        return 1
    return run("stop").returncode


def pull() -> int:
    if config.DEMO:
        return 1
    return run("pull").returncode


def status() -> list[dict]:
    """One row per container: name, service, state, health."""
    if not shutil.which("docker") or not config.STACK_ENV.exists():
        return []
    try:
        proc = run("ps", "--all", "--format", "json", capture=True, timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode != 0:
        return []
    text = proc.stdout.strip()
    if not text:
        return []
    # Newer compose prints one JSON object per line, older prints a list.
    items = json.loads(text) if text.startswith("[") else [json.loads(l) for l in text.splitlines() if l.strip()]
    return [{
        "service": i.get("Service", ""),
        "name": i.get("Name", ""),
        "state": i.get("State", ""),
        "health": i.get("Health", ""),
        "status": i.get("Status", ""),
    } for i in items]


def ollama_status(settings: dict | None = None) -> dict:
    settings = settings or config.load_settings()
    try:
        with urllib.request.urlopen(settings["ollama_url"] + "/api/tags", timeout=3) as resp:
            models = [m["name"] for m in json.load(resp).get("models", [])]
        return {"running": True, "models": models, "has_model": settings["ollama_model"] in models}
    except (OSError, ValueError):
        return {"running": False, "models": [], "has_model": False}


def disk_free_gb(path: str) -> float:
    return round(shutil.disk_usage(path).free / 1e9, 1)


class ModelError(RuntimeError):
    pass


def pull_model(name: str, settings: dict | None = None) -> str:
    """Download a model through Ollama's own API (no password needed). Can take many minutes."""
    if config.DEMO:
        return "Not in the demo."
    settings = settings or config.load_settings()
    req = urllib.request.Request(settings["ollama_url"] + "/api/pull",
                                 data=json.dumps({"model": name, "stream": False}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=3600) as resp:
            answer = json.load(resp)
    except urllib.error.HTTPError as exc:  # Ollama explains in the body, e.g. "file does not exist"
        try:
            reason = json.load(exc).get("error", str(exc))
        except ValueError:
            reason = str(exc)
        raise ModelError(reason) from exc
    except OSError as exc:
        raise ModelError("the AI program (Ollama) did not answer. Run  taxsuite assistant-setup") from exc
    if answer.get("error"):
        raise ModelError(answer["error"])
    return answer.get("status", "done")
