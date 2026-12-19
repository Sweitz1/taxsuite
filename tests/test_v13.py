"""Run with:  python3 -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class V13Tests(unittest.TestCase):
    def run_py(self, code: str, env: dict) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)

    def test_demo_seed_stays_in_demo_folder(self):
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith("TAXSUITE_")}
            env["HOME"] = home
            env["PYTHONPATH"] = str(ROOT / "src")
            code = ("import os; from taxsuite import demo; os.environ.update(demo.demo_env());"
                    "import importlib, taxsuite.config as c; importlib.reload(c); assert c.DEMO;"
                    "from taxsuite import extract, vault; print(demo.seed());"
                    "print(len(extract.load_queue(vault.current_tax_year())))")
            p = self.run_py(code, env)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout.splitlines()[0], "[]")  # every sample entry was accepted
            self.assertEqual(p.stdout.splitlines()[1], "11")  # 4 read + 3 by hand + 4 sorted receipts
            self.assertFalse((Path(home) / ".config" / "taxsuite").exists())
            self.assertFalse((Path(home) / "TaxVault").exists())
            self.assertTrue((Path(home) / ".local" / "share" / "taxsuite-demo" / "TaxVault").is_dir())

    def test_demo_never_starts_containers(self):
        env = dict(os.environ, TAXSUITE_DEMO="1", PYTHONPATH=str(ROOT / "src"))
        p = self.run_py("from taxsuite import stack, backup; print(stack.up(), stack.down(), backup.paperless_export())", env)
        self.assertEqual(p.stdout.strip(), "1 1 False", p.stderr)

    def test_doctor_report_has_no_secrets(self):
        with tempfile.TemporaryDirectory() as cfg:
            env = dict(os.environ, TAXSUITE_CONFIG=cfg, TAXSUITE_DATA=cfg + "/data",
                       TAXSUITE_PAPERLESS_URL="http://127.0.0.1:9", PYTHONPATH=str(ROOT / "src"))
            code = ("from taxsuite import config, doctor; config.ensure_secrets();"
                    "pw = config.read_env(config.PAPERLESS_SECRETS)['PAPERLESS_ADMIN_PASSWORD'];"
                    "text, fails = doctor.report(); assert pw not in text; print(fails > 0, 'Tax Suite self-check' in text)")
            p = self.run_py(code, env)
            self.assertEqual(p.stdout.strip(), "True True", p.stderr)


if __name__ == "__main__":
    unittest.main()
