"""Run with:  python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import vault  # noqa: E402


class VaultTests(unittest.TestCase):
    def test_every_document_type_maps_into_the_layout(self):
        for folder in vault.DOCUMENT_TYPES.values():
            top, *sub = folder.split("/")
            self.assertIn(top, vault.LAYOUT)
            if sub:
                self.assertIn(sub[0], vault.LAYOUT[top])

    def test_init_year_creates_folders_and_checklist(self):
        with tempfile.TemporaryDirectory() as d:
            root = vault.init_year(2025, Path(d))
            self.assertTrue((root / "01-Income" / "W-2").is_dir())
            self.assertTrue((root / "08-Workpapers" / "checklist.json").is_file())
            self.assertEqual(list((Path(d) / vault.INBOX).iterdir()), [])

    def test_sync_copies_checks_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            originals, dest = Path(d) / "orig", Path(d) / "vault"
            f = originals / "2025" / "01-Income" / "W-2" / "Acme.pdf"
            f.parent.mkdir(parents=True)
            f.write_bytes(b"one")
            (originals / "0000001.pdf").write_bytes(b"unfiled")
            r = vault.sync_from_paperless(dest, originals)
            self.assertEqual(r["copied"], ["2025/01-Income/W-2/Acme.pdf"])
            self.assertEqual(r["not_filed"], 1)
            self.assertEqual(vault.sync_from_paperless(dest, originals)["skipped"], 1)
            f.write_bytes(b"two")
            r = vault.sync_from_paperless(dest, originals)
            self.assertEqual(r["copied"], ["2025/01-Income/W-2/Acme (1).pdf"])
            self.assertEqual((dest / "2025/01-Income/W-2/Acme.pdf").read_bytes(), b"one")

    def test_filename_template_is_one_line(self):
        fmt = vault.paperless_filename_format()
        self.assertNotIn("\n", fmt)
        self.assertNotIn("'", fmt)  # it is single-quoted in paperless.env
        self.assertNotIn("$", fmt)  # docker compose would try to fill it in


if __name__ == "__main__":
    unittest.main()
