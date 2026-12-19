"""Run with:  python3 -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, devices  # noqa: E402

LIST = """device `airscan:w1:Brother MFC-L2750DW' is a WSD Brother MFC-L2750DW ip=192.168.1.40
device `airscan:e0:Brother MFC-L2750DW' is a eSCL Brother MFC-L2750DW ip=192.168.1.40
"""
OPTS = """  Scan mode:
    --mode Color|Gray [Color]
    --source Flatbed|ADF|ADF Duplex [Flatbed]
"""


def jpeg(path):
    from PIL import Image
    Image.new("L", (850, 1100), 255).save(path, "JPEG")


class FakeRun:
    def __init__(self, pages=3):
        self.pages, self.calls = pages, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        out = ""
        if cmd[:2] == ["scanimage", "-L"]:
            out = LIST
        elif "-A" in cmd:
            out = OPTS
        elif cmd[0] == "scanimage":
            batch = next((c for c in cmd if c.startswith("--batch=")), None)
            if batch:
                for i in range(1, self.pages + 1):
                    jpeg(batch[8:] % i)
            else:
                jpeg(cmd[cmd.index("-o") + 1])
        elif cmd[:2] == ["lpstat", "-e"]:
            out = "Brother_MFC_L2750DW\n"
        return subprocess.CompletedProcess(cmd, 0 if self.pages or cmd[0] != "scanimage" else 7, out,
                                           "" if self.pages else "scanimage: Document feeder out of documents")


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        settings = {**config.DEFAULTS, "vault": self.tmp.name}
        config.load_settings = lambda: dict(settings)
        self.inbox = Path(self.tmp.name) / "00-Inbox"
        self.saved = (devices.can_scan, devices.can_print)

    def tearDown(self):
        config.load_settings = self.old
        devices.can_scan, devices.can_print = self.saved
        self.tmp.cleanup()

    def test_find_scanners_prefers_escl(self):
        devices.can_scan = lambda: True
        found = devices.find_scanners(runner=FakeRun())
        self.assertEqual(found[0]["device"], "airscan:e0:Brother MFC-L2750DW")
        self.assertEqual(devices.sources("x", runner=FakeRun()), ["Flatbed", "ADF", "ADF Duplex"])

    def test_scan_stack_of_receipts_one_pdf_each(self):
        try:
            import img2pdf  # noqa: F401
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("img2pdf/Pillow not installed")
        run = FakeRun(pages=3)
        r = devices.scan("airscan:e0:B", "ADF", 300, "Gray", separate=True, runner=run)
        self.assertEqual((r["pages"], len(r["files"])), (3, 3))
        self.assertTrue(all((self.inbox / f).read_bytes().startswith(b"%PDF") for f in r["files"]))
        self.assertIn("--source", run.calls[0])
        r = devices.scan("airscan:e0:B", "ADF Duplex", 300, "Gray", separate=False, runner=FakeRun(pages=4))
        self.assertEqual((r["pages"], len(r["files"])), (4, 1))
        r = devices.scan("airscan:e0:B", "Flatbed", 9999, "Rainbow", runner=FakeRun(pages=1))
        self.assertEqual(r["pages"], 1)

    def test_empty_feeder_and_no_scanner(self):
        r = devices.scan("airscan:e0:B", "ADF", runner=FakeRun(pages=0))
        self.assertIn("paper in the feeder", r["message"])
        self.assertIn("Pick a scanner", devices.scan("", "ADF")["message"])

    def test_canon_pixma(self):
        devices.can_scan = lambda: True
        listing = ("device `pixma:MG7700_192.168.1.50' is a CANON Canon PIXMA TR8600 Series multi-function peripheral\n"
                   "device `airscan:e0:Canon TR8600 series' is a eSCL Canon TR8600 series ip=192.168.1.50\n")
        run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, listing, "")  # noqa: E731
        found = devices.find_scanners(runner=run)
        self.assertEqual([d["device"][:6] for d in found], ["airsca", "pixma:"])
        srcs = ["Flatbed", "Automatic Document Feeder", "ADF Duplex"]
        self.assertEqual(devices.default_source(srcs), "Automatic Document Feeder")
        self.assertTrue(devices.is_feeder("Automatic Document Feeder"))
        self.assertFalse(devices.is_feeder("Flatbed"))
        try:
            import img2pdf  # noqa: F401
        except ImportError:
            self.skipTest("img2pdf not installed")
        fake = FakeRun(pages=2)
        r = devices.scan("pixma:MG7700", "Automatic Document Feeder", separate=True, runner=fake)
        self.assertEqual(r["pages"], 2)
        self.assertTrue(any(c.startswith("--batch=") for c in fake.calls[0]))

    def test_print(self):
        devices.can_print = lambda: True
        run = FakeRun()
        self.assertIn("Sent", devices.print_file("/tmp/x.pdf", "Brother_MFC_L2750DW", runner=run))
        self.assertIn("sides=two-sided-long-edge", run.calls[-1])
        self.assertIn("not found", devices.print_file("/tmp/x.pdf", "Other", runner=FakeRun()))


if __name__ == "__main__":
    unittest.main()
