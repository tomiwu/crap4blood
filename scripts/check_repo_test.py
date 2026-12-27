#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import check_text


class CheckRepoTest(unittest.TestCase):
    def test_detects_violations(self):
        fake = "_".join(["github", "pat", "A" * 30])
        self.assertTrue(check_text("a.md", fake))
        self.assertTrue(check_text(".sandcastle/.env", ""))
        self.assertTrue(check_text("a.md", "person" + "@" + "mail.test"))
        self.assertTrue(check_text("src/score.blood", "namespace crap4blood\nstd.sys.Fs.read_text(p)"))
        self.assertTrue(check_text(".github/workflows/ci.yml", "continue-on-error: true"))

    def test_accepts_clean_files(self):
        self.assertEqual(check_text("src/main.blood", "namespace crap4blood\nstd.sys.Fs.read_text(p)"), [])
        self.assertEqual(check_text(".sandcastle/.env.example", "GH_PAT_CRAP4BLOOD="), [])


if __name__ == "__main__":
    unittest.main()
