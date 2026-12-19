"""Small Paperless-ngx API client: readiness check and first-time setup of document types."""

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, vault

BASE = "http://127.0.0.1:8000"


class PaperlessError(RuntimeError):
    pass


def _request(method: str, path: str, body: dict | None = None, timeout: int = 15):
    user, password = config.paperless_login()
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={
        "Authorization": "Basic " + token,
        "Accept": "application/json",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raise PaperlessError(f"Paperless answered {exc.code} for {path}") from exc
    except OSError as exc:
        raise PaperlessError(f"Paperless is not reachable ({exc})") from exc


def _all(path: str) -> list[dict]:
    results, url = [], path + ("&" if "?" in path else "?") + "page_size=100"
    while url:
        page = _request("GET", url)
        results.extend(page.get("results", []))
        nxt = page.get("next")
        url = urllib.parse.urlsplit(nxt)._replace(scheme="", netloc="").geturl() if nxt else None
    return results


def ready() -> bool:
    try:
        _request("GET", "/api/document_types/?page_size=1", timeout=5)
        return True
    except PaperlessError:
        return False


def wait_ready(seconds: int = 600, on_wait=None) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if ready():
            return True
        if on_wait:
            on_wait()
        time.sleep(10)
    return False


def bootstrap() -> dict:
    """Create the TaxVault document types and the Tax Year field. Leaves existing ones alone."""
    created = {"document_types": [], "custom_fields": []}
    existing = {d["name"] for d in _all("/api/document_types/")}
    for name in vault.DOCUMENT_TYPES:
        if name not in existing:
            # 6 = automatic matching: Paperless learns from documents you have sorted.
            _request("POST", "/api/document_types/", {"name": name, "matching_algorithm": 6})
            created["document_types"].append(name)
    fields = {f["name"] for f in _all("/api/custom_fields/")}
    if vault.TAX_YEAR_FIELD not in fields:
        _request("POST", "/api/custom_fields/", {"name": vault.TAX_YEAR_FIELD, "data_type": "integer"})
        created["custom_fields"].append(vault.TAX_YEAR_FIELD)
    return created


def recent_documents(limit: int = 15) -> list[dict]:
    page = _request("GET", f"/api/documents/?ordering=-added&page_size={limit}"
                    "&fields=id,title,created,added,document_type")
    types = {d["id"]: d["name"] for d in _all("/api/document_types/")}
    return [{
        "id": d["id"],
        "title": d.get("title", ""),
        "created": (d.get("created") or "")[:10],
        "type": types.get(d.get("document_type"), "Not sorted yet"),
    } for d in page.get("results", [])]
