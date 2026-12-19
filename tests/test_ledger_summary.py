"""Run with:  python3 -m unittest discover -s tests"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, extract, ledger, summary, vault  # noqa: E402

# The shape of GnuCash's "Export Transactions to CSV" (made-up numbers).
GNUCASH = '''Date,Transaction ID,Number,Description,Notes,Commodity/Currency,Void Reason,Action,Memo,Full Account Name,Account Name,Amount With Sym,Amount Num.,Value With Sym,Value Num.,Reconcile,Reconcile Date,Rate/Price
01/15/2025,abc,,Paycheck,,CURRENCY::USD,,,,Assets:Checking,Checking,"$2,000.00","2,000.00","$2,000.00","2,000.00",n,,1.00
,,,,,,,,,Income:Salary,Salary,"-$2,000.00","-2,000.00","-$2,000.00","-2,000.00",n,,1.00
03/02/2025,def,,Pharmacy,,CURRENCY::USD,,,,Expenses:Medical,Medical,$45.10,45.10,$45.10,45.10,n,,1.00
,,,,,,,,,Assets:Checking,Checking,-$45.10,-45.10,-$45.10,-45.10,n,,1.00
12/31/2024,ghi,,Old year,,CURRENCY::USD,,,,Expenses:Medical,Medical,$99.00,99.00,$99.00,99.00,n,,1.00
'''

MORTGAGE = """1 Mortgage interest received from payer(s)/borrower(s) $ 8,912.44
2 Outstanding mortgage principal $ 210,000.00
5 Mortgage insurance premiums $ 0.00
10 Other  Real estate taxes 3,104.00"""


class LedgerTests(unittest.TestCase):
    def test_totals_signs_and_years(self):
        totals, skipped = ledger.read_export(GNUCASH, 2025)
        self.assertEqual(totals, {"Income:Salary": -2000.0, "Expenses:Medical": 45.10})
        self.assertEqual(skipped, 1)

    def test_rejects_other_csv(self):
        with self.assertRaises(ValueError):
            ledger.read_export("a,b\n1,2\n", 2025)


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        config.load_settings = lambda: {**config.DEFAULTS, "vault": self.tmp.name}
        vault.init_year(2025, Path(self.tmp.name))

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()

    def test_deductions_and_packet(self):
        r = extract.read_form("1098 Mortgage Interest", MORTGAGE)
        self.assertEqual({x["box"]: x["value"] for x in r}, {"1": "8,912.44", "5": "0.00", "10": "3,104.00"})
        extract.add_to_queue(2025, 3, "Bank 1098", "1098 Mortgage Interest", r)
        extract.review(2025, "p3-1098 Mortgage Interest-1", True)
        self.assertEqual(extract.add_by_hand(2025, "Charity (cash)", "Food bank", "150"), "Added.")
        self.assertEqual(extract.add_by_hand(2025, "Nope", "x", "1"), "Pick a category.")
        ded = extract.income_summary(2025, "deduction")
        self.assertEqual([(g["form"], g["total"]) for g in ded],
                         [("1098 Mortgage Interest", 8912.44), (extract.BY_HAND, 150.0)])
        self.assertEqual(extract.income_summary(2025, "income"), [])
        hand_id = ded[1]["documents"][0]["id"]
        self.assertEqual(extract.remove_by_hand(2025, hand_id), "Removed.")
        self.assertEqual(len(extract.income_summary(2025, "deduction")), 1)

        self.assertEqual(ledger.save_upload(2025, "../x.csv", GNUCASH.encode()), "Saved x.csv.")
        page = summary.build_html(2025)
        self.assertIn("8,912.44", page)
        self.assertIn("Income:Salary", page)
        self.assertIn("2 amounts are still waiting", page)
        self.assertTrue((ledger.ledger_dir(2025) / "category-totals-2025.csv").exists())

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice not installed")
    def test_pdf(self):
        r = summary.make_packet(2025)
        self.assertIsNone(r["error"])
        self.assertTrue(Path(r["pdf"]).read_bytes().startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
