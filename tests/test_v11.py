import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from taxsuite import config, hermes

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


class V11Tests(unittest.TestCase):
    def test_defaults_keep_fast_model_for_receipts(self):
        self.assertEqual(config.DEFAULTS["ollama_model"], "llama3.2:1b")
        self.assertEqual(config.DEFAULTS["assistant_model"], "lfm3:1.7b")
        self.assertIn("lfm3:1.7b", hermes.MODELS)

    @unittest.skipUnless(yaml, "PyYAML not installed")
    def test_chosen_assistant_model_goes_into_config(self):
        s = dict(config.DEFAULTS, assistant_model="llama3.2:3b")
        data = yaml.safe_load(hermes.config_text(s))
        self.assertEqual(data["model"]["default"], "llama3.2:3b")
        self.assertEqual(data["platform_toolsets"]["cli"], hermes.SAFE_TOOLSETS)

    def test_desktop_icons(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".local" / "share").mkdir(parents=True)
            with mock.patch.object(Path, "home", return_value=home), \
                 mock.patch.object(hermes, "binary", return_value="/usr/local/bin/hermes"):
                made = hermes.add_desktop_icons()
            self.assertEqual(len(made), 2)
            text = Path(made[0]).read_text()
            self.assertIn("Exec=/usr/local/bin/hermes desktop", text)
            self.assertTrue(Path(made[1]).stat().st_mode & 0o100)

    def test_no_icons_without_hermes(self):
        with mock.patch.object(hermes, "binary", return_value=None):
            self.assertEqual(hermes.add_desktop_icons(), [])


if __name__ == "__main__":
    unittest.main()
