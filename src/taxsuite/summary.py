"""The year's summary packet: one page with everything approved, as HTML and PDF.

Saved in ~/TaxVault/<YEAR>/08-Workpapers/. The PDF is made by LibreOffice.
"""

import datetime
import html
import shutil
import subprocess
from pathlib import Path

from . import NOTICE, __version__, config, extract, ledger, perdiem, records, vault


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def money(value: float) -> str:
    return f"{value:,.2f}"


def _table(groups: list[dict]) -> str:
    if not groups:
        return "<p class='mute'>None approved yet.</p>"
    rows = ""
    for g in groups:
        docs = "; ".join(f"{d['document']} ({d['value']})" for d in g["documents"])
        rows += (f"<tr><td>{esc(g['form'])}</td><td>{esc(g['field'])}<br><small>{esc(docs)}</small></td>"
                 f"<td class='n'>{money(g['total'])}</td></tr>")
    return f"<table><tr><th>Form</th><th>Box</th><th class='n'>Total</th></tr>{rows}</table>"


def build_html(year: int) -> str:
    income = extract.income_summary(year, "income")
    deductions = extract.income_summary(year, "deduction")
    queue = extract.load_queue(year)
    pending = sum(1 for i in queue if i.get("status") == "pending")
    led = ledger.summary(year)
    checklist = vault.load_checklist(year)
    docs = vault.summary(year)
    missing = [c["item"] for c in checklist if not c.get("done")]

    warnings = []
    if pending:
        warnings.append(f"{pending} amounts are still waiting in the review queue and are not in this packet.")
    if missing:
        warnings.append(f"{len(missing)} checklist items are not marked as received.")
    if led["problems"]:
        warnings.append("Some ledger files could not be read: " + "; ".join(led["problems"]))
    warn_html = "".join(f"<li>{esc(w)}</li>" for w in warnings) or "<li>None.</li>"

    def ledger_rows(rows):
        return "".join(f"<tr><td>{esc(r['account'])}</td><td class='n'>{money(r['total'])}</td></tr>" for r in rows)
    ledger_html = (
        f"<table><tr><th>Account</th><th class='n'>Total</th></tr>{ledger_rows(led['income'])}"
        f"{ledger_rows(led['expenses'])}</table><p><small>From: {esc(', '.join(led['files']))}</small></p>"
        if led["files"] else "<p class='mute'>No GnuCash export in 05-Ledger.</p>")
    check_html = "".join(
        f"<tr><td>{'Yes' if c.get('done') else 'No'}</td><td>{esc(c['item'])}</td><td>{esc(c.get('note', ''))}</td></tr>"
        for c in checklist)
    docs_html = "".join(f"<tr><td>{esc(d['category'])}</td><td class='n'>{d['count']}</td></tr>" for d in docs)
    pays = records.payments(year)
    payments_html = ("<table><tr><th>Date</th><th>To</th><th>Quarter</th><th class='n'>Amount</th></tr>" + "".join(
        f"<tr><td>{esc(p['date'])}</td><td>{esc(p['who'])}</td><td>Q{esc(p['quarter'])}</td>"
        f"<td class='n'>{money(float(p['amount']))}</td></tr>" for p in pays) + "</table>") if pays else \
        "<p class='mute'>None recorded.</p>"
    days = perdiem.totals(year)
    est = perdiem.estimate(year)
    perdiem_html = (f"<p>{days['full']} full days and {days['partial']} partial days from {days['trips']} trips. "
                    f"At the IRS transportation rate ({esc(', '.join(est['notices']) or 'none known')}): about "
                    f"{money(est['amount'])}. Check the rate for the year before using it.</p>") if days["trips"] else \
        "<p class='mute'>No trips logged.</p>"
    made = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Tax summary {year}</title><style>
body{{font:11pt/1.4 sans-serif;color:#111;max-width:800px;margin:1.5em auto}}
h1{{font-size:18pt;margin:0}}h2{{font-size:13pt;margin:1.4em 0 .4em;border-bottom:1px solid #999}}
table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;padding:3px 4px;border-bottom:1px solid #ddd;
vertical-align:top}}.n{{text-align:right;white-space:nowrap}}.mute,small{{color:#555}}
</style></head><body>
<h1>Tax summary for {year}</h1><p class="mute">Made {made} by Tax Suite. A worksheet for preparing your return,
not a tax calculation. Every amount here was approved or entered by you.</p>
<h2>Check before filing</h2><ul>{warn_html}</ul>
<h2>Income (approved amounts from your forms)</h2>{_table(income)}
<h2>Deductions and credits</h2>{_table(deductions)}
<h2>Ledger totals (GnuCash)</h2>{ledger_html}
<h2>Estimated tax payments</h2>{payments_html}
<h2>Truck driving: days away</h2>{perdiem_html}
<h2>Document checklist</h2><table><tr><th>Received</th><th>Document</th><th>Note</th></tr>{check_html}</table>
<h2>Documents in TaxVault</h2><table><tr><th>Folder</th><th class='n'>Files</th></tr>{docs_html}</table>
<p><small>Made with Tax Suite {__version__}. {NOTICE}</small></p>
</body></html>"""


def make_packet(year: int) -> dict:
    """Write summary-<year>.html and, when LibreOffice is installed, summary-<year>.pdf."""
    folder = config.vault_path() / str(year) / "08-Workpapers"
    folder.mkdir(parents=True, exist_ok=True)
    html_path = folder / f"summary-{year}.html"
    html_path.write_text(build_html(year))
    result = {"html": str(html_path), "pdf": None, "error": None}
    result["pdf"], result["error"] = html_to_pdf(html_path)
    return result


def html_to_pdf(html_path: Path) -> tuple[str | None, str | None]:
    """Turn a web page into a PDF next to it with LibreOffice. Returns (pdf path, error)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None, "LibreOffice is not installed, so only the web page was made."
    folder = html_path.parent
    profile = Path.home() / ".cache" / "taxsuite" / "lo-profile"
    profile.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore",
         "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", str(folder), str(html_path)],
        capture_output=True, text=True, timeout=180)
    pdf = folder / (html_path.stem + ".pdf")
    if proc.returncode == 0 and pdf.exists() and pdf.stat().st_mtime >= html_path.stat().st_mtime:
        return str(pdf), None
    return None, "LibreOffice could not make the PDF: " + (proc.stderr or proc.stdout).strip()[-300:]
