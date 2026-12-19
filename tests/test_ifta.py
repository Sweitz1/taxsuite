"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, ifta  # noqa: E402


class IftaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        config.load_settings = lambda: {**config.DEFAULTS, "vault": self.tmp.name}

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()

    def test_quarter_report(self):
        self.assertEqual(ifta.add_miles("2025-02-03", "T1", "oh", "600"), "Added 600.0 miles in OH.")
        ifta.add_miles("2025-02-03", "T1", "PA", "400", "350")
        ifta.add_miles("2025-04-01", "T1", "PA", "999")  # next quarter
        ifta.add_fuel("2025-02-03", "T1", "OH", "100")
        ifta.add_fuel("2025-02-04", "T1", "PA", "60", "250.00", "Pilot")
        self.assertEqual(ifta.add_miles("2025-02-03", "T1", "ZZ", "1"), "Pick a state or province.")
        self.assertEqual(ifta.add_miles("2025-02-03", "T1", "OH", "10", "20"),
                         "Taxable miles must be a number no larger than the total miles.")
        rep = ifta.ifta_report(2025, 1)
        self.assertEqual(rep["total_miles"], 1000.0)
        self.assertEqual(rep["mpg"], 6.25)
        rows = {r["jurisdiction"]: r for r in rep["rows"]}
        self.assertEqual(rows["OH"]["taxable_gallons"], 96.0)
        self.assertEqual(rows["OH"]["net_gallons"], -4.0)
        self.assertEqual(rows["PA"]["taxable_gallons"], 56.0)
        self.assertEqual(rows["PA"]["net_gallons"], -4.0)
        self.assertEqual(rep["due"], "2025-04-30")

    def test_irp_spans_years_and_trucks(self):
        ifta.add_miles("2024-08-10", "T1", "NY", "300")
        ifta.add_miles("2025-03-01", "T1", "NJ", "100")
        ifta.add_miles("2025-03-01", "T2", "NJ", "500")
        ifta.add_miles("2025-07-01", "T1", "NJ", "999")  # after the period
        start, end = ifta.default_irp_period(2025)
        rep = ifta.irp_report(start, end, "T1")
        self.assertEqual(rep["total_miles"], 400.0)
        self.assertEqual({r["jurisdiction"]: r["percent"] for r in rep["rows"]}, {"NJ": 25.0, "NY": 75.0})
        self.assertEqual(ifta.trucks(2025), ["T1", "T2"])
        files = ifta.save_reports(2025, "T1")
        self.assertIn("ifta-2025-Q1-T1.csv", files)
        self.assertTrue(any(f.startswith("irp-miles-2024-07-01_to_2025-06-30") for f in files))

    def test_remove_keeps_line(self):
        ifta.add_fuel("2025-05-05", "T1", "IN", "50")
        entry = ifta.load(2025, "fuel")[0]
        self.assertEqual(ifta.remove(2025, "fuel", entry["id"]), "Removed.")
        self.assertEqual(ifta.ifta_report(2025, 2)["total_gallons"], 0)
        self.assertEqual(len(ifta.load(2025, "fuel")), 1)

    def test_quarter_dates(self):
        self.assertEqual(ifta.quarter_dates(2025, 4), (datetime.date(2025, 10, 1), datetime.date(2025, 12, 31)))


if __name__ == "__main__":
    unittest.main()
