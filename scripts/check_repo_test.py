#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import ROOT, check_fixtures, check_text

CI = ".github/workflows/ci.yml"
CI_TEXT = (ROOT / CI).read_text(encoding="utf-8")


class CheckRepoTest(unittest.TestCase):
    def test_detects_violations(self):
        fake = "_".join(["github", "pat", "A" * 30])
        self.assertTrue(check_text("a.md", fake))
        self.assertTrue(check_text(".sandcastle/.env", ""))
        self.assertTrue(check_text("a.md", "person" + "@" + "mail.test"))
        self.assertTrue(check_text("src/score.blood", "namespace crap4blood\nstd.sys.Fs.read_text(p)"))
        self.assertTrue(check_text(CI, "continue-on-error: true"))

    def test_accepts_clean_files(self):
        self.assertEqual(check_text("src/main.blood", "namespace crap4blood\nstd.sys.Fs.read_text(p)"), [])
        self.assertEqual(check_text(".sandcastle/.env.example", "GH_PAT_CRAP4BLOOD="), [])

    def test_ci_workflow_is_complete(self):
        self.assertEqual(check_text(CI, CI_TEXT), [])

    def test_ci_workflow_violations(self):
        for old, new in [
            ("  crap:\n", "  other:\n"),
            ("checkout@v7", "checkout@v6"),
            ("permissions:\n  contents: read\n", ""),
            ("    steps:\n", "    steps:\n      - if: always()\n"),
            ("blood lint", "blood lint || true"),
            ("        run: bash scripts/require-clang.sh\n", ""),
        ]:
            with self.subTest(old=old):
                self.assertTrue(check_text(CI, CI_TEXT.replace(old, new, 1)))

    def test_missing_fixture_is_detected(self):
        e2e = 'run "$fixtures/a.lcov" "$fixtures/none.lcov"'
        self.assertTrue(check_fixtures(e2e, set()))
        self.assertEqual(check_fixtures(e2e, {"tests/fixtures/a.lcov"}), [])


if __name__ == "__main__":
    unittest.main()
