"""Demo mode: a separate Control Panel filled with made-up sample papers.

Run with  taxsuite demo . It never touches your real settings, documents or containers:
everything lives in ~/.local/share/taxsuite-demo and the panel runs on port 8801.
All names, companies and amounts are invented.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

DEMO_ROOT = Path.home() / ".local" / "share" / "taxsuite-demo"
PORT = 8801
PASSWORD = "demo"


def demo_env() -> dict:
    env = dict(os.environ)
    env.update({
        "TAXSUITE_DEMO": "1",
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "TAXSUITE_CONFIG": str(DEMO_ROOT / "config"),
        "TAXSUITE_DATA": str(DEMO_ROOT / "data"),
        "TAXSUITE_PAPERLESS_URL": "http://127.0.0.1:9",  # nothing listens there: no real Paperless
    })
    return env


def sample_pdf(text: str) -> bytes:
    """A one-page PDF that says SAMPLE."""
    stream = f"BT /F1 20 Tf 72 720 Td (SAMPLE - not a real document) Tj 0 -30 Td /F1 14 Tf ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def seed() -> list[str]:
    """Fill the demo folders. Runs inside the demo environment only."""
    from . import config, extract, family, ifta, insights, perdiem, records, vault
    if not config.DEMO:
        raise RuntimeError("seed() only runs in demo mode.")
    problems: list[str] = []

    def check(msg):
        if isinstance(msg, str) and msg.lower().startswith(("enter", "pick", "unknown", "that", "choose")):
            problems.append(msg)

    settings = dict(config.DEFAULTS, vault=str(DEMO_ROOT / "TaxVault"), backup_dir=str(DEMO_ROOT / "backups"),
                    people=["Alex", "Sam"])
    config.save_settings(settings)
    year = vault.current_tax_year()
    last = year - 1
    for y in (last, year):
        vault.init_year(y)
    v = config.vault_path()
    for rel, label in [("01-Income/W-2/W-2 Example Freight LLC.pdf", "W-2 from Example Freight LLC"),
                       ("01-Income/1099-INT/1099-INT Sample Credit Union.pdf", "1099-INT, Sample Credit Union"),
                       ("02-Deductions/Mortgage-1098/1098 Demo Home Loans.pdf", "1098 mortgage interest"),
                       ("09-Farm/Feed/Feed receipt March.pdf", "Feed store receipt"),
                       ("10-Trucking/Fuel/Fuel receipt.pdf", "Diesel receipt")]:
        path = v / str(year) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(sample_pdf(label))

    def reading(box, label, value):
        return {"box": box, "label": label, "value": value, "amount": extract.parse_amount(value), "note": ""}

    for y, scale in ((last, 0.95), (year, 1.0)):
        extract.add_to_queue(y, 101, "W-2 Example Freight LLC", "W-2", [
            reading("1", "Wages, tips, other compensation", f"{52400 * scale:,.2f}"),
            reading("2", "Federal income tax withheld", f"{4820 * scale:,.2f}")], person="Alex")
        extract.add_to_queue(y, 102, "1099-INT Sample Credit Union", "1099-INT", [
            reading("1", "Interest income", f"{212.40 * scale:,.2f}")], person="Sam")
        extract.add_to_queue(y, 103, "1098 Demo Home Loans", "1098 Mortgage Interest", [
            reading("1", "Mortgage interest received", f"{6310.55 * scale:,.2f}")])
        for item in extract.load_queue(y):
            if y == last or item["form"] != "1098 Mortgage Interest":
                extract.review(y, item["id"], True)
    check(extract.add_by_hand(year, "Charity (cash)", "Church (sample)", "600.00", "Alex"))
    check(extract.add_by_hand(year, "Farm expense", "Hay, 40 bales (sample)", "320.00"))
    check(extract.add_by_hand(year, "Truck expense", "Tires (sample)", "1,180.00", "Alex"))

    check(family.add_renewal("CDL", "Class A CDL", "Alex", f"{year + 1}-01-28"))
    check(family.add_renewal("DOT medical card", "Medical card", "Alex", f"{year + 1}-06-30"))
    check(family.add_renewal("Farm insurance", "Farm policy", "Sam", f"{year + 1}-04-01"))
    for date, kind, item, change, qty, unit in [(f"{year}-03-12", "Livestock", "Angus calves", "Born", "4", "head"),
                                                (f"{year}-09-20", "Livestock", "Angus calves", "Sold", "2", "head"),
                                                (f"{year}-08-02", "Crop", "Hay", "Harvested", "120", "bales")]:
        check(family.add_farm(date, kind, item, change, qty, unit))

    truck = records.add_asset("Truck 1 (sample)", "Truck", f"{year - 3}-05-01", "68,000")
    check(truck)
    check(records.add_asset("Tractor (sample)", "Tractor", f"{year - 8}-04-15", "21,500"))
    assets = records.assets()
    if assets:
        check(records.add_service(assets[0]["id"], f"{year}-06-10", "412,300", "Oil and filters", "385.00"))
    check(records.add_2290("Truck 1", "1XKDEMO00000000001", f"{year}-07", "80000", "no", f"{year}-08-20"))
    check(records.add_payment(year, f"{year}-04-14", "1", "Federal", "900.00", "SAMPLE"))
    check(records.add_payment(year, f"{year}-06-13", "2", "Federal", "900.00", "SAMPLE"))

    for date, state, miles, gal in [(f"{year}-01-15", "OH", "410", "62.5"), (f"{year}-01-16", "PA", "296", "48"),
                                    (f"{year}-02-03", "IN", "188", "30"), (f"{year}-04-22", "OH", "530", "80.2"),
                                    (f"{year}-05-09", "KY", "264", "41"), (f"{year}-07-30", "PA", "355", "55"),
                                    (f"{year}-10-14", "OH", "602", "91.5"), (f"{year}-10-15", "WV", "143", "20"),
                                    (f"{year}-11-04", "PA", "388", "60.4")]:
        check(ifta.add_miles(date, "Truck 1", state, miles))
        check(ifta.add_fuel(date, "Truck 1", state, gal, f"{float(gal) * 3.9:.2f}", "Sample Fuel Stop"))
    check(perdiem.add_trip(year, f"{year}-01-15", f"{year}-01-18", "Columbus run (sample)"))
    check(perdiem.add_trip(year, f"{year}-04-22", f"{year}-04-24", "Louisville run (sample)"))
    check(insights.add_trip(year, f"{year}-03-02", "Business", "Farm supply store and back (sample)", "38"))
    _demo_receipts(year)
    return problems


class _SampleScans:
    """Stands in for Paperless in the demo: a few made-up receipt scans."""
    def __init__(self, year):
        self.docs = [
            {"id": 901, "title": "Scan 0412", "year": year, "content":
             f"PILOT TRAVEL CENTER (sample)\nZanesville, OH 43701\nDate: 10/14/{year}\nDIESEL 91.5 GAL\nTOTAL $356.76"},
            {"id": 902, "title": "Scan 0413", "year": year, "content":
             f"Rural King Supply (sample)\nMar 2, {year}\nHorse feed x4 72.00\nHay bale x10 60.00\nTotal 132.00"},
            {"id": 903, "title": "Scan 0414", "year": year, "content":
             f"Main Street Pharmacy (sample)\n{year}-06-21\nRx copay\nTotal 25.00"},
            {"id": 904, "title": "Scan 0415", "year": year, "content":
             f"CAT Scale (sample)\n04/22/{year}\nScale ticket\nTotal 14.50"},
        ]

    def untyped_documents(self, limit):
        return self.docs

    def get_document(self, doc_id):
        return {"document_type": None, "created": None, "custom_fields": []}

    def sort_document(self, *args, **kwargs):
        pass

    def restore_document(self, *args):
        pass


def _demo_receipts(year: int) -> None:
    from . import highlights, receipts
    receipts.auto_sort(asker=lambda text: None, client=_SampleScans(year))
    highlights.set_highlight(year, "doc:903", "red", "Can medical copays be deducted?", "Main Street Pharmacy receipt")
    highlights.set_highlight(year, "doc:901", "yellow", "Check gallons against the IFTA log", "Pilot fuel receipt")


def run(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="taxsuite demo")
    parser.add_argument("--lan", action="store_true", help="let other devices on the home network open it")
    parser.add_argument("--reset", action="store_true", help="start over with fresh sample data")
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(argv)
    from . import config, panel
    if not config.DEMO:
        os.execve(sys.executable, [sys.executable, "-m", "taxsuite.demo", *argv], demo_env())
    if args.reset and DEMO_ROOT.exists() and (DEMO_ROOT / "config" / "settings.json").exists():
        shutil.rmtree(DEMO_ROOT)  # only the demo folder, which holds made-up data
    if not (config.CONFIG_DIR / "settings.json").exists():
        problems = seed()
        for p in problems:
            print("Sample data note:", p)
    import json
    config._private_write(config.PANEL_AUTH, json.dumps(config.hash_password(PASSWORD)) + "\n")
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    print(f"Demo with made-up papers. Open  http://{'<this computer>' if args.lan else '127.0.0.1'}:{PORT}  "
          f"and sign in with the password  {PASSWORD}")
    print("Your real Tax Suite is not touched. Press Ctrl+C to stop the demo.")
    panel.serve(PORT, host)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
