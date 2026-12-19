"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, filing, summary  # noqa: E402

PDF = b"%PDF-1.4 test"


class V12Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        settings = {**config.DEFAULTS, "vault": self.tmp.name}
        config.load_settings = lambda: dict(settings)
        self.old_token = filing.FAMILY_TOKEN
        filing.FAMILY_TOKEN = Path(self.tmp.name) / "token"

    def tearDown(self):
        config.load_settings = self.old
        filing.FAMILY_TOKEN = self.old_token
        self.tmp.cleanup()

    def test_deadlines_move_off_weekends(self):
        # 2027-01-31 is a Sunday, so the IFTA and W-2 dates move to Monday
        due = filing.upcoming(datetime.date(2027, 1, 20), 15)
        self.assertTrue(due)
        self.assertTrue(all(d["due"] == datetime.date(2027, 2, 1) for d in due))
        self.assertTrue(filing.deadline_reminders(datetime.date(2027, 1, 20)))

    def test_family_link_on_off(self):
        self.assertFalse(filing.token_ok("anything"))
        token = filing.new_family_token()
        self.assertTrue(filing.token_ok(token))
        self.assertFalse(filing.token_ok(token + "x"))
        self.assertEqual(filing.FAMILY_TOKEN.stat().st_mode & 0o777, 0o600)
        filing.family_link_off()
        self.assertFalse(filing.token_ok(token))

    def test_family_upload_checks_files(self):
        files = [("../../evil.pdf", PDF), ("fake.pdf", b"#!/bin/sh"), ("run.sh", b"x"), ("receipt.jpg", b"\xff\xd8\xff\xe0")]
        self.assertEqual(filing.save_to_inbox(files, prefix="from Mary", check_content=True), 2)
        names = sorted(p.name for p in (Path(self.tmp.name) / "00-Inbox").iterdir())
        self.assertEqual(names, ["from Mary - evil.pdf", "from Mary - receipt.jpg"])
        filing.save_to_inbox([("evil.pdf", PDF)], prefix="from Mary")
        self.assertIn("from Mary - evil (1).pdf", [p.name for p in (Path(self.tmp.name) / "00-Inbox").iterdir()])

    def test_ready_folder_copies_never_overwrites(self):
        year = Path(self.tmp.name) / "2025"
        (year / "01-Income" / "W-2").mkdir(parents=True)
        (year / "01-Income" / "W-2" / "w2.pdf").write_bytes(PDF)
        work = year / "08-Workpapers"
        work.mkdir()
        (work / "summary-2025.html").write_text("<p>sum</p>")
        fake = {"html": str(work / "summary-2025.html"), "pdf": None, "error": "no LibreOffice"}
        with mock.patch.object(summary, "make_packet", return_value=fake):
            r = filing.prepare(2025)
            self.assertEqual(r["copied"], 2)
            dest = filing.ready_folder(2025)
            self.assertEqual((dest / "01-Income" / "W-2" / "w2.pdf").read_bytes(), PDF)
            (dest / "01-Income" / "W-2" / "w2.pdf").write_bytes(b"%PDF my notes")
            r = filing.prepare(2025)
            self.assertEqual(r["copied"], 1)  # original copied again under a new name
            self.assertEqual((dest / "01-Income" / "W-2" / "w2.pdf").read_bytes(), b"%PDF my notes")
            self.assertTrue((dest / "01-Income" / "W-2" / "w2 (1).pdf").exists())
            self.assertEqual(filing.prepare(2025)["copied"], 0)

    def test_docuseal_is_a_switch(self):
        self.assertFalse(config.DEFAULTS["docuseal"])
        text = (Path(__file__).resolve().parents[1] / "share" / "compose" / "docker-compose.yml").read_text()
        self.assertIn("docuseal/docuseal:3.4.3", text)
        self.assertIn('profiles: ["docuseal"]', text)


if __name__ == "__main__":
    unittest.main()
