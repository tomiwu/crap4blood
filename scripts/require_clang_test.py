#!/usr/bin/env python3
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "require-clang.sh"


def fake_tool(directory, name, body):
    path = Path(directory) / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def run_with_clang_version(version, machine="x86_64", vendor="clang"):
    """Run the script with a fake clang and a fake uname. `vendor` is the first words of `clang --version`."""
    with tempfile.TemporaryDirectory() as tmp:
        fake_tool(tmp, "clang", f'case "$1" in --version) echo "{vendor} version {version}" ;; *) echo "{version}" ;; esac')
        fake_tool(tmp, "uname", f'echo "{machine}"')
        env = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}")
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True).returncode


class RequireClangTest(unittest.TestCase):
    def check(self, machine, vendor, accepted, rejected):
        for version in accepted:
            with self.subTest(machine=machine, vendor=vendor, version=version):
                self.assertEqual(run_with_clang_version(version, machine, vendor), 0)
        for version in rejected:
            with self.subTest(machine=machine, vendor=vendor, version=version):
                self.assertNotEqual(run_with_clang_version(version, machine, vendor), 0)

    def test_linux_x86_64_needs_clang_16(self):
        self.check("x86_64", "Ubuntu clang", ["16", "19.1.7"], ["15.0.0"])

    def test_linux_arm64_needs_clang_18(self):
        self.check("aarch64", "Ubuntu clang", ["18", "19.1.7"], ["16.0.0", "17.0.6"])

    def test_macos_arm64_needs_apple_clang_17(self):
        self.check("arm64", "Apple clang", ["17.0.0", "18.0.0"], ["16.0.0"])

    def test_macos_arm64_with_another_clang_needs_clang_18(self):
        self.check("arm64", "Homebrew clang", ["18.1.8"], ["17.0.6"])

    def test_rejects_unreadable_versions(self):
        self.check("x86_64", "clang", [], ["abc", ""])


if __name__ == "__main__":
    unittest.main()
