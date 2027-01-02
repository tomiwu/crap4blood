#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_pins import (
    BLOODWORK_PINS, CHECKSUM_PINS, ROOT, VERSION_PINS, apply_pins, current_pins, next_action, plan, version_key,
)

OLD_COMMIT = "64d0f8ae65b8fe1141298f7d316a8340973706ba"
NEW_COMMIT = "a" * 40
MANIFEST = 'Package {\n    name: "x"\n    toolchain: "0.0.30"\n}\n'
ACTION = "steps:\n  - uses: anomalyco/blood/.github/actions/setup-blood@v0.0.30\n    env:\n      WINDOWS_BLOOD_VERSION: 0.0.30\n"
CONTAINER = (
    "# Blood 0.0.30, verified against the release checksums.\n"
    "ARG BLOOD_VERSION=0.0.30\nARG BLOOD_SHA256_X86_64=" + "1" * 64 + "\nARG BLOOD_SHA256_ARM64=" + "2" * 64 + "\n"
)
README = "## Requirements\n\n- Blood 0.0.30\n- Clang 16\n"
INSTALL = f"COMMIT={OLD_COMMIT}\nwork=x\n"
TEXTS = {
    "package.blood": MANIFEST,
    "tests/sample/package.blood": MANIFEST,
    ".github/actions/setup-blood/action.yml": ACTION,
    ".sandcastle/Containerfile": CONTAINER,
    "README.md": README,
    "scripts/install-bloodwork.sh": INSTALL,
}


class UpdatePinsTest(unittest.TestCase):
    def test_reads_the_current_pins(self):
        self.assertEqual(current_pins(TEXTS), ("0.0.30", OLD_COMMIT))
        self.assertRaises(ValueError, current_pins, {})

    def test_versions_compare_as_numbers(self):
        self.assertLess(version_key("0.0.9"), version_key("0.0.30"))
        self.assertLess(version_key("0.9.0"), version_key("0.10.0"))
        self.assertRaises(ValueError, version_key, "0.1.0-rc1")

    def test_plan_names_the_branch_after_the_new_pins(self):
        same = plan(("0.0.30", OLD_COMMIT), ("0.0.30", OLD_COMMIT))
        self.assertEqual(same, {"changed": "false"})
        self.assertEqual(plan(("0.0.30", OLD_COMMIT), ("0.0.29", OLD_COMMIT)), {"changed": "false"})
        blood = plan(("0.0.30", OLD_COMMIT), ("0.0.31", OLD_COMMIT))
        self.assertEqual(blood, {
            "changed": "true", "blood": "0.0.31", "bloodwork": OLD_COMMIT,
            "blood_changed": "true", "bloodwork_changed": "false", "branch": "deps/blood-0.0.31",
        })
        work = plan(("0.0.30", OLD_COMMIT), ("0.0.30", NEW_COMMIT))
        self.assertEqual(work["branch"], "deps/blood-0.0.30-bloodwork-aaaaaaa")
        self.assertEqual((work["blood_changed"], work["bloodwork_changed"]), ("false", "true"))
        both = plan(("0.0.30", OLD_COMMIT), ("0.0.31", NEW_COMMIT))
        self.assertEqual(both["branch"], "deps/blood-0.0.31-bloodwork-aaaaaaa")
        self.assertRaises(ValueError, plan, ("0.0.30", OLD_COMMIT), ("0.0.30", "main"))

    def test_next_action_opens_a_pull_request_when_only_the_branch_exists(self):
        self.assertEqual(next_action(False, False, False), "current")
        self.assertEqual(next_action(True, True, True), "exists")
        self.assertEqual(next_action(True, True, False), "exists")
        self.assertEqual(next_action(True, False, True), "open")
        self.assertEqual(next_action(True, False, False), "create")

    def test_apply_changes_every_blood_pin(self):
        out = apply_pins(TEXTS, blood="0.0.31", x86_sha="3" * 64, arm_sha="4" * 64)
        self.assertIn('toolchain: "0.0.31"', out["package.blood"])
        self.assertIn('toolchain: "0.0.31"', out["tests/sample/package.blood"])
        self.assertIn("setup-blood@v0.0.31", out[".github/actions/setup-blood/action.yml"])
        self.assertIn("WINDOWS_BLOOD_VERSION: 0.0.31\n", out[".github/actions/setup-blood/action.yml"])
        container = out[".sandcastle/Containerfile"]
        for line in ["# Blood 0.0.31, verified", "ARG BLOOD_VERSION=0.0.31", "X86_64=" + "3" * 64, "ARM64=" + "4" * 64]:
            self.assertIn(line, container)
        self.assertIn("- Blood 0.0.31\n- Clang 16", out["README.md"])
        self.assertEqual(out["scripts/install-bloodwork.sh"], INSTALL)
        self.assertNotIn("0.0.30", "".join(out[path] for path in VERSION_PINS))

    def test_apply_changes_blood_and_bloodwork_together(self):
        out = apply_pins(TEXTS, blood="0.0.31", x86_sha="3" * 64, arm_sha="4" * 64, bloodwork=NEW_COMMIT)
        self.assertIn('toolchain: "0.0.31"', out["package.blood"])
        self.assertEqual(out["scripts/install-bloodwork.sh"], f"COMMIT={NEW_COMMIT}\nwork=x\n")

    def test_apply_changes_the_bloodwork_commit_only(self):
        out = apply_pins(TEXTS, bloodwork=NEW_COMMIT)
        self.assertEqual(out["scripts/install-bloodwork.sh"], f"COMMIT={NEW_COMMIT}\nwork=x\n")
        self.assertEqual({p: t for p, t in out.items() if p != "scripts/install-bloodwork.sh"},
                         {p: t for p, t in TEXTS.items() if p != "scripts/install-bloodwork.sh"})

    def test_apply_skips_a_manifest_without_a_pin(self):
        texts = {**TEXTS, "tests/sample/package.blood": 'Package {\n    name: "x"\n}\n'}
        out = apply_pins(texts, blood="0.0.31", x86_sha="3" * 64, arm_sha="4" * 64)
        self.assertEqual(out["tests/sample/package.blood"], texts["tests/sample/package.blood"])

    def test_apply_fails_when_a_pin_is_missing(self):
        self.assertRaises(ValueError, apply_pins, {**TEXTS, "README.md": "no pin\n"}, blood="0.0.31",
                          x86_sha="3" * 64, arm_sha="4" * 64)
        self.assertRaises(ValueError, apply_pins, {**TEXTS, "scripts/install-bloodwork.sh": ""}, bloodwork=NEW_COMMIT)

    def test_apply_fails_when_the_windows_pin_is_missing(self):
        path = ".github/actions/setup-blood/action.yml"
        texts = {**TEXTS, path: ACTION.replace("WINDOWS_BLOOD_VERSION", "OTHER")}
        self.assertRaises(ValueError, apply_pins, texts, blood="0.0.31", x86_sha="3" * 64, arm_sha="4" * 64)

    def test_apply_needs_both_checksums_and_a_real_commit(self):
        self.assertRaises(ValueError, apply_pins, TEXTS, blood="0.0.31")
        self.assertRaises(ValueError, apply_pins, TEXTS, blood="0.0.31", x86_sha="3" * 64, arm_sha="bad")
        self.assertRaises(ValueError, apply_pins, TEXTS, bloodwork="main")

    def test_the_repository_has_every_pin(self):
        paths = {*VERSION_PINS, *CHECKSUM_PINS, *BLOODWORK_PINS}
        texts = {path: (ROOT / path).read_text(encoding="utf-8") for path in paths}
        version, commit = current_pins(texts)
        out = apply_pins(texts, blood=version, x86_sha="0" * 64, arm_sha="0" * 64, bloodwork=commit)
        self.assertEqual(out[".github/actions/setup-blood/action.yml"], texts[".github/actions/setup-blood/action.yml"])


if __name__ == "__main__":
    unittest.main()
