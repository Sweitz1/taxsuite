"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import ai, config, extract, highlights, receipts  # noqa: E402

TODAY = datetime.date(2026, 12, 19)
FUEL = """PILOT TRAVEL CENTER #412
Columbus OH
Date: 10/14/2026  Time 06:12
DIESEL #2   91.500 GAL @ 3.899
SUBTOTAL 356.76
TAX 0.00
TOTAL     $356.76
Thank you"""
FEED = """Rural King Supply
Mar 2, 2026
Horse feed 50 lb x4   72.00
Hay bale x10          60.00
Sub-Total 132.00
Sales tax 0.00
Total 132.00"""
DYED = "Co-op Energy\n2026-05-04\nDyed diesel 120 gal\nTotal Due 402.10"
LETTER = "Dear owner, your parking permit renewal is attached. Sincerely, the City."
TIE = "Pharmacy and toll plaza\n01/05/2026\nTotal 10.00"


class FakeClient:
    def __init__(self, docs):
        self.docs = docs
        self.state = {d["id"]: {"document_type": None, "created": "2027-01-03", "custom_fields": []} for d in docs}
        self.sorted = {}

    def untyped_documents(self, limit):
        return [d for d in self.docs if self.state[d["id"]]["document_type"] is None]

    def get_document(self, doc_id):
        return dict(self.state[doc_id])

    def sort_document(self, doc_id, type_name, date, year, state=""):
        self.sorted[doc_id] = (type_name, date, year)
        self.state[doc_id] = {"document_type": type_name, "created": date, "custom_fields": [{"field": 1, "value": year}]}

    def restore_document(self, doc_id, before):
        self.state[doc_id] = dict(before)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        settings = {**config.DEFAULTS, "vault": self.tmp.name, "auto_sort_ai": False}
        config.load_settings = lambda: dict(settings)
        self.old_seen = receipts.SEEN
        receipts.SEEN = Path(self.tmp.name) / "seen.json"

    def tearDown(self):
        config.load_settings = self.old
        receipts.SEEN = self.old_seen
        self.tmp.cleanup()

    def test_rules(self):
        r = receipts.classify(FUEL, TODAY)
        self.assertEqual((r["type"], r["date"], r["total"]), ("Truck - Fuel Receipt", "2026-10-14", "356.76"))
        r = receipts.classify(FEED, TODAY)
        self.assertEqual((r["type"], r["date"], r["total"]), ("Farm - Feed", "2026-03-02", "132.00"))
        self.assertEqual(receipts.classify(DYED, TODAY)["type"], "Farm - Fuel")
        self.assertIsNone(receipts.classify(LETTER, TODAY)["type"])  # no total: not treated as a receipt
        self.assertIsNone(receipts.classify(TIE, TODAY)["type"])  # unsure: left for the AI or the owner
        self.assertEqual(receipts.find_date("Printed 2031-01-01, sold 12/30/25", TODAY)[0], "2025-12-30")
        for t in receipts.RULES:
            self.assertIn(t, ai.RECEIPT_TYPES)

    def test_auto_sort_files_by_receipt_date_and_waits_for_amount(self):
        docs = [{"id": 1, "title": "scan 1", "content": FUEL, "year": 2027},
                {"id": 2, "title": "scan 2", "content": LETTER, "year": 2027},
                {"id": 3, "title": "scan 3", "content": TIE, "year": 2026}]
        client = FakeClient(docs)
        r = receipts.auto_sort(client=client, today=TODAY)
        self.assertEqual((r["sorted"], r["not_receipts"], r["unsure"]), (1, 1, 1))
        self.assertEqual(client.sorted[1], ("Truck - Fuel Receipt", "2026-10-14", 2026))  # scanned in 2027, filed 2026
        item = next(i for i in extract.load_queue(2026) if i["id"] == "ai1")
        self.assertEqual((item["status"], item["value"]), ("pending", "356.76"))
        self.assertEqual(extract.income_summary(2026, "deduction"), [])  # nothing counted before approval
        snip = receipts.receipts(2026)[0]["snippet"]
        self.assertIn("<mark>356.76</mark>", highlights.marked(snip["text"], snip["marks"]))
        self.assertEqual(receipts.auto_sort(client=client, today=TODAY)["looked_at"], 0)  # never twice
        self.assertIn("Undone", receipts.undo(2026, 1, client=client))
        self.assertIsNone(client.state[1]["document_type"])
        self.assertEqual(receipts.receipts(2026), [])
        self.assertEqual(receipts.auto_sort(client=client, today=TODAY)["looked_at"], 0)  # undone stays unsorted

    def test_ai_fallback(self):
        client = FakeClient([{"id": 5, "title": "odd", "content": TIE, "year": 2026}])
        asker = lambda text: {"category": "Receipt - Medical", "total": "10.00", "date": "2026-01-05"}  # noqa: E731
        r = receipts.auto_sort(asker=asker, client=client, today=TODAY)
        self.assertEqual(r["sorted"], 1)
        self.assertEqual(client.sorted[5][0], "Receipt - Medical")
        self.assertEqual(receipts.receipts(2026)[0]["how"], "local AI")

    def test_highlights(self):
        self.assertEqual(highlights.reminders(2026), [])
        highlights.set_highlight(2026, "doc:1", "red", "Is this deductible?", "Fuel receipt")
        highlights.set_highlight(2026, "item:x", "yellow", "", "W-2 box 1")
        highlights.set_highlight(2026, "item:y", "green", "", "ok")
        self.assertEqual([h["key"] for h in highlights.open_items(2026)], ["doc:1", "item:x"])
        self.assertEqual(len(highlights.reminders(2026)), 2)
        highlights.set_highlight(2026, "doc:1", "", "", "")
        self.assertEqual(len(highlights.open_items(2026)), 1)
        self.assertEqual(highlights.marked("<b>5.00</b>", [(3, 7)]), "&lt;b&gt;<mark>5.00</mark>&lt;/b&gt;")


if __name__ == "__main__":
    unittest.main()
