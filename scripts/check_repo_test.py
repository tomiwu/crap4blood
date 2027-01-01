#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import ROOT, MAX_COMMENT_LINES, check_blood_rules, check_production_comments, check_e2e_wiring, check_env_sets, check_fixtures, check_self_crap, check_text, job_text, scan_blood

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

    def test_production_code_must_not_read_pwd(self):
        read = 'namespace crap4blood\nlet p = std.sys.Env.var("PWD")'
        self.assertTrue(check_text("src/main.blood", read))
        self.assertTrue(check_text("src/lcov.blood", 'namespace crap4blood\nlet n = "PWD"'))
        self.assertEqual(check_text("src/main_tests.blood", read), [])
        self.assertEqual(check_text("src/main.blood", "namespace crap4blood\n// no PWD here\n"), [])
        self.assertEqual(check_text("README.md", read), [])

    def test_e2e_python_must_not_set_path(self):
        bad = 'env = {"PATH": "/usr/bin"}'
        self.assertTrue(check_text("scripts/e2e_pwd.py", bad))
        self.assertEqual(check_text("scripts/e2e_pwd.py", 'env = dict(os.environ)'), [])
        self.assertEqual(check_text("scripts/other.py", bad), [])

    def test_a_test_must_set_only_variables_that_src_reads(self):
        test = 'test "t" {\n    std.sys.Env.Test.set("PWD", "/")\n}'
        self.assertEqual(check_env_sets({"src/main_tests.blood": test, "src/main.blood": "namespace crap4blood"}),
                         ["src/main_tests.blood: a test sets the environment variable PWD, but src/ does not read it"])
        read = 'let p = std.sys.Env.var("PWD")'
        self.assertEqual(check_env_sets({"src/main_tests.blood": test, "src/main.blood": read}), [])
        self.assertEqual(check_env_sets({"src/main_tests.blood": read, "src/main.blood": test}), [])

    def test_only_main_provides_handlers(self):
        main_fn = "namespace crap4blood\npub fn main() -> u8 {\n    provide { std.sys.Host } { run_main() }\n}\n"
        self.assertEqual(check_blood_rules("src/main.blood", main_fn), [])
        self.assertTrue(check_blood_rules("src/main.blood", main_fn.replace("fn main", "fn other")))
        inner = "    provide { std.sys.Host } { x() }\n"
        for item in ["layer L: S {\n", 'test "t" {\n', "impl T for S {\n    fn main() {\n"]:
            with self.subTest(item=item):
                self.assertTrue(check_blood_rules("src/main.blood", f"{main_fn}{item}{inner}}}\n"))
        self.assertTrue(check_blood_rules("src/score.blood", main_fn))
        self.assertTrue(check_text("src/score.blood", main_fn))
        self.assertEqual(check_blood_rules("src/score.blood", 'let a = "provide { x }" // provide'), [])

    def test_a_test_must_not_provide_a_real_handler(self):
        fake = "provide { std.sys.MemFs, std.sys.Stdio.Capture } { run() }"
        self.assertEqual(check_blood_rules("src/main_tests.blood", fake), [])
        for real in ["std.sys.Host", "std.sys.SystemFs"]:
            with self.subTest(real=real):
                self.assertTrue(check_blood_rules("src/main_tests.blood", f"provide {{ {real} }} {{ run() }}"))

    def test_comment_lines_have_a_maximum_for_each_file(self):
        self.assertEqual(
            MAX_COMMENT_LINES,
            {
                "src/score.blood": 2,
                "src/report.blood": 1,
                "src/lcov.blood": 4,
                "src/outline.blood": 2,
                "src/ranges.blood": 8,
                "src/main.blood": 3,
            },
        )
        text = "// a\nlet x = 1 // b\n// c\n"
        self.assertTrue(check_blood_rules("src/score.blood", text))
        self.assertEqual(check_blood_rules("src/score.blood", "// a\nlet x = 1 // b\n"), [])
        self.assertTrue(check_blood_rules("src/report.blood", "// a\n// b\n"))
        self.assertTrue(check_blood_rules("src/outline.blood", "// a\n// b\n// c\n"))
        self.assertEqual(check_blood_rules("src/outline.blood", "// a\n// b\n"), [])
        self.assertTrue(check_blood_rules("src/lcov.blood", "// a\n" * 5))
        self.assertEqual(check_blood_rules("src/lcov.blood", "// a\n" * 4), [])
        self.assertTrue(check_blood_rules("src/ranges.blood", "// a\n" * 9))
        self.assertEqual(check_blood_rules("src/ranges.blood", "// a\n" * 8), [])
        self.assertEqual(check_blood_rules("src/other.blood", text), [])
        self.assertTrue(check_blood_rules("src/main.blood", "// a\n" * 4))
        self.assertEqual(check_blood_rules("src/main.blood", "// a\n" * 3), [])

    def test_production_code_has_a_maximum_of_comment_lines(self):
        self.assertTrue(check_production_comments({"src/a.blood": "// a\n" * 11, "src/b.blood": "// b\n" * 10}))
        self.assertEqual(check_production_comments({"src/a.blood": "// a\n" * 10, "src/b.blood": "// b\n" * 10}), [])
        self.assertEqual(check_production_comments({"src/a.blood": "x", "src/a_tests.blood": "// a\n" * 30}), [])

    def test_scanner_ignores_slashes_in_literals(self):
        text = 'let a = "//"\nlet b = r#"//"x"#\nlet c = \'"\'\nlet d = "${f("//")}//"\nlet e = \'\\\'\'\n// real\n'
        code, lines = scan_blood(text)
        self.assertEqual(lines, {5})
        self.assertNotIn("//", code)
        self.assertEqual(len(code.splitlines()), len(text.splitlines()))
        self.assertEqual(scan_blood('let s = "a${"}"}b" // c')[1], {0})
        self.assertEqual(scan_blood('let s = "//" // c')[1], {0})

    def test_the_repository_follows_the_blood_rules(self):
        for path in ["src/score.blood", "src/report.blood", "src/main.blood", "src/main_tests.blood"]:
            with self.subTest(path=path):
                self.assertEqual(check_blood_rules(path, (ROOT / path).read_text(encoding="utf-8")), [])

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

    def test_self_crap_runs_the_crap4blood_binary(self):
        script = (ROOT / "scripts/self-crap.sh").read_text(encoding="utf-8")
        self.assertEqual(check_self_crap(script, set()), [])
        self.assertTrue(check_self_crap('exec python3 scripts/other.py\n', set()))
        self.assertTrue(check_self_crap(script + "python3 x\n", set()))
        self.assertTrue(check_self_crap(script, {"scripts/bootstrap_crap.py"}))

    def test_e2e_scripts_must_run_in_precommit_and_ci(self):
        pre = "bash scripts/e2e.sh x\nbash scripts/e2e-bloodwork.sh x\n"
        ci = CI_TEXT
        both = {"e2e.sh", "e2e-bloodwork.sh"}
        self.assertEqual(check_e2e_wiring(both, pre, ci), [])
        self.assertTrue(check_e2e_wiring(both, "bash scripts/e2e.sh x\n", ci))
        self.assertTrue(check_e2e_wiring({"e2e-new.sh"}, pre, ci))
        self.assertTrue(check_e2e_wiring(both, pre, ci.replace("scripts/e2e-bloodwork.sh", "scripts/other.sh")))

    def test_e2e_bloodwork_needs_bloodwork_in_the_test_job(self):
        pre = "bash scripts/e2e-bloodwork.sh x\n"
        ci = CI_TEXT
        test_job = job_text(ci, "test")
        self.assertIn("scripts/e2e-bloodwork.sh", test_job)
        self.assertNotIn("scripts/e2e-bloodwork.sh", job_text(ci, "build"))
        moved = ci.replace(test_job, test_job.replace("scripts/install-bloodwork.sh", "scripts/none.sh"))
        self.assertTrue(check_e2e_wiring({"e2e-bloodwork.sh"}, pre, moved))


if __name__ == "__main__":
    unittest.main()
