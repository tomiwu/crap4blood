#!/usr/bin/env python3
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import (
    ROOT, MAX_COMMENT_LINES, PIN_FILES, check_blood_rules, check_e2e_wiring, check_env_sets, check_fixtures,
    check_production_comments, check_readme, check_required_checks, check_self_crap, check_text, check_version_pins,
    job_text, required_checks, scan_blood,
)

CI = ".github/workflows/ci.yml"
CI_TEXT = (ROOT / CI).read_text(encoding="utf-8")
PROTECT = "scripts/protect-main.sh"
LOOP = ".sandcastle/main.mts"
README = "README.md"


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
            ("  lint:\n    runs-on: ubuntu-24.04\n", "  lint:\n    runs-on: ubuntu-22.04\n"),
            ("  build:\n    runs-on: ubuntu-24.04\n", "  build:\n    runs-on: macos-15\n"),
        ]:
            with self.subTest(old=old):
                self.assertTrue(check_text(CI, CI_TEXT.replace(old, new, 1)))

    def test_platform_job_runs_on_the_exact_runners(self):
        self.assertEqual(required_checks(CI_TEXT), ["check", "lint", "test", "build", "crap", "platforms (macos-15)"])
        for old, new in [
            ("        os: [macos-15]\n", "        os: [macos-15-intel]\n"),
            ("        os: [macos-15]\n", "        os: [macos-15, ubuntu-24.04-arm]\n"),
            ("        os: [macos-15]\n", "        os: []\n"),
            ("      fail-fast: false\n", ""),
            ("    runs-on: ${{ matrix.os }}\n", "    runs-on: macos-15\n"),
            ("    defaults:\n      run:\n        shell: bash\n", ""),
            ("  platforms:\n", "  other:\n"),
            ("  crap:\n", "  crap:\n    strategy:\n      matrix:\n        os: [ubuntu-24.04]\n"),
        ]:
            with self.subTest(old=old, new=new):
                self.assertTrue(check_text(CI, CI_TEXT.replace(old, new, 1)))

    def test_platform_job_has_every_platform_step(self):
        platforms = job_text(CI_TEXT, "platforms")
        steps = re.findall(r"^      - .*?(?=^      - |\Z)", platforms, re.M | re.S)
        self.assertGreaterEqual(len(steps), 10)
        for step in steps:
            with self.subTest(step=step.splitlines()[0]):
                self.assertTrue(check_text(CI, CI_TEXT.replace(platforms, platforms.replace(step, "", 1))))
        apt = platforms + "      - run: sudo apt-get install -y clang\n"
        self.assertTrue(check_text(CI, CI_TEXT.replace(platforms, apt)))

    def test_required_check_names_are_the_same_everywhere(self):
        protect = (ROOT / PROTECT).read_text(encoding="utf-8")
        loop = (ROOT / LOOP).read_text(encoding="utf-8")
        self.assertEqual(check_required_checks(CI_TEXT, protect, loop), [])
        for old, new in [
            ('"platforms (macos-15)"', '"platforms"'),
            ('"build", "crap"', '"build"'),
            ("build crap platforms; do", "build crap; do"),
        ]:
            with self.subTest(old=old):
                self.assertTrue(check_required_checks(CI_TEXT, protect.replace(old, new, 1), loop))
        extra = protect.replace("build crap platforms; do", "build crap platforms other; do")
        self.assertTrue(check_required_checks(CI_TEXT, extra, loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect, loop.replace('"platforms (macos-15)"', '"platforms"', 1)))
        self.assertTrue(check_required_checks(CI_TEXT, protect, loop.replace('"crap", ', "", 1)))
        two = CI_TEXT.replace("os: [macos-15]", "os: [macos-15, macos-16]")
        self.assertTrue(check_required_checks(two, protect, loop))
        self.assertTrue(check_required_checks(CI_TEXT, "", loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect, ""))

    def test_readme_names_every_platform(self):
        readme = (ROOT / README).read_text(encoding="utf-8")
        self.assertEqual(check_readme(readme), [])
        self.assertTrue(check_readme(readme.replace("## Platforms", "## Other", 1)))
        names = [
            "Linux x86-64", "macOS 15", "Apple Silicon", "Linux arm64", "install.sh", "WSL2",
            "native Windows", "--lcov FILE", "crap4blood.exe", "macOS on Intel",
        ]
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(check_readme(readme.replace(name, "x")))

    def test_toolchain_pins_must_be_the_same_everywhere(self):
        texts = {
            "package.blood": 'Package {\n    toolchain: "0.0.30"\n}\n',
            "tests/sample/package.blood": 'Package {\n    toolchain: "0.0.30"\n}\n',
            CI: "uses: anomalyco/blood/.github/actions/setup-blood@v0.0.30\nuses: anomalyco/blood/.github/actions/setup-blood@v0.0.30\n",
            ".sandcastle/Containerfile": "ARG BLOOD_VERSION=0.0.30\n",
        }
        self.assertEqual(check_version_pins(texts), [])
        for path, text in texts.items():
            with self.subTest(path=path):
                self.assertTrue(check_version_pins({**texts, path: text.replace("0.0.30", "0.0.25")}))
                self.assertTrue(check_version_pins({**texts, path: "no pin\n"}))
        two = texts[CI] + texts[CI].replace("0.0.30", "0.0.29")
        self.assertTrue(check_version_pins({**texts, CI: two}))
        self.assertTrue(check_version_pins({}))

    def test_the_repository_pins_one_toolchain(self):
        texts = {path: (ROOT / path).read_text(encoding="utf-8") for path in PIN_FILES}
        self.assertEqual(check_version_pins(texts), [])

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
        platforms = job_text(ci, "platforms")
        for name in ["scripts/e2e.sh", "scripts/e2e-bloodwork.sh", "scripts/install-bloodwork.sh"]:
            with self.subTest(name=name):
                gone = ci.replace(platforms, platforms.replace(name, "scripts/none.sh"))
                self.assertTrue(check_e2e_wiring(both, pre, gone))
        build = job_text(ci, "build")
        self.assertIn("scripts/e2e.sh", build)
        gone = ci.replace(build, build.replace("scripts/e2e.sh", "scripts/none.sh"))
        self.assertTrue(check_e2e_wiring(both, pre, gone))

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
