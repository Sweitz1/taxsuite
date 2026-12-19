"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, ifta, perdiem, records, summary, vault  # noqa: E402

d = datetime.date


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        config.load_settings = lambda: {**config.DEFAULTS, "vault": self.tmp.name}

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()

    def test_2290_due_and_suspended_miles(self):
        self.assertEqual(records.f2290_due("2025-07"), d(2025, 8, 31))
        self.assertEqual(records.f2290_due("2025-12"), d(2026, 1, 31))
        self.assertEqual(records.period_of(d(2026, 3, 1)), 2025)
        self.assertEqual(records.add_2290("T1", "1xkyd49x0lj123456", "2025-07", "V", "agricultural"), "Saved.")
        self.assertEqual(records.add_2290("T1", "", "July", "V", "no"), "Enter the month first used like 2025-07.")
        ifta.add_miles("2025-09-01", "T1", "IA", "4000")
        ifta.add_miles("2026-02-01", "T1", "IA", "2100")
        st = records.f2290_status(d(2025, 8, 1))[0]
        self.assertEqual((st["miles"], st["limit"], st["due"]), (6100.0, 7500, "2025-08-31"))
        self.assertIn("Not filed yet", st["note"])
        self.assertIn("6,100 of 7,500", st["note"])
        self.assertEqual(records.set_schedule1(st["id"], "2025-08-20"), "Saved the Schedule 1 date.")
        ifta.add_miles("2026-03-01", "T1", "IA", "2000")
        self.assertIn("Went over", records.f2290_status(d(2026, 3, 2))[0]["note"])

    def test_equipment(self):
        self.assertEqual(records.add_asset("Peterbilt 579", "Truck", "2021-05-10", "85,000"), "Saved.")
        self.assertEqual(records.add_asset("", "Truck", "2021-05-10", "1"),
                         "Give it a name, like Peterbilt 579 or John Deere 5075E.")
        a = records.assets()[0]
        self.assertEqual(records.add_service(a["id"], "2025-03-01", "412000", "Oil", "310.50"), "Saved.")
        self.assertEqual(records.add_service("nope", "2025-03-01", "", "x", "1"), "Pick the truck or machine.")
        self.assertEqual(records.assets()[0]["service_total"], 310.5)
        self.assertIn("Saved the sale", records.sell_asset(a["id"], "2025-12-01", "60000"))

    def test_estimated(self):
        self.assertEqual(records.estimated_due_dates(2026)[0], (1, d(2026, 4, 15)))
        self.assertEqual(records.estimated_due_dates(2025)[1], (2, d(2025, 6, 16)))  # June 15, 2025 is a Sunday
        self.assertEqual(records.add_payment(2026, "2026-04-14", "1", "Federal", "1500"), "Saved.")
        self.assertEqual(records.payment_totals(2026), {"Federal": 1500.0, "State": 0.0})
        notes = records.reminders(d(2026, 6, 1))
        self.assertTrue(any("payment 2 for 2026" in n for n in notes))
        self.assertFalse(any("payment 1 for 2026" in n for n in notes))

    def test_perdiem_estimate_and_packet(self):
        perdiem.add_trip(2025, "2025-03-01", "2025-03-05", "Run")  # 3 full + 2 partial
        e = perdiem.estimate(2025)
        self.assertEqual(e["amount"], 3 * 80 + 2 * 60)
        self.assertEqual(perdiem.rate_for(d(2027, 10, 2)), None)
        vault.init_year(2025)
        self.assertIn("Truck driving: days away", summary.build_html(2025))


if __name__ == "__main__":
    unittest.main()
