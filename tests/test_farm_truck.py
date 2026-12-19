"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, extract, perdiem, vault  # noqa: E402

G = """CCC-1099-G  2025  Certain Government Payments
1 Unemployment compensation $ 0.00   2 State or local income tax refunds $ 0.00
7 Agriculture payments $ 3,450.00"""
PATR = """1099-PATR Taxable Distributions Received From Cooperatives
1 Patronage dividends $ 212.40  2 Nonpatronage distributions $ 0.00
4 Federal income tax withheld $ 0.00"""
MISC = """1099-MISC  1 Rents $ 1,800.00  2 Royalties $ 0.00  3 Other income $ 0.00
9 Crop insurance proceeds $ 2,000.00"""


def boxes(form, text):
    return {r["box"]: r["value"] for r in extract.read_form(form, text)}


class FarmTruckTests(unittest.TestCase):
    def test_farm_forms(self):
        self.assertEqual(boxes("1099-G", G)["7"], "3,450.00")
        self.assertEqual(boxes("1099-PATR", PATR), {"1": "212.40", "2": "0.00", "4": "0.00"})
        m = boxes("1099-MISC", MISC)
        self.assertEqual((m["1"], m["9"]), ("1,800.00", "2,000.00"))

    def test_days(self):
        d = datetime.date
        self.assertEqual(perdiem.days(d(2025, 3, 1), d(2025, 3, 5), 2025), (3, 2))
        self.assertEqual(perdiem.days(d(2025, 3, 1), d(2025, 3, 1), 2025), (0, 1))
        self.assertEqual(perdiem.days(d(2024, 12, 30), d(2025, 1, 2), 2025), (1, 1))

    def test_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = config.load_settings
            config.load_settings = lambda: {**config.DEFAULTS, "vault": tmp}
            try:
                vault.init_year(2025)
                self.assertTrue((Path(tmp) / "2025/10-Trucking/IFTA").is_dir())
                self.assertEqual(perdiem.add_trip(2025, "2025-03-01", "2025-03-05", "Chicago"), "Trip added.")
                self.assertEqual(perdiem.add_trip(2025, "2025-03-05", "2025-03-01", "x"),
                                 "The return date is before the leaving date.")
                self.assertEqual(perdiem.totals(2025), {"full": 3, "partial": 2, "trips": 1})
                trip_id = perdiem.load(2025)[0]["id"]
                self.assertEqual(perdiem.remove_trip(2025, trip_id), "Trip removed.")
                self.assertEqual(perdiem.totals(2025)["trips"], 0)
            finally:
                config.load_settings = old


if __name__ == "__main__":
    unittest.main()
