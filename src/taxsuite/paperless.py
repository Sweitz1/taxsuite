"""Small Paperless-ngx API client: readiness check and first-time setup of document types."""

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, vault

BASE = os.environ.get("TAXSUITE_PAPERLESS_URL", "http://127.0.0.1:8000")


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
    created = {"document_types": [], "custom_fields": [], "tags": []}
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
    if vault.STATE_FIELD not in fields:
        _request("POST", "/api/custom_fields/", {"name": vault.STATE_FIELD, "data_type": "string"})
        created["custom_fields"].append(vault.STATE_FIELD)
    from . import family
    tags = {t["name"] for t in _all("/api/tags/")}
    for person in family.people():
        name = family.TAG_PREFIX + person
        if name not in tags:
            _request("POST", "/api/tags/", {"name": name, "matching_algorithm": 0})
            created["tags"].append(name)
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


def documents_with_text(type_names: list[str]) -> list[dict]:
    """Documents of the given types, with their text and tax year."""
    types = {d["name"]: d["id"] for d in _all("/api/document_types/")}
    ids = [str(types[n]) for n in type_names if n in types]
    if not ids:
        return []
    fields = {f["name"]: f["id"] for f in _all("/api/custom_fields/")}
    year_field = fields.get(vault.TAX_YEAR_FIELD)
    names = {v: k for k, v in types.items()}
    from . import family
    tag_names = {t["id"]: t["name"] for t in _all("/api/tags/")}
    docs = _all("/api/documents/?document_type__id__in=" + ",".join(ids)
                + "&fields=id,title,content,created,document_type,custom_fields,tags")
    out = []
    for d in docs:
        year = None
        for cf in d.get("custom_fields") or []:
            if cf.get("field") == year_field and str(cf.get("value") or "").isdigit():
                year = int(cf["value"])
        if year is None and (d.get("created") or "")[:4].isdigit():
            year = int(d["created"][:4])
        person = next((tag_names[t][len(family.TAG_PREFIX):] for t in d.get("tags") or []
                       if tag_names.get(t, "").startswith(family.TAG_PREFIX)), "")
        out.append({"id": d["id"], "title": d.get("title", ""), "content": d.get("content") or "", "person": person,
                    "type": names.get(d.get("document_type"), ""), "year": year,
                    "has_tax_year": year_field is not None and any(
                        cf.get("field") == year_field and cf.get("value") for cf in d.get("custom_fields") or [])})
    return out


def untyped_documents(limit: int = 45) -> list[dict]:
    """Newest documents that have no document type yet, with their text."""
    page = _request("GET", f"/api/documents/?document_type__isnull=1&ordering=-added&page_size={limit}"
                    "&fields=id,title,content,created")
    return [{"id": d["id"], "title": d.get("title", ""), "content": d.get("content") or "",
             "year": int(d["created"][:4]) if (d.get("created") or "")[:4].isdigit() else None}
            for d in page.get("results", [])]


def set_document_type(doc_id: int, type_name: str) -> None:
    types = {d["name"]: d["id"] for d in _all("/api/document_types/")}
    if type_name not in types:
        raise PaperlessError(f"Paperless has no document type called {type_name}. Run Paperless setup in Settings.")
    _request("PATCH", f"/api/documents/{int(doc_id)}/", {"document_type": types[type_name]})


def document_details(year: int) -> dict[str, dict]:
    """Paperless's details for one tax year's documents, keyed by the original file's MD5."""
    from . import family
    types = {d["id"]: d["name"] for d in _all("/api/document_types/")}
    tags = {t["id"]: t["name"] for t in _all("/api/tags/")}
    people_names = {d["id"]: d["name"] for d in _all("/api/correspondents/")}
    fields = {f["name"]: f["id"] for f in _all("/api/custom_fields/")}
    year_field = fields.get(vault.TAX_YEAR_FIELD)
    docs = _all("/api/documents/?fields=id,title,created,added,document_type,correspondent,tags,"
                "custom_fields,page_count,original_file_name")
    out = {}
    for d in docs:
        doc_year = None
        for cf in d.get("custom_fields") or []:
            if cf.get("field") == year_field and str(cf.get("value") or "").isdigit():
                doc_year = int(cf["value"])
        if doc_year is None and (d.get("created") or "")[:4].isdigit():
            doc_year = int(d["created"][:4])
        if doc_year not in (year, year - 1):
            continue
        try:
            meta = _request("GET", f"/api/documents/{d['id']}/metadata/")
        except PaperlessError:
            continue
        md5 = (meta or {}).get("original_checksum")
        if not md5:
            continue
        names = [tags.get(t, "") for t in d.get("tags") or []]
        out[md5] = {
            "paperless_id": d["id"], "title": d.get("title", ""), "type": types.get(d.get("document_type"), ""),
            "tax_year": doc_year, "payer": people_names.get(d.get("correspondent"), ""),
            "people": [n[len(family.TAG_PREFIX):] for n in names if n.startswith(family.TAG_PREFIX)],
            "tags": [n for n in names if n and not n.startswith(family.TAG_PREFIX)],
            "date": (d.get("created") or "")[:10], "added": (d.get("added") or "")[:10],
            "pages": d.get("page_count"), "original_name": d.get("original_file_name", ""),
        }
    return out


def tax_year_field_id() -> int | None:
    return {f["name"]: f["id"] for f in _all("/api/custom_fields/")}.get(vault.TAX_YEAR_FIELD)


def get_document(doc_id: int) -> dict:
    """The parts automatic sorting may change, so they can be put back."""
    d = _request("GET", f"/api/documents/{int(doc_id)}/?fields=document_type,created,custom_fields") or {}
    return {"document_type": d.get("document_type"), "created": (d.get("created") or "")[:10] or None,
            "custom_fields": d.get("custom_fields") or []}


def sort_document(doc_id: int, type_name: str, date: str | None, tax_year: int, state: str = "") -> None:
    """Set the type, the date, the Tax Year field (and the State field, when known) in one change."""
    types = {d["name"]: d["id"] for d in _all("/api/document_types/")}
    if type_name not in types:
        raise PaperlessError(f"Paperless has no document type called {type_name}. Run Paperless setup in Settings.")
    body: dict = {"document_type": types[type_name]}
    if date:
        body["created"] = date
    ids = {f["name"]: f["id"] for f in _all("/api/custom_fields/")}
    wanted = {}
    if ids.get(vault.TAX_YEAR_FIELD) is not None:
        wanted[ids[vault.TAX_YEAR_FIELD]] = int(tax_year)
    if state and ids.get(vault.STATE_FIELD) is not None:
        wanted[ids[vault.STATE_FIELD]] = state
    if wanted:
        current = get_document(doc_id)["custom_fields"]
        others = [{"field": c["field"], "value": c.get("value")} for c in current if c.get("field") not in wanted]
        body["custom_fields"] = others + [{"field": f, "value": v} for f, v in wanted.items()]
    _request("PATCH", f"/api/documents/{int(doc_id)}/", body)


def restore_document(doc_id: int, before: dict) -> None:
    body = {"document_type": before.get("document_type"),
            "custom_fields": [{"field": c["field"], "value": c.get("value")} for c in before.get("custom_fields", [])]}
    if before.get("created"):
        body["created"] = before["created"]
    _request("PATCH", f"/api/documents/{int(doc_id)}/", body)
