#!/usr/bin/env python3
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import (
    ROOT, MAX_COMMENT_LINES, PIN_FILES, check_blood_rules, check_e2e_wiring, check_env_sets, check_fixtures,
    check_production_comments, check_readme, check_required_checks, check_self_crap, check_text, check_version_pins,
    job_text, input_text, scan_blood, check_test_wiring, check_dependency_automation, check_readme_dependencies, check_update_script, yaml_keys,
    DEPENDABOT, UPDATE_BLOOD, AUTO_MERGE, PROTECT_PATH, SETUP_ACTION, UPDATE_SCRIPT, RELEASE,
    ACTION_TEST, EXPECTED_BREACH, DEMO_COMMANDS, DEMO_FILES, DEMO_GIF, MAX_DEMO_BYTES, check_demo,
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

    def test_outline_unique_values_must_not_use_a_mutable_set(self):
        bad = "namespace crap4blood\npriv fn first_occurrences(items: Vec<str>) -> Vec<str> {\n    let seen: Set<str> = Set.new()\n}\n"
        self.assertTrue(check_text("src/outline.blood", bad))
        self.assertEqual(check_text("src/outline.blood", "namespace crap4blood\npriv fn first_occurrences(items: Vec<str>) -> Vec<str> {\n    items.clone()\n}\n"), [])
        self.assertEqual(check_text("src/ranges.blood", bad), [])

    def test_production_code_must_not_read_pwd(self):
        read = 'namespace crap4blood\nlet p = std.sys.Env.var("PWD")'
        self.assertTrue(check_text("src/main.blood", read))
        self.assertTrue(check_text("src/lcov.blood", 'namespace crap4blood\nlet n = "PWD"'))
        self.assertEqual(check_text("src/main_tests.blood", read), [])
        self.assertEqual(check_text("src/io.blood", "namespace crap4blood\n// no PWD here\n"), [])
        self.assertEqual(check_text("README.md", read), [])

    def test_e2e_python_must_not_set_path(self):
        bad = 'env = {"PATH": "/usr/bin"}'
        self.assertTrue(check_text("scripts/e2e_pwd.py", bad))
        self.assertEqual(check_text("scripts/e2e_pwd.py", 'env = dict(os.environ)'), [])
        self.assertEqual(check_text("scripts/other.py", bad), [])

    def test_the_temporary_directory_comes_from_the_host(self):
        for path in ["src/main_tests.blood", "src/io.blood"]:
            for name in ["/tmp", "/tmp/crap4blood-4242"]:
                with self.subTest(path=path, name=name):
                    self.assertEqual(check_text(path, f'namespace crap4blood\nstd.sys.Fs.make_dir_all("{name}")?'),
                                     [f"{path}: use std.sys.temp_dir(), /tmp is not the temporary directory on Windows"])
        self.assertEqual(check_text("src/main_tests.blood", 'namespace crap4blood\nlet a = "/tmpl"'), [])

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
                "src/cli.blood": 0,
                "src/io.blood": 3,
                "src/main.blood": 0,
                "src/exclude.blood": 1,
                "src/markdown.blood": 0,
                "src/github.blood": 0,
                "src/sarif.blood": 1,
                "src/baseline.blood": 0,
                "src/comparison.blood": 0,
                "src/settings.blood": 0,
                "src/config.blood": 0,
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
        self.assertTrue(check_blood_rules("src/io.blood", "// a\n" * 4))
        self.assertEqual(check_blood_rules("src/io.blood", "// a\n" * 3), [])
        self.assertTrue(check_blood_rules("src/main.blood", "// a\n"))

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
        for path in ["src/score.blood", "src/report.blood", "src/cli.blood", "src/io.blood", "src/main.blood", "src/main_tests.blood"]:
            with self.subTest(path=path):
                self.assertEqual(check_blood_rules(path, (ROOT / path).read_text(encoding="utf-8")), [])

    def test_only_io_and_main_have_side_effects(self):
        for effect in ["std.sys.Fs.read_text(p)", "std.sys.Process.pid()", "std.sys.Stdio.eprintln(m)", "std.os.args()"]:
            text = f"namespace crap4blood\n{effect}"
            for path in ["src/io.blood", "src/main.blood"]:
                with self.subTest(path=path, effect=effect):
                    self.assertEqual(check_text(path, text), [])
            for path in ["src/cli.blood", "src/report.blood", "src/markdown.blood", "src/github.blood", "src/sarif.blood"]:
                with self.subTest(path=path, effect=effect):
                    self.assertEqual(check_text(path, text), [f"{path}: side effects are allowed only in src/io.blood and src/main.blood"])

    def test_accepts_clean_files(self):
        self.assertEqual(check_text("src/main.blood", "namespace crap4blood\nstd.sys.Fs.read_text(p)"), [])
        self.assertEqual(check_text(".sandcastle/.env.example", "GH_PAT_CRAP4BLOOD="), [])

    def test_ci_workflow_is_complete(self):
        self.assertEqual(check_text(CI, CI_TEXT), [])

    def test_ci_workflow_violations(self):
        for old, new in [
            ("  crap:\n", "  other:\n"),
            ("permissions:\n  contents: read\n", ""),
            ("blood-ci.yml@v1", "blood-ci.yml@main"),
            ("blood-ci.yml@v1", "blood-ci.yml@v2"),
            ("lint-command: blood lint && python3 scripts/check_repo.py", "lint-command: blood lint"),
            ("run-crap: false", "run-crap: true"),
            ("  test-loop:\n    runs-on: ubuntu-24.04\n", "  test-loop:\n    runs-on: ubuntu-22.04\n"),
            ("        run: bash scripts/require-clang.sh\n", ""),
            ("  crap:\n    timeout-minutes: 30\n", "  crap:\n    timeout-minutes: 30\n    if: always()\n"),
            ("    if: always()\n", ""),
            ("    needs: [ci, test-loop, crap, windows, action-test]\n", "    needs: [ci, test-loop, crap, windows]\n"),
            ("    uses: ./.github/workflows/action-test.yml\n", "    uses: ./.github/workflows/other.yml\n"),
            ("  windows:\n", "  other:\n"),
            ("    timeout-minutes: 20\n", ""),
            ("    runs-on: windows-latest\n", "    runs-on: windows-latest\n    continue-on-error: true\n"),
            ("scripts/e2e_windows.py", "scripts/other.py"),
            ("        run: blood test\n      - name: Run the binary", "        run: blood check\n      - name: Run the binary"),
            ("      - name: Report the DLLs", "      - run: bash scripts/install-bloodwork.sh x\n      - name: Report the DLLs"),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, CI_TEXT)
                self.assertTrue(check_text(CI, CI_TEXT.replace(old, new, 1)))

    def test_ci_uses_only_the_agreed_jobs(self):
        matrix = CI_TEXT.replace(
            "  crap:\n",
            "  crap:\n    strategy:\n      matrix:\n        os: [ubuntu-24.04]\n",
            1,
        )
        self.assertTrue(check_text(CI, matrix))
        extra = CI_TEXT + "\n  platforms:\n    runs-on: ubuntu-24.04\n"
        self.assertTrue(check_text(CI, extra))
        macos = CI_TEXT.replace("  test-loop:\n    runs-on: ubuntu-24.04\n", "  test-loop:\n    runs-on: macos-15\n", 1)
        self.assertTrue(check_text(CI, macos))

    def test_no_workflow_uses_macos(self):
        for path in [CI, ".github/workflows/other.yml", ".github/workflows/other.yaml"]:
            for runner in ["macos-15", "MacOS-latest"]:
                with self.subTest(path=path, runner=runner):
                    text = CI_TEXT + f"\n  other:\n    runs-on: {runner}\n"
                    self.assertIn(f"{path}: macOS is not tested in CI", check_text(path, text))

    def test_only_the_optional_release_jobs_can_fail(self):
        release = (ROOT / RELEASE).read_text(encoding="utf-8")
        self.assertEqual(check_text(RELEASE, release), [])
        self.assertTrue(check_text(".github/workflows/other.yml", release))
        optional = "    continue-on-error: true\n"
        macos = job_text(release, "build-macos")
        windows = job_text(release, "build-windows")
        for old, new in [
            (windows, windows.replace(optional, "")),
            (windows, windows.replace("    timeout-minutes: 15\n", "")),
            (windows, windows.replace("windows-latest", "windows-11-arm")),
            (windows, windows.replace("    steps:\n", "    steps:\n      - continue-on-error: true\n")),
            ("  build-windows:\n", "  other:\n"),
            ("needs: [validate, build-linux]", "needs: [validate, build-linux, build-windows]"),
            ("needs: [validate, release, build-windows]", "needs: [validate, release, build-windows, build-macos]"),
            ("needs: [validate, release, build-macos]", "needs: [validate, release, build-macos, publish-windows]"),
            ("needs: [validate, release, build-macos]", "needs: [validate, release, build-macos]\n    continue-on-error: true"),
            (macos, macos.replace(optional, "")),
            (macos, macos.replace("    timeout-minutes: 15\n", "")),
            (macos, macos.replace("macos-15", "macos-latest")),
            (macos, macos.replace("    steps:\n", "    steps:\n      - continue-on-error: true\n")),
            ("  build-macos:\n", "  other:\n"),
            ("  release:\n", "  other:\n"),
            ("  build-linux:\n", f"  build-linux:\n{optional}"),
            ("  release:\n", "  other:\n    runs-on: macos-15\n\n  release:\n"),
            ("needs: [validate, build-linux]", "needs: [validate, build-linux, build-macos]"),
            ("needs: [validate, build-linux]", "needs:\n      - validate\n      - build-macos"),
            ("  build-linux:\n    needs: validate\n", "  build-linux:\n    needs: build-macos\n"),
        ]:
            with self.subTest(new=new):
                self.assertIn(old, release)
                self.assertTrue(check_text(RELEASE, release.replace(old, new, 1)))

    def test_only_the_expected_breach_of_the_action_can_fail(self):
        text = (ROOT / ACTION_TEST).read_text(encoding="utf-8")
        self.assertEqual(check_text(ACTION_TEST, text), [])
        self.assertIn(f"{CI}: continue-on-error is not allowed", check_text(CI, text))
        optional = "        continue-on-error: true\n"
        for old, new in [
            ("        id: breach\n", "        id: other\n"),
            (EXPECTED_BREACH, EXPECTED_BREACH * 2),
            (EXPECTED_BREACH, EXPECTED_BREACH + EXPECTED_BREACH.replace("breach", "no-lcov")),
            ("steps.no-lcov.outcome", "steps.no-lcov.conclusion"),
            ("        id: permitted\n        uses: ./\n        with:\n          path: ${{", f"        id: permitted\n{optional}        uses: ./\n        with:\n          path: ${{{{"),
            ("        id: pass\n", f"        id: pass\n{optional}"),
            ("    steps:\n", "    continue-on-error: true\n    steps:\n"),
            (EXPECTED_BREACH, EXPECTED_BREACH.replace("uses: ./", "run: exit 1")),
            ("steps.breach.outcome", "steps.breach.conclusion"),
            ("  workflow_call:\n", "  pull_request:\n"),
        ]:
            with self.subTest(new=new):
                self.assertIn(old, text)
                self.assertTrue(check_text(ACTION_TEST, text.replace(old, new, 1)))

    def test_ci_cannot_use_the_exception_for_the_macos_release_job(self):
        macos = job_text((ROOT / RELEASE).read_text(encoding="utf-8"), "build-macos")
        errors = check_text(CI, f"{CI_TEXT}\n  build-macos:\n{macos}")
        self.assertIn(f"{CI}: macOS is not tested in CI", errors)
        self.assertIn(f"{CI}: continue-on-error is not allowed", errors)

    def test_required_check_names_are_the_same_everywhere(self):
        protect = (ROOT / PROTECT).read_text(encoding="utf-8")
        loop = (ROOT / LOOP).read_text(encoding="utf-8")
        self.assertEqual(check_required_checks(CI_TEXT, protect, loop), [])
        self.assertIn('"contexts": ["gate"]', protect)
        self.assertIn('REQUIRED_CI_JOBS = ["gate"]', loop)
        self.assertTrue(check_required_checks(CI_TEXT, protect.replace('"contexts": ["gate"]', '"contexts": ["gate", "crap"]', 1), loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect.replace('"contexts": ["gate"]', '"contexts": ["crap"]', 1), loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect.replace("for job in gate; do", "for job in check; do", 1), loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect.replace("for job in gate; do", "for job in gate crap; do", 1), loop))
        self.assertTrue(check_required_checks(CI_TEXT, protect, loop.replace('REQUIRED_CI_JOBS = ["gate"]', 'REQUIRED_CI_JOBS = ["check", "lint"]', 1)))
        self.assertTrue(check_required_checks(CI_TEXT, protect, loop.replace('REQUIRED_CI_JOBS = ["gate"]', 'REQUIRED_CI_JOBS = []', 1)))
        self.assertTrue(check_required_checks(CI_TEXT.replace("  gate:\n", "  other:\n", 1), protect, loop))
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
        for name in [*names, "experimental", "windows-x86_64.zip"]:
            with self.subTest(name=name):
                self.assertTrue(check_readme(readme.replace(name, "x")))

    def test_toolchain_pins_must_be_the_same_everywhere(self):
        texts = {
            "package.blood": 'Package {\n    toolchain: "0.0.30"\n}\n',
            "tests/sample/package.blood": 'Package {\n    toolchain: "0.0.30"\n}\n',
            SETUP_ACTION: "uses: anomalyco/blood/.github/actions/setup-blood@v0.0.30\n        WINDOWS_BLOOD_VERSION: 0.0.30\n",
            ".sandcastle/Containerfile": "ARG BLOOD_VERSION=0.0.30\n",
        }
        self.assertEqual(check_version_pins(texts), [])
        for path, text in texts.items():
            with self.subTest(path=path):
                self.assertTrue(check_version_pins({**texts, path: text.replace("0.0.30", "0.0.25")}))
                self.assertTrue(check_version_pins({**texts, path: "no pin\n"}))
        for pin in ["setup-blood@v0.0.30", "WINDOWS_BLOOD_VERSION: 0.0.30"]:
            for new in [pin.replace("0.0.30", "0.0.29"), "other"]:
                with self.subTest(pin=pin, new=new):
                    self.assertTrue(check_version_pins({**texts, SETUP_ACTION: texts[SETUP_ACTION].replace(pin, new)}))
        two = texts[SETUP_ACTION] + texts[SETUP_ACTION].replace("0.0.30", "0.0.29")
        self.assertTrue(check_version_pins({**texts, SETUP_ACTION: two}))
        self.assertTrue(check_version_pins({}))

    def test_the_repository_pins_one_toolchain(self):
        texts = {path: (ROOT / path).read_text(encoding="utf-8") for path in PIN_FILES}
        self.assertEqual(check_version_pins(texts), [])

    def test_missing_fixture_is_detected(self):
        e2e = 'run "$fixtures/a.lcov" "$fixtures/none.lcov"'
        self.assertTrue(check_fixtures(e2e, set()))
        self.assertEqual(check_fixtures(e2e, {"tests/fixtures/a.lcov"}), [])
        nested = 'cp "$fixtures/config/a.json" x'
        self.assertEqual(check_fixtures(nested, {"tests/fixtures/config/a.json"}), [])
        self.assertTrue(check_fixtures(nested, {"tests/fixtures/config"}))

    def test_self_crap_runs_the_crap4blood_binary(self):
        script = (ROOT / "scripts/self-crap.sh").read_text(encoding="utf-8")
        self.assertEqual(check_self_crap(script, set()), [])
        self.assertTrue(check_self_crap('exec python3 scripts/other.py\n', set()))
        self.assertTrue(check_self_crap(script + "python3 x\n", set()))
        self.assertTrue(check_self_crap(script, {"scripts/bootstrap_crap.py"}))

    def test_a_config_cannot_weaken_self_crap(self):
        script = (ROOT / "scripts/self-crap.sh").read_text(encoding="utf-8")
        self.assertTrue(check_self_crap(script.replace("--no-config ", ""), set()))
        self.assertTrue(check_self_crap(script, {"crap4blood.json"}))

    def test_e2e_scripts_must_run_in_precommit_and_ci(self):
        pre = "bash scripts/e2e.sh x\nbash scripts/e2e-bloodwork.sh x\n"
        ci = CI_TEXT
        both = {"e2e.sh", "e2e-bloodwork.sh"}
        self.assertEqual(check_e2e_wiring(both, pre, ci), [])
        self.assertTrue(check_e2e_wiring(both, "bash scripts/e2e.sh x\n", ci))
        self.assertTrue(check_e2e_wiring({"e2e-new.sh"}, pre, ci))
        self.assertTrue(check_e2e_wiring(both, pre, ci.replace("scripts/e2e-bloodwork.sh", "scripts/other.sh")))
        test = input_text(job_text(ci, "ci"), "test-command")
        self.assertIn("scripts/e2e-bloodwork.sh", test)
        for name in ["scripts/e2e-bloodwork.sh", "scripts/install-bloodwork.sh"]:
            with self.subTest(name=name):
                gone = ci.replace(test, test.replace(name, "scripts/none.sh"))
                self.assertTrue(check_e2e_wiring(both, pre, gone))
        build = input_text(job_text(ci, "ci"), "build-command")
        self.assertIn("scripts/e2e.sh", build)
        gone = ci.replace(build, build.replace("scripts/e2e.sh", "scripts/none.sh"))
        self.assertTrue(check_e2e_wiring(both, pre, gone))

    def test_python_tests_must_run_in_precommit_and_ci(self):
        pre = (ROOT / "scripts/precommit.sh").read_text(encoding="utf-8")
        names = {"check_repo_test.py", "update_pins_test.py"}
        self.assertEqual(check_test_wiring(names, pre, CI_TEXT), [])
        self.assertTrue(check_test_wiring(names, pre.replace("update_pins_test.py", "x"), CI_TEXT))
        self.assertTrue(check_test_wiring(names, pre, CI_TEXT.replace("update_pins_test.py", "x")))
        self.assertTrue(check_test_wiring({"new_test.py"}, pre, CI_TEXT))

    def test_e2e_bloodwork_needs_bloodwork_in_the_test_job(self):
        pre = "bash scripts/e2e-bloodwork.sh x\n"
        ci = CI_TEXT
        test_job = input_text(job_text(ci, "ci"), "test-command")
        self.assertIn("scripts/e2e-bloodwork.sh", test_job)
        self.assertNotIn("scripts/e2e-bloodwork.sh", input_text(job_text(ci, "ci"), "build-command"))
        moved = ci.replace(test_job, test_job.replace("scripts/install-bloodwork.sh", "scripts/none.sh"))
        self.assertTrue(check_e2e_wiring({"e2e-bloodwork.sh"}, pre, moved))

    def test_ci_must_use_the_local_setup_action(self):
        direct = CI_TEXT.replace("uses: ./.github/actions/setup-blood", "uses: anomalyco/blood/.github/actions/setup-blood@v0.0.30", 1)
        self.assertTrue(check_text(CI, direct))

    def test_only_the_github_token_secret_is_allowed_in_a_workflow(self):
        update = (ROOT / UPDATE_BLOOD).read_text(encoding="utf-8")
        self.assertEqual(check_text(UPDATE_BLOOD, update), [])
        for extra in ["secrets.PAT", "run: x || true", "continue-on-error: true"]:
            with self.subTest(extra=extra):
                self.assertTrue(check_text(UPDATE_BLOOD, update + extra + "\n"))
        self.assertEqual(check_text(UPDATE_BLOOD, update + "x: secrets.GITHUB_TOKEN\n"), [])

    def test_yaml_keys_read_only_the_top_keys_of_a_section(self):
        text = "on:\n  pull_request:\n  workflow_dispatch:\n    inputs:\n      pull_request:\n  schedule:\n    - cron: x\n\njobs:\n"
        self.assertEqual(list(yaml_keys(text, "on")), ["pull_request", "workflow_dispatch", "schedule"])
        self.assertEqual(yaml_keys(text, "permissions"), {})


AUTOMATION_FILES = [DEPENDABOT, UPDATE_BLOOD, AUTO_MERGE, PROTECT_PATH]
AUTOMATION = {path: (ROOT / path).read_text(encoding="utf-8") for path in AUTOMATION_FILES}


class DependencyAutomationTest(unittest.TestCase):
    def test_the_repository_has_the_dependency_automation(self):
        self.assertEqual(check_dependency_automation(AUTOMATION), [])

    def test_a_missing_file_is_an_error(self):
        for path in AUTOMATION_FILES:
            with self.subTest(path=path):
                self.assertTrue(check_dependency_automation({p: t for p, t in AUTOMATION.items() if p != path}))

    def test_violations_are_detected(self):
        for path, old, new in [
            (DEPENDABOT, 'interval: "weekly"', 'interval: "daily"'),
            (DEPENDABOT, 'directory: "/.sandcastle"', 'directory: "/"'),
            (DEPENDABOT, 'package-ecosystem: "npm"', 'package-ecosystem: "pip"'),
            (DEPENDABOT, 'update-types: ["minor", "patch"]', 'update-types: ["minor"]'),
            (DEPENDABOT, 'update-types: ["minor", "patch"]', 'update-types: ["minor", "patch", "major"]'),
            (DEPENDABOT, 'dependency-name: "anomalyco/blood/*"', 'dependency-name: "other/*"'),
            (UPDATE_BLOOD, "  schedule:\n", "  push:\n"),
            (UPDATE_BLOOD, "  workflow_dispatch:\n", "  push:\n"),
            (UPDATE_BLOOD, "  actions: write\n", ""),
            (UPDATE_BLOOD, "  contents: write\n", "  contents: read\n"),
            (UPDATE_BLOOD, "  pull-requests: write\n", "  pull-requests: write\n  packages: write\n"),
            (UPDATE_BLOOD, "bash scripts/update-blood.sh", "echo"),
            (AUTO_MERGE, "  pull_request:\n", "  push:\n"),
            (AUTO_MERGE, "  workflow_dispatch:\n", "  push:\n"),
            (AUTO_MERGE, "  contents: write\n", ""),
            (AUTO_MERGE, "--auto --squash", "--auto --squash --admin"),
            (AUTO_MERGE, "--auto --squash", "--squash"),
            (AUTO_MERGE, "dependabot[bot]", "someone"),
            (AUTO_MERGE, "startsWith(github.head_ref, 'deps/blood-')", "true"),
            (PROTECT_PATH, "allow_auto_merge", "allow_merge"),
            (PROTECT_PATH, "can_approve_pull_request_reviews", "x"),
        ]:
            with self.subTest(path=path, old=old, new=new):
                self.assertIn(old, AUTOMATION[path])
                changed = {**AUTOMATION, path: AUTOMATION[path].replace(old, new)}
                self.assertTrue(check_dependency_automation(changed))

    def test_the_update_script_starts_ci_and_the_auto_merge(self):
        script = (ROOT / UPDATE_SCRIPT).read_text(encoding="utf-8")
        self.assertEqual(check_update_script(script), [])
        for phrase in ["gh workflow run ci.yml --ref", "gh workflow run auto-merge-deps.yml", "gh pr create",
                       "--state open", "scripts/update_pins.py next"]:
            with self.subTest(phrase=phrase):
                self.assertTrue(check_update_script(script.replace(phrase, "echo")))
        self.assertTrue(check_update_script(script.replace("--state open", "--state all")))
        self.assertTrue(check_update_script(""))

    def test_the_readme_explains_the_dependency_updates(self):
        readme = (ROOT / README).read_text(encoding="utf-8")
        self.assertEqual(check_readme_dependencies(readme), [])
        self.assertTrue(check_readme_dependencies(readme.replace("## Dependency updates", "## Other", 1)))
        for name in ["Dependabot", "update-blood.yml", "auto-merge-deps.yml", "deps/blood-", "GITHUB_TOKEN",
                     "scripts/protect-main.sh", "scripts/build-image.sh", "scripts/start-loop.sh", "rebuild"]:
            with self.subTest(name=name):
                self.assertTrue(check_readme_dependencies(readme.replace(name, "x")))


class DemoTest(unittest.TestCase):
    readme = (
        f"# crap4blood\n\nText.\n\n![crap4blood demo in a terminal]({DEMO_GIF})\n\n"
        "## Requirements\n\n### Record the demo again\n\nbash scripts/record-demo.sh\n"
    )
    tape = "".join(f'Type "{command}"\nEnter\n' for command in DEMO_COMMANDS)
    gif = b"GIF89a" + bytes(10)
    script = b"sha256sum\nshasum\n"

    def test_the_repository_has_a_demo(self):
        self.assertEqual(check_demo(*((ROOT / path).read_bytes() for path in DEMO_FILES)), [])

    def test_accepts_a_complete_demo(self):
        self.assertEqual(check_demo(self.readme.encode(), self.tape.encode(), self.gif, self.script), [])

    def test_violations_are_detected(self):
        files = [self.readme.encode(), self.tape.encode(), self.gif, self.script]
        cases = {
            "README.md is missing": (0, None),
            "the demo is not at the top": (
                0, f"# crap4blood\n\n## Usage\n\n![demo]({DEMO_GIF})\n\n### Record the demo again\n".encode()
            ),
            "the demo has no alt text": (0, self.readme.replace("crap4blood demo in a terminal", "").encode()),
            "the README has no record section": (0, self.readme.replace("### Record the demo again", "").encode()),
            "the tape is missing": (1, None),
            "a command is missing": (1, self.tape.replace("--summary", "").encode()),
            "the order is different": (1, "".join(reversed(self.tape.splitlines(True))).encode()),
            "the GIF is missing": (2, None),
            "the file is not a GIF": (2, b"PNG"),
            "the GIF is too large": (2, b"GIF89a" + bytes(MAX_DEMO_BYTES)),
            "the script is missing": (3, None),
            "the checksum uses only sha256sum": (3, b"sha256sum -c -\n"),
        }
        for name, (index, content) in cases.items():
            with self.subTest(name):
                self.assertEqual(len(check_demo(*files[:index], content, *files[index + 1:])), 1)


if __name__ == "__main__":
    unittest.main()
