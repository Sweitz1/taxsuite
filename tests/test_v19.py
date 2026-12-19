"""Version 1.9: memory caps, USB backups (restic), phone alerts, State field, trip import.

Run with:  python3 -m unittest discover -s tests
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, ifta, notify, receipts, restic, trips  # noqa: E402

TODAY = datetime.date(2026, 12, 19)
FUEL = """LOVE'S TRAVEL STOP #512
4200 I-40 East
Amarillo, TX 79118
Store ID 55512
Date: 10/14/2026
DIESEL #2   112.400 GAL @ 3.799
TOTAL     $427.01"""

# Two made-up square "states" side by side: XA from lon -100 to -99, XB from -99 to -98 (lat 35 to 36).
KML = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Placemark><name>Texas</name><ExtendedData><SchemaData><SimpleData name="STUSPS">TX</SimpleData></SchemaData></ExtendedData>
<Polygon><outerBoundaryIs><LinearRing><coordinates>-100,35,0 -99,35,0 -99,36,0 -100,36,0 -100,35,0</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
<Placemark><name>Oklahoma</name><MultiGeometry>
<Polygon><outerBoundaryIs><LinearRing><coordinates>-99,35 -98,35 -98,36 -99,36 -99,35</coordinates></LinearRing></outerBoundaryIs></Polygon>
</MultiGeometry></Placemark>
</Document></kml>"""


def gpx(points):
    pts = "".join(f'<trkpt lat="{la}" lon="{lo}"><time>{t}</time></trkpt>' for la, lo, t in points)
    return f'<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{pts}</trkseg></trk></gpx>'.encode()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        self.settings = {**config.DEFAULTS, "vault": self.tmp.name, "auto_sort_ai": False, "timezone": "UTC"}
        config.load_settings = lambda: dict(self.settings)

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()


class MemoryTests(unittest.TestCase):
    def test_every_container_has_a_cap(self):
        text = (ROOT / "share/compose/docker-compose.yml").read_text()
        services = text.split("services:", 1)[1]
        self.assertEqual(services.count("image:"), services.count("mem_limit:"))
        for key in config.MEMORY_LIMITS:
            self.assertIn(key, text)

    def test_services_and_ai_are_capped(self):
        self.assertIn("MemoryMax=", (ROOT / "share/systemd/taxsuite-panel@.service").read_text())
        self.assertIn("MemoryMax=", (ROOT / "share/systemd/taxsuite-backup@.service").read_text())
        helper = (ROOT / "share/taxsuite-helper").read_text()
        self.assertIn("max=4500M", helper)
        self.assertIn("ollama-tuning-full", (ROOT / "share/sudoers-taxsuite").read_text())
        self.assertIn("memory-cgroup)", helper)
        self.assertEqual(subprocess.run(["sh", "-n", str(ROOT / "share/taxsuite-helper")]).returncode, 0)

    def test_doctor_reports_memory(self):
        from taxsuite import doctor
        parts = [r[1] for r in doctor.memory_checks()]
        self.assertIn("Swap", parts)
        self.assertIn("Memory caps (containers)", parts)


class StateTests(Base):
    def test_state_and_gallons(self):
        self.assertEqual(receipts.find_state(FUEL)[0], "TX")
        self.assertEqual(receipts.find_gallons(FUEL)[0], "112.400")
        self.assertIsNone(receipts.find_state("Store ID 12345\nTOTAL OK\nnothing"))
        self.assertEqual(receipts.find_state("Flying J\nCalgary, AB T2E 7H7")[0], "AB")
        self.assertAlmostEqual(float(receipts.find_gallons("378.54 L diesel")[0]), 100.0, places=1)

    def test_sorted_fuel_receipt_waits_on_ifta_page(self):
        calls = {}

        class Client:
            def untyped_documents(self, limit):
                return [{"id": 7, "title": "Loves Amarillo", "content": FUEL, "year": 2026}]

            def get_document(self, doc_id):
                return {"document_type": None, "created": None, "custom_fields": []}

            def sort_document(self, doc_id, type_name, date, year, state=""):
                calls["sort"] = (type_name, date, year, state)

            def restore_document(self, doc_id, before):
                calls["restore"] = True

        old_seen = receipts.SEEN
        receipts.SEEN = Path(self.tmp.name) / "seen.json"
        try:
            receipts.auto_sort(client=Client(), today=TODAY)
            self.assertEqual(calls["sort"], ("Truck - Fuel Receipt", "2026-10-14", 2026, "TX"))
            waiting = ifta.pending_fuel(2026)
            self.assertEqual((waiting[0]["jurisdiction"], waiting[0]["gallons"]), ("TX", "112.400"))
            self.assertEqual(ifta.load(2026, "fuel"), [])  # nothing counted before the owner checks it
            msg = ifta.accept_fuel(2026, waiting[0]["id"], "2026-10-14", "Truck 1", "TX", "112.4", "427.01")
            self.assertTrue(msg.startswith("Added"), msg)
            self.assertEqual(ifta.load(2026, "fuel")[0]["gallons"], "112.400")
            self.assertEqual(ifta.pending_fuel(2026), [])
            self.assertIn("already", ifta.accept_fuel(2026, waiting[0]["id"], "2026-10-14", "T", "TX", "1", ""))
        finally:
            receipts.SEEN = old_seen

    def test_undo_skips_fuel_suggestion(self):
        ifta.suggest_fuel(2026, 9, "Pilot", "2026-03-01", "OH", "90.000", "300.00")
        ifta.skip_fuel_suggestion(2026, 9)
        self.assertEqual(ifta.pending_fuel(2026), [])


class NotifyTests(Base):
    def setUp(self):
        super().setUp()
        self.settings.update({"ntfy_on": True, "ntfy_topic": notify.new_topic()})
        self.old_sent = notify.SENT
        notify.SENT = Path(self.tmp.name) / "sent.json"

    def tearDown(self):
        notify.SENT = self.old_sent
        super().tearDown()

    def test_topic_is_long_and_valid(self):
        self.assertTrue(notify.TOPIC_RE.fullmatch(self.settings["ntfy_topic"]))
        self.assertGreaterEqual(len(self.settings["ntfy_topic"]), 30)

    def test_send_posts_plain_headers(self):
        seen = {}

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout):
            seen.update(url=req.full_url, title=req.get_header("Title"), body=req.data)
            return Resp()
        self.assertTrue(notify.send("Due in 3 days", "Form 2290", 4, "date", self.settings, opener=opener))
        self.assertTrue(seen["url"].startswith("https://ntfy.sh/taxsuite-"))
        self.assertEqual(seen["body"], b"Form 2290")
        off = {**self.settings, "ntfy_on": False}
        self.assertFalse(notify.send("x", "y", settings=off, opener=opener))

    def test_check_sends_each_alert_once(self):
        sent = []

        def sender(title, message, priority, tags):
            sent.append((title, message))
            return True
        now = datetime.datetime(2027, 4, 1, 10, 0)  # 14 days before April 15
        first = notify.check(now, sender=sender, counter=lambda y: 3)
        self.assertTrue(any(t.startswith("Due in 14 days") for t in first))
        self.assertIn("6 item(s) to check", first)  # this year and last year
        self.assertEqual(notify.check(now, sender=sender, counter=lambda y: 3), [])
        for title, message in sent:  # no amounts or file paths in any alert
            self.assertNotIn("$", title + message)
            self.assertNotIn("/home", title + message)


class FakeRestic:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        assert kw["env"]["RESTIC_PASSWORD_FILE"]
        args = cmd[3:]
        if args[0] == "init":
            Path(cmd[2], "config").write_text("x")
        out = ""
        if args[0] == "backup":
            out = json.dumps({"message_type": "summary", "snapshot_id": "abcdef1234", "data_added": 2_500_000,
                              "total_files_processed": 42})
        if args[0] == "snapshots":
            out = json.dumps([{"short_id": "abcdef12", "time": "2026-12-19T02:31:00", "tags": ["nightly"]}])
        return subprocess.CompletedProcess(cmd, 1 if self.fail else 0, out, "Fatal: wrong password" if self.fail else "")


class ResticTests(Base):
    def setUp(self):
        super().setUp()
        self.saved = (restic.PASSWORD_FILE, restic.STATUS, restic.installed, config.save_settings,
                      config.write_logins_file)
        restic.PASSWORD_FILE = Path(self.tmp.name) / "restic-password"
        restic.STATUS = Path(self.tmp.name) / "restic-status.json"
        restic.installed = lambda: True
        config.save_settings = lambda s: self.settings.update(s)
        config.write_logins_file = lambda p: None
        self.drive = Path(self.tmp.name) / "USB"
        self.drive.mkdir()

    def tearDown(self):
        (restic.PASSWORD_FILE, restic.STATUS, restic.installed, config.save_settings,
         config.write_logins_file) = self.saved
        super().tearDown()

    def test_setup_then_nightly(self):
        run = FakeRestic()
        made = restic.setup(str(self.drive), runner=run)
        self.assertTrue(made["created"] and made["new_password"])
        self.assertEqual(oct(restic.PASSWORD_FILE.stat().st_mode & 0o777), "0o600")
        self.assertEqual(self.settings["restic_repo"], str(self.drive / "TaxSuite-restic"))
        again = restic.setup(str(self.drive), runner=run)
        self.assertFalse(again["created"] or again["new_password"])
        st = restic.nightly(self.settings, runner=run)
        self.assertTrue(st["ok"], st)
        self.assertEqual((st["snapshot"], st["added_mb"]), ("abcdef12", 2.5))
        self.assertIn("forget", [c[3] for c in run.calls])
        self.assertNotIn(restic.password(), json.dumps(run.calls))  # never on the command line

    def test_missing_drive_is_reported_not_raised(self):
        restic.PASSWORD_FILE.write_text("pw\n")
        self.settings["restic_repo"] = str(self.drive / "gone")
        st = restic.nightly(self.settings, runner=FakeRestic())
        self.assertFalse(st["ok"])
        self.assertIn("not plugged in", st["error"])

    def test_restic_failure_is_reported(self):
        restic.setup(str(self.drive), runner=FakeRestic())
        st = restic.nightly(self.settings, runner=FakeRestic(fail=True))
        self.assertEqual((st["ok"], st["error"]), (False, "Fatal: wrong password"))


class TripTests(Base):
    def setUp(self):
        super().setUp()
        self.old_preview = trips.PREVIEW
        trips.PREVIEW = Path(self.tmp.name) / "preview.json"

    def tearDown(self):
        trips.PREVIEW = self.old_preview
        super().tearDown()

    def test_csv(self):
        data = b"Date,State,Miles,Truck\n2026-03-02,TX,210.5,T1\n2026-03-02,Oklahoma,99\n03/03/2026,ok,51\nbad,line,\n"
        r = trips.read_csv(data)
        self.assertEqual(r["rows"], [{"date": "2026-03-02", "jurisdiction": "OK", "miles": 99.0},
                                     {"date": "2026-03-02", "jurisdiction": "TX", "miles": 210.5},
                                     {"date": "2026-03-03", "jurisdiction": "OK", "miles": 51.0}])
        self.assertEqual(r["skipped"], [5])
        with self.assertRaises(trips.TripError):
            trips.read_csv(b"a,b\n1,2\n")

    def test_gpx_splits_miles_by_state(self):
        states = trips.load_states(KML)
        self.assertEqual(sorted(s[0] for s in states), ["OK", "TX"])
        pts = [(35.5, -99.8 + i * 0.2, f"2026-03-02T1{i}:00:00Z") for i in range(9)]  # from -99.8 to -98.2
        pts.append((35.5, 50.0, "2026-03-02T19:59:00Z"))  # a GPS jump across the world is not counted
        r = trips.read_gpx(gpx(pts), states=states)
        by = {row["jurisdiction"]: row["miles"] for row in r["rows"]}
        self.assertEqual(set(by), {"TX", "OK"})
        self.assertEqual(r["gaps"], 1)
        self.assertAlmostEqual(r["total"], trips._miles((35.5, -99.8), (35.5, -98.2)), delta=0.3)

    def test_outside_the_map_is_kept_apart(self):
        states = trips.load_states(KML)
        r = trips.read_gpx(gpx([(45.0, -75.0, ""), (45.0, -74.9, "")]), day="2026-05-01", states=states)
        self.assertEqual(r["rows"], [])
        self.assertEqual(r["outside"][0]["jurisdiction"], trips.UNKNOWN)

    def test_preview_then_add(self):
        trips.save_preview({**trips.read_csv(b"date,state,miles\n2026-03-02,TX,100\n"), "file": "eld.csv"})
        msg = trips.accept_preview("Truck 1")
        self.assertIn("100.0 miles", msg)
        self.assertEqual(ifta.load(2026, "miles")[0]["trip"], "Imported from eld.csv")
        self.assertIsNone(trips.load_preview())

    def test_download_map_reads_before_keeping(self):
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("cb_2025_us_state_20m.kml", KML)

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        old = (trips.MAP_DIR, trips.MAP_FILE)
        trips.MAP_DIR = Path(self.tmp.name) / "maps"
        trips.MAP_FILE = trips.MAP_DIR / "us-states.kml"
        try:
            trips.download_map(opener=lambda url, timeout: Resp(buf.getvalue()))
            self.assertTrue(trips.have_map())
        finally:
            trips.MAP_DIR, trips.MAP_FILE = old


if __name__ == "__main__":
    unittest.main()


class EditionTests(unittest.TestCase):
    def test_editions(self):
        from taxsuite import backup, hermes
        self.assertEqual(config.suggested_edition(119.0), "full")
        self.assertEqual(config.suggested_edition(62.5), "light")
        full = config.apply_edition(dict(config.DEFAULTS), "full")
        self.assertEqual((full["edition"], full["assistant_model"], full["docuseal"]), ("full", "qwen3.5:4b", True))
        self.assertIn(full["assistant_model"], hermes.MODELS)
        self.assertIn(full["ollama_model"], hermes.MODELS)
        self.assertEqual(backup.keep_auto(full), 14)
        self.assertEqual(backup.keep_auto(config.apply_edition(full, "light")), 7)
        self.assertFalse(full["docassemble"])  # still off: 8 GB of memory either way
        with self.assertRaises(ValueError):
            config.apply_edition(full, "huge")

    def test_setup_flag_skips_the_question(self):
        from taxsuite import cli
        s = cli.choose_edition(type("A", (), {"edition": "full"})(), dict(config.DEFAULTS))
        self.assertEqual(s["edition"], "full")
        self.assertEqual(cli.tuning_action(s), "ollama-tuning-full")


class PrinterCareTests(unittest.TestCase):
    def test_ink_levels_from_cups(self):
        from taxsuite import devices
        out = ("copies=1 marker-colors=#000000,#00FFFF,#FF00FF,#FFFF00 marker-levels=70,-1,12,55 "
               "marker-names=Black,Cyan,Magenta,Yellow printer-make-and-model='Canon TR8600 series'\n")
        saved = devices.can_print
        devices.can_print = lambda: True
        try:
            inks = devices.ink_levels("Canon", runner=lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
        finally:
            devices.can_print = saved
        self.assertEqual([(i["name"], i["level"]) for i in inks], [("Black", 70), ("Magenta", 12), ("Yellow", 55)])

    def test_test_page_is_one_letter_page(self):
        try:
            import img2pdf  # noqa: F401
            import PIL  # noqa: F401
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("img2pdf/Pillow/pypdf not installed")
        from taxsuite import devices
        with tempfile.TemporaryDirectory() as tmp:
            pdf = devices.test_page_pdf(Path(tmp) / "t.pdf")
            page = PdfReader(str(pdf)).pages[0]
            self.assertEqual((round(float(page.mediabox.width)), round(float(page.mediabox.height))), (612, 792))


class ModelDownloadTests(unittest.TestCase):
    def test_ollama_errors_are_explained(self):
        import io
        import urllib.error
        from taxsuite import stack
        saved = stack.urllib.request.urlopen
        try:
            def refused(*a, **k):
                raise urllib.error.URLError("Connection refused")
            stack.urllib.request.urlopen = refused
            with self.assertRaises(stack.ModelError) as ctx:
                stack.pull_model("lfm3:1.7b", dict(config.DEFAULTS))
            self.assertIn("assistant-setup", str(ctx.exception))

            def missing(req, timeout):
                raise urllib.error.HTTPError(req.full_url, 500, "x", {}, io.BytesIO(b'{"error":"file does not exist"}'))
            stack.urllib.request.urlopen = missing
            with self.assertRaises(stack.ModelError) as ctx:
                stack.pull_model("nope:1b", dict(config.DEFAULTS))
            self.assertEqual(str(ctx.exception), "file does not exist")
        finally:
            stack.urllib.request.urlopen = saved


class YearsBackTests(unittest.TestCase):
    def test_seven_years_back(self):
        from taxsuite import vault
        years = vault.recent_years()
        self.assertEqual(len(years), 8)
        self.assertEqual(years[0] - years[-1], 7)
        old = datetime.date(TODAY.year - 6, 3, 1)
        self.assertEqual(receipts.find_date(f"Date: {old:%m/%d/%Y}\nTotal 5.00", TODAY)[0], old.isoformat())
