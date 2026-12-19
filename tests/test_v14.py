"""Run with:  python3 -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CODE = r'''
import os, sys, zipfile, hashlib
from taxsuite import demo
os.environ.update(demo.demo_env())
from taxsuite import config, preparer, summary, vault
summary.html_to_pdf = lambda p: (None, None)          # keep the test fast: no LibreOffice
summary.make_packet = lambda y: {"html": "", "pdf": None, "error": None}
demo.seed()
y = vault.current_tax_year()
bad = config.vault_path() / str(y) / "03-Receipts" / "broken.pdf"
bad.parent.mkdir(parents=True, exist_ok=True)
bad.write_bytes(b"%PDF-1.4 nonsense")
from taxsuite import paperless
w2 = next((config.vault_path() / str(y) / "01-Income" / "W-2").iterdir())
md5 = hashlib.md5(w2.read_bytes()).hexdigest()
paperless.document_details = lambda year: {md5: {"paperless_id": 7, "title": "Example Freight W-2", "type": "W-2",
    "tax_year": y, "payer": "Example Freight LLC", "people": ["Alex"], "tags": [], "date": f"{y + 1}-01-20",
    "added": f"{y + 1}-01-22", "pages": 1, "original_name": "scan001.pdf"}}
r = preparer.build(y)
again = preparer.build(y)
assert r["file"] != again["file"], "a second packet must not overwrite the first"
with zipfile.ZipFile(r["file"]) as z:
    names = z.namelist()
    sums = dict(line.split("  ", 1)[::-1] for line in z.read("SHA256SUMS.txt").decode().splitlines())
    for name, digest in sums.items():
        assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
    amounts = z.read("spreadsheets/approved-amounts.csv").decode("utf-8-sig")
    import json
    meta = json.loads(z.read("documents.json"))
    w2row = next(d for d in meta["documents"] if d["paperless_id"] == 7)
    assert w2row["payer"] == "Example Freight LLC" and w2row["people"] == "Alex", w2row
    assert all(len(d["sha256"]) == 64 for d in meta["documents"])
    assert "documents.csv" in names
print(r["in_pdf"], len(r["skipped"]), f"TaxPacket-{y}.pdf" in names,
      any(n.endswith("broken.pdf") for n in names), "52400.00" in amounts, "6310.55" not in amounts)
'''


class V14Tests(unittest.TestCase):
    def test_packet(self):
        try:
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf not installed")
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith("TAXSUITE_")}
            env.update(HOME=home, PYTHONPATH=str(ROOT / "src"))
            p = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr)
            # 5 sample PDFs in the PDF, the broken one only in the ZIP, pending 1098 left out
            self.assertEqual(p.stdout.strip(), "5 1 True True True True")


if __name__ == "__main__":
    unittest.main()
