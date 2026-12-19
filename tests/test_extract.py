"""Run with:  python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, extract  # noqa: E402

# Made-up numbers in the shapes OCR produces.
W2_ROWS = """a Employee's social security number XXX-XX-1234   OMB No. 1545-0008
b Employer identification number (EIN) 12-3456789
1 Wages, tips, other compensation   2 Federal income tax withheld
52,345.67   6,240.00
3 Social security wages   4 Social security tax withheld
54,000.00   3,348.00
5 Medicare wages and tips   6 Medicare tax withheld
54,000.00   783.00
15 State  Employer's state ID number  16 State wages, tips, etc.  17 State income tax
NY 123456  52,345.67  2,100.55
Form W-2 Wage and Tax Statement 2025
1 Wages, tips, other compensation 52,345.67 2 Federal income tax withheld 6,240.00
"""

W2_INLINE_CONFLICT = """1 Wages, tips, other compensation $1,000.00
2 Federal income tax withheld $100.00
Copy C
1 Wages, tips, other compensation $1,000.00
2 Federal income tax withheld $180.00
2 Federal income tax withheld $100.00
"""

INT = """PAYER'S name Example Bank  OMB No. 1545-0112  2025
1 Interest income $ 412.19
2 Early withdrawal penalty $ 0.00
3 Interest on U.S. Savings Bonds and Treasury obligations $ 0.00
4 Federal income tax withheld $ 0.00
8 Tax-exempt interest $ 15.00"""

R = """1 Gross distribution 12,000.00 2a Taxable amount 12,000.00
2b Taxable amount not determined X  Total distribution
4 Federal income tax withheld 1,200.00"""


def box(results, b):
    return next((r for r in results if r["box"] == b), None)


class ReadTests(unittest.TestCase):
    def test_w2_label_rows_then_amount_rows(self):
        r = extract.read_form("W-2", W2_ROWS)
        self.assertEqual(box(r, "1")["value"], "52,345.67")
        self.assertEqual(box(r, "2")["value"], "6,240.00")
        self.assertEqual(box(r, "4")["value"], "3,348.00")
        self.assertEqual(box(r, "6")["value"], "783.00")
        self.assertEqual(box(r, "16")["value"], "52,345.67")
        self.assertEqual(box(r, "17")["value"], "2,100.55")
        self.assertEqual(box(r, "1")["amount"], 52345.67)
        self.assertEqual(box(r, "1")["note"], "")

    def test_disagreeing_copies_are_flagged(self):
        r = extract.read_form("W-2", W2_INLINE_CONFLICT)
        self.assertEqual(box(r, "2")["value"], "100.00")
        self.assertIn("180.00", box(r, "2")["note"])

    def test_1099_int(self):
        r = extract.read_form("1099-INT", INT)
        self.assertEqual(box(r, "1")["value"], "412.19")
        self.assertEqual(box(r, "4")["value"], "0.00")

    def test_1099_r_ignores_not_determined(self):
        r = extract.read_form("1099-R", R)
        self.assertEqual(box(r, "1")["value"], "12,000.00")
        self.assertEqual(box(r, "2a")["value"], "12,000.00")
        self.assertEqual(box(r, "4")["value"], "1,200.00")

    def test_ids_and_years_are_not_money(self):
        self.assertEqual(extract.read_form("W-2", "1 Wages, tips, other compensation 12-3456789 2025"), [])

    def test_parse_amount(self):
        self.assertEqual(extract.parse_amount("$1,234.50"), 1234.5)
        self.assertIsNone(extract.parse_amount("12abc"))


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        config.load_settings = lambda: {**config.DEFAULTS, "vault": self.tmp.name}

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()

    def test_queue_review_and_summary(self):
        found = extract.read_form("W-2", W2_ROWS)
        self.assertEqual(extract.add_to_queue(2025, 7, "Acme W-2", "W-2", found), len(found))
        self.assertEqual(extract.add_to_queue(2025, 7, "Acme W-2", "W-2", found), 0)  # no duplicates
        self.assertEqual(extract.review(2025, "p7-W-2-1", True, "52,345.76"), "Approved.")
        self.assertEqual(extract.review(2025, "p7-W-2-2", True, "abc"),
                         "That value is not an amount like 1234.56. Nothing was saved.")
        self.assertEqual(extract.review(2025, "p7-W-2-3", False), "Rejected.")
        self.assertEqual(extract.review(2025, "p7-W-2-3", True), "That item was already reviewed.")
        summary = extract.income_summary(2025)
        self.assertEqual([(g["box"], g["total"]) for g in summary], [("1", 52345.76)])
        item = next(i for i in extract.load_queue(2025) if i["id"] == "p7-W-2-1")
        self.assertEqual(item["corrected_from"], "52,345.67")


if __name__ == "__main__":
    unittest.main()
