"""Packet for a tax preparer: one ZIP file to hand over before filing.

Inside the ZIP:
  TaxPacket-<year>.pdf       cover page, summary, then every form in order, with bookmarks
  spreadsheets/*.csv         approved amounts, ledger totals, IFTA, mileage, farm and truck logs
  original-documents/...     the original files, unchanged
  SHA256SUMS.txt, READ-ME.txt

Preparers' software reads PDFs and CSV files; no program can import another program's own
return file, so this packet sticks to open formats. Nothing here is a tax calculation.
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import html
import io
import json
import shutil
import zipfile
from pathlib import Path

from . import NOTICE, __version__, config, extract, family, filing, highlights, ifta, insights, ledger, paperless, summary

SECTIONS = [
    ("01-Income", "Income forms"),
    ("02-Deductions", "Deduction forms"),
    ("09-Farm", "Farm"),
    ("10-Trucking", "Trucking"),
    ("03-Receipts", "Receipts"),
    ("07-IRS-State-Letters", "IRS and state letters"),
]
DOC_TYPES = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect(year: int) -> list[dict]:
    """Documents in packet order: this year's sections, then last year's filed return."""
    vault = config.vault_path()
    docs = []
    places = [(vault / str(year) / folder, title) for folder, title in SECTIONS]
    places.append((vault / str(year - 1) / "06-Filed-Return", f"Last year's filed return ({year - 1})"))
    for folder, title in places:
        if not folder.is_dir():
            continue
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in DOC_TYPES):
            rel = path.relative_to(vault)
            docs.append({"path": path, "section": title, "rel": str(rel), "folder": path.parent.name,
                         "label": f"{path.parent.name} - {path.stem}" if path.parent != folder else path.stem})
    return docs


def approved_rows(year: int) -> list[dict]:
    rows = []
    for it in extract.load_queue(year):
        if it.get("status") != "approved" or not isinstance(it.get("amount"), (int, float)):
            continue
        if it.get("form") == "AI suggestion":
            continue
        rows.append({"Tax year": year, "Kind": extract.kind_of(it), "Form": it.get("form", ""),
                     "Box": it.get("box", ""), "Description": it.get("field", ""),
                     "Amount": f"{it['amount']:.2f}", "Person": it.get("person", ""),
                     "Document": it.get("document", ""),
                     "Entered by": "typed by the owner" if it.get("source") == "you" else "read from the document, checked by the owner"})
    return rows


def _csv_bytes(fields: list[str], rows: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode("utf-8-sig")  # opens cleanly in Excel


def spreadsheets(year: int) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    rows = approved_rows(year)
    files["approved-amounts.csv"] = _csv_bytes(
        ["Tax year", "Kind", "Form", "Box", "Description", "Amount", "Person", "Document", "Entered by"], rows)
    led = ledger.summary(year)
    if led["income"] or led["expenses"]:
        files["ledger-totals.csv"] = _csv_bytes(
            ["Account", "Total"], [{"Account": r["account"], "Total": f"{r['total']:.2f}"}
                                   for r in led["income"] + led["expenses"]])
    try:
        ifta.save_reports(year)
    except (OSError, ValueError):
        pass
    vault = config.vault_path()
    for folder in (vault / str(year), vault / "Trucks", vault / "Equipment", vault / "Renewals"):
        if folder.is_dir():
            for path in sorted(folder.rglob("*.csv")):
                name = "-".join(path.relative_to(vault).parts)
                files.setdefault(name, path.read_bytes())
    return files


DETAIL_FIELDS = ["file", "section", "folder", "paperless_id", "title", "type", "tax_year", "payer", "people",
                 "tags", "date", "added", "pages", "original_name", "size_bytes", "sha256", "highlight", "highlight_note"]


def add_details(year: int, docs: list[dict]) -> str | None:
    """Attach Paperless's details (type, tax year, payer, people, tags, dates) to each document."""
    try:
        known = paperless.document_details(year)
        note = None
    except paperless.PaperlessError as exc:
        known, note = {}, f"Paperless details were not added ({exc})."
    marks = highlights.load(year)
    for d in docs:
        data = d["path"].read_bytes()
        info = known.get(hashlib.md5(data).hexdigest(), {})
        d["details"] = {
            "file": f"original-documents/{d['rel']}", "section": d["section"], "folder": d["folder"],
            "paperless_id": info.get("paperless_id", ""), "title": info.get("title") or d["path"].stem,
            "type": info.get("type") or d["folder"].replace("-", " "),
            "tax_year": info.get("tax_year") or (int(d["rel"].split("/")[0]) if d["rel"].split("/")[0].isdigit() else ""),
            "payer": info.get("payer", ""), "people": ", ".join(info.get("people", [])),
            "tags": ", ".join(info.get("tags", [])), "date": info.get("date", ""), "added": info.get("added", ""),
            "pages": info.get("pages") or "", "original_name": info.get("original_name", ""),
            "size_bytes": len(data), "sha256": _sha(data), "highlight": "", "highlight_note": ""}
        hl = marks.get(f"doc:{info.get('paperless_id')}") if info else None
        if hl:
            d["details"]["highlight"] = highlights.COLORS.get(hl["color"], "")
            d["details"]["highlight_note"] = hl.get("note", "")
        if info:
            who = f" ({d['details']['people']})" if d["details"]["people"] else ""
            d["label"] = f"{d['details']['type']} - {d['details']['title']}{who}"
    return note


def _to_pdf(doc: dict):
    """A PdfReader for one document, or (None, reason)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "pypdf is not installed"
    path: Path = doc["path"]
    try:
        if path.suffix.lower() in IMAGE_TYPES:
            import img2pdf
            data = img2pdf.convert(str(path))
        else:
            data = path.read_bytes()
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            return None, "password-protected PDF (the original file is in the ZIP)"
        if len(reader.pages) == 0:
            return None, "empty file"
        return reader, None
    except ImportError:
        return None, "img2pdf is not installed (the original photo is in the ZIP)"
    except Exception as exc:  # a damaged scan must not stop the whole packet
        return None, f"could not be read ({type(exc).__name__}); the original file is in the ZIP"


def cover_html(year: int, docs: list[dict], sheets: list[str], skipped: dict[str, str]) -> str:
    e = html.escape
    rows = approved_rows(year)
    pending = len([i for i in extract.load_queue(year) if i.get("status") == "pending"])
    missing = insights.missing_documents(year)
    people = family.people()
    amount_rows = "".join(
        f"<tr><td>{e(r['Form'])}</td><td>{e(r['Description'])}</td><td>{e(r['Person'])}</td>"
        f"<td style='text-align:right'>{float(r['Amount']):,.2f}</td></tr>" for r in rows) or "<tr><td colspan=4>None yet.</td></tr>"
    contents, current = "", None
    for d in docs:
        if d["section"] != current:
            current = d["section"]
            contents += f"<h3>{e(current)}</h3>"
        note = f" <i>(not in the PDF: {e(skipped[d['rel']])})</i>" if d["rel"] in skipped else ""
        contents += f"<div>{e(d['label'])}{note}</div>"
    open_items = []
    if pending:
        open_items.append(f"{pending} amount(s) read from documents were not yet checked by the owner, so they are not in this packet.")
    open_items += missing
    open_html = "".join(f"<li>{e(x)}</li>" for x in open_items) or "<li>Nothing noted.</li>"
    hl_rows = "".join(f"<tr><td>{e(highlights.COLORS[h['color']])}</td><td>{e(h.get('title', ''))}</td>"
                      f"<td>{e(h.get('note', ''))}</td></tr>" for h in highlights.open_items(year))
    flagged = (f"<h2>Highlighted by the owner</h2><table><tr><th>Mark</th><th>Item</th><th>Note</th></tr>{hl_rows}</table>"
               if hl_rows else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Tax year {year} packet</title>
<style>body,h1,h2,h3{{font-family:sans-serif}}body{{font-size:11pt}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ccc;padding:3px 6px;text-align:left}}h3{{margin:.8em 0 .2em}}</style></head><body>
<h1>Tax year {year}: papers for review</h1>
<p>Made {datetime.date.today()} with Tax Suite. {('People: ' + e(', '.join(people)) + '.') if people else ''}</p>
<p>These are the owner's own records, organized for a tax preparer to review before anything is filed.
The amounts below were checked against the paper forms and approved by the owner. They are totals for
entering a return, not a tax calculation. The PDF has a bookmark for every document; the original
files and spreadsheet (CSV) copies of the logs are in the same ZIP file.</p>
<h2>Still open</h2><ul>{open_html}</ul>
{flagged}<h2>Approved amounts</h2><table><tr><th>Form</th><th>Box</th><th>Person</th><th style='text-align:right'>Amount</th></tr>
{amount_rows}</table>
<h2>Documents</h2>{contents or '<p>No documents in the year folders yet.</p>'}
<h2>Spreadsheets</h2><ul>{''.join(f'<li>{e(s)}</li>' for s in sheets)}</ul>
<p><small>Made with Tax Suite {__version__}. {NOTICE}</small></p>
</body></html>"""


def build(year: int) -> dict:
    """Make TaxPacket-<year>-<date>.zip in the year's Ready-to-file folder. Never overwrites."""
    try:
        from pypdf import PdfWriter
    except ImportError:
        PdfWriter = None
    dest = filing.ready_folder(year)
    work = dest / ".packet-work"
    work.mkdir(parents=True, exist_ok=True)
    docs = collect(year)
    detail_note = add_details(year, docs)
    sheets = spreadsheets(year)
    readers, skipped = {}, {}
    for d in docs:
        reader, why = _to_pdf(d)
        if reader is None:
            skipped[d["rel"]] = why
        else:
            readers[d["rel"]] = reader
    cover = work / f"cover-{year}.html"
    cover.write_text(cover_html(year, docs, sorted(sheets), skipped))
    cover_pdf, cover_err = summary.html_to_pdf(cover)
    packet = summary.make_packet(year)
    notes = [x for x in (cover_err, packet["error"], detail_note) if x]

    pdf_bytes = None
    if PdfWriter is not None:
        writer = PdfWriter()
        parents = {}
        for path, title in ((cover_pdf, "Cover and contents"), (packet["pdf"], "Summary of approved amounts")):
            if path:
                start = len(writer.pages)
                writer.append(path, import_outline=False)
                writer.add_outline_item(title, start)
        for d in docs:
            reader = readers.get(d["rel"])
            if reader is None:
                continue
            if d["section"] not in parents:
                parents[d["section"]] = writer.add_outline_item(d["section"], len(writer.pages))
            start = len(writer.pages)
            writer.append(reader, import_outline=False)
            writer.add_outline_item(d["label"], start, parent=parents[d["section"]])
        writer.add_metadata({"/Title": f"Tax year {year} papers for review", "/Producer": "Tax Suite",
                             "/Creator": "Tax Suite", "/Subject": f"Tax year {year}: summary and source documents",
                             "/Keywords": ", ".join(sorted({d["details"]["type"] for d in docs} | {f"tax year {year}"}))})
        buf = io.BytesIO()
        writer.write(buf)
        pdf_bytes = buf.getvalue()
    else:
        notes.append("pypdf is not installed, so the combined PDF was not made. Run  sudo apt install python3-pypdf")

    stamp = datetime.date.today().isoformat()
    target = dest / f"TaxPacket-{year}-{stamp}.zip"
    n = 1
    while target.exists():
        target = dest / f"TaxPacket-{year}-{stamp} ({n}).zip"
        n += 1
    sums = []
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as z:
        def put(name: str, data: bytes):
            z.writestr(name, data)
            sums.append(f"{_sha(data)}  {name}")
        if pdf_bytes:
            put(f"TaxPacket-{year}.pdf", pdf_bytes)
        put(f"cover-{year}.html", cover.read_bytes())
        put("documents.csv", _csv_bytes(DETAIL_FIELDS, [d["details"] for d in docs]))
        put("documents.json", json.dumps({"tax_year": year, "made": stamp, "made_by": "Tax Suite",
                                          "documents": [d["details"] for d in docs],
                                          "approved_amounts": approved_rows(year)}, indent=1).encode())
        for name, data in sorted(sheets.items()):
            put(f"spreadsheets/{name}", data)
        for d in docs:
            put(f"original-documents/{d['rel']}", d["path"].read_bytes())
        put("READ-ME.txt", (
            f"Tax year {year} papers for review, made {stamp}.\n\n"
            f"TaxPacket-{year}.pdf   everything in one PDF, with a bookmark for each document\n"
            "documents.csv / .json  one row per document: type, tax year, payer, people, tags, dates, checksum\n"
            "spreadsheets/          CSV files that open in Excel or import into tax software\n"
            "original-documents/    the original scans and PDFs, unchanged\n"
            "SHA256SUMS.txt         checksums to confirm nothing changed on the way\n\n"
            "Amounts were approved by the owner. This is not a tax calculation.\n").encode())
        z.writestr("SHA256SUMS.txt", "\n".join(sums) + "\n")
    shutil.rmtree(work, ignore_errors=True)  # only the temporary work folder made above
    with zipfile.ZipFile(target) as z:
        bad = z.testzip()
    if bad:
        raise OSError(f"The packet did not check out ({bad}).")
    return {"file": str(target), "documents": len(docs), "in_pdf": len(readers), "skipped": skipped,
            "spreadsheets": len(sheets), "notes": notes, "size_mb": round(target.stat().st_size / 1e6, 1)}


def packets(year: int) -> list[Path]:
    folder = filing.ready_folder(year)
    return sorted(folder.glob("TaxPacket-*.zip"), reverse=True) if folder.is_dir() else []


def copy_to_usb(packet: str, drive: str) -> str:
    src = Path(packet)
    target = Path(drive) / src.name
    n = 1
    while target.exists():
        target = Path(drive) / f"{src.stem} ({n}){src.suffix}"
        n += 1
    shutil.copyfile(src, target)
    if _sha(target.read_bytes()) != _sha(src.read_bytes()):
        raise OSError("The copy on the USB drive does not match. Try another drive.")
    return str(target)
