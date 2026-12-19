"""Run with:  python3 -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import config, docassemble, extract, hermes, interview  # noqa: E402

try:
    import yaml
except ImportError:  # PyYAML is optional for the tests
    yaml = None

BROKER = """Summary of 2025 proceeds, gains & losses
Short-term transactions  Total proceeds 4,120.00  Total cost basis 3,900.00  Wash sale loss disallowed 0.00
Long-term transactions   Total proceeds 10,000.50 Total cost basis 7,250.25  Wash sale loss disallowed 12.00
4 Federal income tax withheld 0.00"""


class V06Tests(unittest.TestCase):
    def test_1099b_adds_sections(self):
        r = {x["box"]: x for x in extract.read_form("1099-B", BROKER)}
        self.assertEqual(r["1d"]["value"], "14,120.50")
        self.assertEqual(r["1e"]["value"], "11,150.25")
        self.assertEqual(r["1g"]["value"], "12.00")
        self.assertIn("section totals", r["1d"]["note"])

    @unittest.skipUnless(yaml, "PyYAML not installed")
    def test_docassemble_yaml(self):
        docs = list(yaml.safe_load_all(docassemble.build_yaml()))
        fields = next(d for d in docs if d.get("continue button field") == "answers_done")["fields"]
        self.assertEqual(len(fields), len(interview.QUESTIONS))
        code = next(d["code"] for d in docs if "code" in d and "docs = []" in d["code"])
        compile(code, "interview", "exec")  # valid Python

    @unittest.skipUnless(yaml, "PyYAML not installed")
    def test_hermes_config_is_safe(self):
        data = yaml.safe_load(hermes.config_text(config.DEFAULTS))
        self.assertEqual(data["model"]["base_url"], "http://127.0.0.1:11434/v1")
        self.assertEqual(data["model"]["default"], "lfm3:1.7b")
        self.assertTrue(data["display"]["show_reasoning"])
        self.assertGreaterEqual(data["model"]["ollama_num_ctx"], 65536)
        for unsafe in ("terminal", "web", "file", "browser", "code_execution"):
            self.assertNotIn(unsafe, data["platform_toolsets"]["cli"])

    def test_hermes_backs_up_existing_config(self):
        with tempfile.TemporaryDirectory() as d:
            old = hermes.CONFIG
            hermes.CONFIG = Path(d) / "config.yaml"
            try:
                hermes.CONFIG.write_text("mine: 1\n")
                backup = hermes.write_config(config.DEFAULTS)
                self.assertEqual(Path(backup).read_text(), "mine: 1\n")
            finally:
                hermes.CONFIG = old

    def test_helper_rejects_unknown_actions(self):
        proc = subprocess.run(["sh", str(ROOT / "share" / "taxsuite-helper"), "rm"], capture_output=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
