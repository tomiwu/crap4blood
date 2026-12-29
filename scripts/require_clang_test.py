#!/usr/bin/env python3
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "require-clang.sh"


def run_with_clang_version(version):
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp) / "clang"
        fake.write_text(f'#!/bin/sh\necho "{version}"\n', encoding="utf-8")
        fake.chmod(0o755)
        env = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}")
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True).returncode


class RequireClangTest(unittest.TestCase):
    def test_accepts_clang_16_or_later(self):
        self.assertEqual(run_with_clang_version("16"), 0)
        self.assertEqual(run_with_clang_version("19.1.7"), 0)

    def test_rejects_old_or_unreadable_versions(self):
        for version in ("15.0.0", "abc", ""):
            with self.subTest(version=version):
                self.assertNotEqual(run_with_clang_version(version), 0)


if __name__ == "__main__":
    unittest.main()
