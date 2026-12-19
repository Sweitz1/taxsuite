"""Run with:  python3 -m unittest discover -s tests"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from taxsuite import config, filing, hermes, receipts  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

SKILLS = ROOT / "share" / "hermes-skills" / "taxsuite"


def read(name):
    return (SKILLS / name / "SKILL.md").read_text()


class SkillTests(unittest.TestCase):
    def test_every_skill_has_frontmatter_and_ground_rules(self):
        names = sorted(p.name for p in SKILLS.iterdir() if p.is_dir())
        self.assertGreaterEqual(len(names), 7)
        for n in names:
            text = read(n)
            m = re.match(r"---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(m, n)
            self.assertIn(f"name: {n}\n", m.group(1))
            self.assertRegex(m.group(1), r"description: .{20,}")
            self.assertIn("Never ask for passwords", text)
            self.assertLess(len(text), 24000)  # Hermes warns above about 24k characters
            if yaml:
                self.assertEqual(yaml.safe_load(m.group(1))["name"], n)

    def test_skills_match_the_app(self):
        rec = read("taxsuite-receipts")
        for t in receipts.RULES:
            self.assertIn(t, rec)
        due = read("taxsuite-deadlines")
        for month, day, what, who in filing.DEADLINES:
            self.assertIn(what.split(",")[0].lower(), due.lower(), what)
        self.assertIn(filing.DEADLINES_CHECKED, due)

    @unittest.skipUnless(yaml, "PyYAML not installed")
    def test_hermes_config_points_at_skills(self):
        data = yaml.safe_load(hermes.config_text(config.DEFAULTS))
        self.assertEqual(data["skills"]["external_dirs"], [str(config.SHARE / "hermes-skills")])
        self.assertNotIn("terminal", data["platform_toolsets"]["cli"])
        self.assertIn("skills", data["platform_toolsets"]["cli"])


if __name__ == "__main__":
    unittest.main()
