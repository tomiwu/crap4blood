#!/usr/bin/env python3
import contextlib
import gzip
import io
import json
import os
import re
import stat
import sys
import tarfile
import tempfile
import unittest
import urllib.error
import warnings
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import action
from check_repo import ROOT, job_text, yaml_keys, yaml_value
from release import SUMS, archive_name, digests, package, sums_text

ACTION = (ROOT / "action.yml").read_text(encoding="utf-8")
SITE = "https://github.com/tomiwu/crap4blood/releases"
SHA = "0123456789abcdef0123456789abcdef01234567"
MANIFEST = 'Package {\n    name: "crap4blood"\n    version: "0.1.0"\n}\n'
DEFAULTS = {name: yaml_value(job_text(ACTION, name), "default") for name in yaml_keys(ACTION, "inputs")}
WINDOWS = {"RUNNER_OS": "Windows", "RUNNER_ARCH": "X64"}
SARIF = {"$schema": "s", "runs": [{"results": [{"locations": [{"physicalLocation": {"artifactLocation": {"uri": "src/a%20b.blood"}}}]}]}]}
REPORTS = {
    "table": "src/main.blood FAIL\n", "json": '{"functions":[]}\n', "markdown": "| src/main.blood |\n",
    "github": "::error file=src/a b.blood,line=1,endLine=2,title=CRAP::x\n" * 2, "sarif": json.dumps(SARIF) + "\n",
}

# The fake logs its arguments. Like the real command, it runs bloodwork when it has no LCOV file.
FAKE_CLI = f"#!{sys.executable}\nREPORTS = {REPORTS!r}\n" + r'''
import json, os, pathlib, subprocess, sys, tempfile
args = sys.argv[1:]
if "FAKE_LOG" in os.environ:
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(json.dumps(args) + "\n")
if args == ["--version"]:
    print("crap4blood 0.1.0")
    sys.exit()
if "--lcov" not in args and "FAKE_CONFIG_LCOV" not in os.environ:
    with tempfile.TemporaryDirectory() as tmp:
        lcov = pathlib.Path(tmp, "coverage.info")
        subprocess.run(["bloodwork", "--root", args[0], "--lcov", str(lcov), "src"], check=True)
        assert lcov.read_text() == "measured"
elif "--lcov" in args:
    assert pathlib.Path(args[args.index("--lcov") + 1]).read_text() == "measured"
code = int(os.environ["FAKE_CODE"])
if code != 2 and "--summary" in args:
    print(json.dumps({"summary": {"failed": 3 * code}}))
elif code != 2:
    print(REPORTS[args[args.index("--format") + 1] if "--format" in args else "table"], end="")
sys.exit(code)
'''
FAKE_BLOODWORK = '#!/bin/sh\necho "$@" >>"$FAKE_LOG.bloodwork"\nprintf measured >"$4"\n'


def write_program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def archive(members):
    """A gzip archive of (name, type) members."""
    data = io.BytesIO()
    with gzip.GzipFile(fileobj=data, mode="wb") as packed, tarfile.open(fileobj=packed, mode="w") as tar:
        for name, kind in members:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, "/etc/passwd"
            tar.addfile(info)
    return data.getvalue()


def zip_archive(members):
    """A ZIP archive of (name, mode) members."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as packed, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, mode in members:
            info = zipfile.ZipInfo("placeholder")
            info.filename = info.orig_filename = name
            info.create_system, info.external_attr = 3, mode << 16
            packed.writestr(info, "/etc/passwd")
    return data.getvalue()


class ActionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.tmp = Path(tmp.name).resolve()
        self.workspace = self.tmp / "work space"
        self.project = self.workspace / "my project"
        self.project.mkdir(parents=True)
        (self.workspace / "coverage file.info").write_text("measured")
        (self.tmp / "runner").mkdir()
        write_program(self.tmp / "cli", FAKE_CLI)
        write_program(self.tmp / "tools/bloodwork", FAKE_BLOODWORK)
        os.chdir(ROOT)
        for target in ["linux-x86_64", "macos-arm64", "windows-x86_64"]:
            package("v0.1.0", target, str(self.tmp / "cli"), self.tmp / "dist")
        self.files = {f"{SITE}/download/v0.1.0/{path.name}": path.read_bytes() for path in (self.tmp / "dist").iterdir()}
        names = (archive_name("v0.1.0", "linux-x86_64"), archive_name("v0.1.0", "windows-x86_64"), SUMS)
        self.linux, self.windows, self.sums = (f"{SITE}/download/v0.1.0/{name}" for name in names)
        self.latest = f"{SITE}/tag/v0.1.0"
        self.fetched = []

    def fetch(self, url):
        self.fetched.append(url)
        if url.endswith("/latest"):
            return self.latest, b""
        if url not in self.files:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return url, self.files[url]

    def step(self, name, env):
        """Run one step of the Action. Return its exit code and its outputs."""
        output = self.tmp / f"{name}.output"
        output.write_text("")
        with mock.patch.dict(os.environ, {**env, "GITHUB_OUTPUT": str(output)}), mock.patch.object(action, "fetch", self.fetch), \
                contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            if "CRAP4BLOOD_TEST_RELEASE_URL" not in env:
                os.environ.pop("CRAP4BLOOD_TEST_RELEASE_URL", None)
            code = action.main([name])
        return code, dict(line.split("=", 1) for line in output.read_text().splitlines())

    def run_action(self, inputs=None, code=0, **extra):
        """Run the steps of action.yml. Return the exit code of the last step and the outputs of the Action."""
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        for log in self.tmp.glob("log*"):
            log.unlink()
        given = {**DEFAULTS, "path": "my project", "lcov": "coverage file.info", **(inputs or {})}
        env = {
            **{"INPUT_" + name.upper().replace("-", "_"): value for name, value in given.items()},
            "ACTION_REF": "", "RUNNER_OS": "Linux", "RUNNER_ARCH": "X64", "RUNNER_TEMP": str(self.tmp / "runner"),
            "GITHUB_WORKSPACE": str(self.workspace), "FAKE_CODE": str(code), "FAKE_LOG": str(self.tmp / "log"), **extra,
        }
        status, self.prepared = self.step("prepare", env)
        outputs = {}
        if status == 0:
            path = f"{self.tmp / 'tools'}{os.pathsep}{os.environ['PATH']}" if self.prepared["bloodwork"] == "true" else os.environ["PATH"]
            status, outputs = self.step("analyze", {**env, "PATH": path, "DIRECTORY": self.prepared["directory"]})
        return status, {"exit-code": "2", "failures": "", "sarif-file": "", **outputs}

    def log(self, name="log"):
        path = self.tmp / name
        return path.read_text().splitlines() if path.exists() else []

    def runs(self):
        """The arguments of each analysis, without the version check."""
        return [args for args in map(json.loads, self.log()) if args != ["--version"]]

    def assert_stops(self, message, inputs=None, **extra):
        """An error before the analysis: the step fails, and the binary does not run."""
        status, outputs = self.run_action({"fail-on-breach": "false", **(inputs or {})}, **extra)
        self.assertNotEqual(status, 0)
        self.assertEqual(outputs, {"exit-code": "2", "failures": "", "sarif-file": ""})
        self.assertRegex(self.stderr.getvalue(), f"^::error::.*{message}")
        self.assertEqual(self.log(), [])


class VersionTest(ActionTest):
    def test_selects_the_version(self):
        for version, ref, manifest, want in [
            ("v1.2.3", "v0.1.0", MANIFEST, "v1.2.3"), ("1.2.3", "", MANIFEST, "v1.2.3"), ("latest", "v1.2.3", MANIFEST, "v0.1.0"),
            ("", "v1.2.3", MANIFEST, "v1.2.3"), ("", "v0", MANIFEST.replace("0.1.0", "0.4.0"), "v0.4.0"), ("", SHA, MANIFEST, "v0.1.0"),
            ("", "main", MANIFEST, "v0.1.0"), ("", "", MANIFEST, "v0.1.0"), ("", "v0", "Package {}", "v0.1.0"),
        ]:
            with self.subTest(version=version, ref=ref), mock.patch.object(action, "fetch", self.fetch):
                self.fetched.clear()
                self.assertEqual(action.resolve_tag(version, ref, manifest, SITE), want)
                self.assertEqual(self.fetched, [f"{SITE}/latest"] if version == "latest" or "version" not in manifest else [])

    def test_the_manifest_of_the_action_has_a_version(self):
        tag = action.resolve_tag("", "v0", (ROOT / "package.blood").read_text(encoding="utf-8"), "")
        self.assertRegex(tag, r"^v\d+\.\d+\.\d+$")

    def test_rejects_other_versions(self):
        for version in ["v0", "1.2", "v1.2.3-rc1", "v01.2.3", "main", "../v1.2.3", "v1.2.3\n"]:
            with self.subTest(version=version):
                self.assert_stops("version", {"version": version})
        self.assertEqual(self.fetched, [])

    def test_latest_without_a_stable_release(self):
        self.latest = SITE
        self.assert_stops("no published stable release", {"version": "latest"})

    def test_latest_is_resolved_once(self):
        self.assertEqual(self.run_action({"version": "latest"})[0], 0)
        self.assertEqual(self.fetched, [f"{SITE}/latest", self.sums, self.linux])


class DownloadTest(ActionTest):
    def test_selects_the_platform(self):
        self.assertEqual(action.platform_target("Linux", "X64"), "linux-x86_64")
        self.assertEqual(self.run_action(RUNNER_OS="macOS", RUNNER_ARCH="ARM64")[0], 0)
        self.assertIn("macos-arm64", self.fetched[-1])
        self.assertEqual(self.run_action({"sarif": "true"}, **WINDOWS)[0], 0)
        self.assertEqual(self.fetched[-1], self.windows)
        self.assertEqual(sorted(path.name for path in Path(self.prepared["directory"]).iterdir()),
                         ["LICENSE", "crap4blood.exe", "crap4blood.sarif", "plan.json"])

    def test_rejects_other_platforms(self):
        self.fetched.clear()
        for system, machine in [("Linux", "ARM64"), ("macOS", "X64"), ("Windows", "ARM64")]:
            with self.subTest(system=system, machine=machine):
                self.assert_stops(f"{system}/{machine}.*Linux/X64.*macOS/ARM64.*Windows/X64", RUNNER_OS=system, RUNNER_ARCH=machine)
        self.assertEqual(self.fetched, [])

    def test_missing_release(self):
        self.assert_stops("v9.9.9.*linux-x86_64.*does not exist", {"version": "9.9.9"})

    def test_missing_archive(self):
        del self.files[self.linux]
        self.assert_stops("v0.1.0.*linux-x86_64.*does not exist")

    def test_network_error(self):
        with mock.patch.object(self, "fetch", side_effect=urllib.error.URLError("timeout")):
            self.assert_stops("v0.1.0.*linux-x86_64.*timeout")

    def test_a_release_without_an_optional_archive(self):
        linux = {name: digest for name, digest in digests(self.tmp / "dist").items() if "linux" in name}
        self.files[self.sums] = sums_text(linux).encode()
        self.assert_stops("v0.1.0 has no archive for macos-arm64", RUNNER_OS="macOS", RUNNER_ARCH="ARM64")
        self.assert_stops("v0.1.0 has no archive for windows-x86_64", **WINDOWS)
        self.assertEqual(self.fetched, [self.sums] * 2)

    def test_duplicate_checksum(self):
        self.files[self.sums] *= 2
        self.assert_stops("2 entries")

    def test_wrong_checksum(self):
        for url, runner in [(self.linux, {}), (self.windows, WINDOWS)]:
            self.files[url] += b"x"
            self.assert_stops("wrong checksum", **runner)

    def test_unsafe_archives(self):
        files = [("crap4blood", tarfile.REGTYPE), ("LICENSE", tarfile.REGTYPE)]
        for members in [
            [files[0]], [*files, ("../evil", tarfile.REGTYPE)], [("/crap4blood", tarfile.REGTYPE), files[1]],
            [("crap4blood", tarfile.SYMTYPE), files[1]], [("crap4blood", tarfile.LNKTYPE), files[1]], [files[0], *files],
        ]:
            with self.subTest(members=members):
                self.files[self.linux] = archive(members)
                digest = action.hashlib.sha256(self.files[self.linux]).hexdigest()
                self.files[self.sums] = sums_text({archive_name("v0.1.0", "linux-x86_64"): digest}).encode()
                self.assert_stops("unexpected files")

    def test_unsafe_zip_archives(self):
        regular = stat.S_IFREG | 0o644
        files = [("crap4blood.exe", regular), ("LICENSE", regular)]
        broken = [b"no archive", self.files[self.linux]]
        for number, data in enumerate([*broken, *map(zip_archive, [
            [files[0]], [*files, ("../evil", regular)], [*files, ("other.dll", regular)], [files[0], *files], [("crap4blood", regular), files[1]],
            [("C:\\crap4blood.exe", regular), files[1]], [("..\\crap4blood.exe", regular), files[1]], [("/crap4blood.exe", regular), files[1]],
            [("crap4blood.exe", stat.S_IFLNK | 0o777), files[1]], [("crap4blood.exe/", stat.S_IFDIR | 0o755), files[1]],
            [("crap4blood.exe\0.txt", regular), files[1]],
        ])]):
            with self.subTest(number=number):
                self.files[self.windows] = data
                digest = action.hashlib.sha256(data).hexdigest()
                self.files[self.sums] = sums_text({archive_name("v0.1.0", "windows-x86_64"): digest}).encode()
                self.assert_stops("" if data in broken else "unexpected files", **WINDOWS)

    def test_binary_with_a_different_version(self):
        for name in (archive_name("v0.2.0", "linux-x86_64"), SUMS):
            old = f"{SITE}/download/v0.1.0/{name.replace('0.2.0', '0.1.0')}"
            self.files[f"{SITE}/download/v0.2.0/{name}"] = self.files[old].replace(b"v0.1.0", b"v0.2.0") if name == SUMS else self.files[old]
        self.assertEqual(self.run_action({"version": "v0.2.0"}), (2, {"exit-code": "2", "failures": "", "sarif-file": ""}))
        self.assertIn("v0.2.0", self.stderr.getvalue())
        self.assertEqual(self.runs(), [])

    def test_only_a_local_test_server_replaces_github(self):
        self.assertEqual(action.release_url("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
        self.assertEqual(action.release_url(None), SITE)
        for url in ["", "http://127.0.0.1", "https://127.0.0.1:80", "http://localhost:80", "http://127.0.0.1:80/x", "http://127.0.0.1:80@example.com", "http://127.0.0.1:80\n"]:
            with self.subTest(url=url):
                self.assert_stops("CRAP4BLOOD_TEST_RELEASE_URL", CRAP4BLOOD_TEST_RELEASE_URL=url)

    def test_an_ambient_test_url_does_not_change_the_download(self):
        with mock.patch.dict(os.environ, {"CRAP4BLOOD_TEST_RELEASE_URL": "http://127.0.0.1:1"}):
            self.assertEqual(self.run_action()[0], 0)
        self.assertEqual(self.fetched[-1], self.linux)


class AnalysisTest(ActionTest):
    def test_passes_the_inputs_to_the_command(self):
        inputs = {"threshold": "7.5", "format": "json", "baseline": "base line.json", "config": "my config.json"}
        self.assertEqual(self.run_action(inputs), (0, {"exit-code": "0", "failures": "0", "sarif-file": ""}))
        common = ["my project", "--lcov", "coverage file.info", "--threshold", "7.5", "--baseline", "base line.json", "--config", "my config.json"]
        self.assertEqual(self.runs(), [[*common, "--format", "json"], [*common, "--summary", "--format", "json"]])
        self.assertEqual(self.stdout.getvalue(), REPORTS["json"])
        self.assertEqual(self.prepared["bloodwork"], "false")

    def test_empty_threshold_and_format_use_the_config(self):
        (self.project / "crap4blood.json").write_text('\ufeff{"format": "github"}', encoding="utf-8")
        self.run_action({"threshold": "", "format": "", "path": "my project"})
        self.assertEqual(self.runs()[0], ["my project", "--lcov", "coverage file.info"])
        self.assertEqual(json.loads((Path(self.prepared["directory"]) / "plan.json").read_text())["format"], "github")

    def test_values_cannot_become_options(self):
        (self.workspace / "--help").mkdir()
        self.run_action({"path": "--help"})
        self.assertEqual(self.runs()[0][0], "./--help")
        self.assert_stops("threshold", {"threshold": "--help"})
        self.assert_stops("format", {"format": "--help"})

    def test_rejects_invalid_inputs(self):
        for name in ["sarif", "fail-on-breach"]:
            for value in ["", "True", "yes"]:
                with self.subTest(name=name, value=value):
                    self.assert_stops(name, {name: value})
        for name in DEFAULTS:
            for end in "\r\n":
                with self.subTest(name=name, end=end):
                    self.assert_stops(name, {name: f"{DEFAULTS[name]}{end}x"})

    def test_bloodwork_runs_once(self):
        status, outputs = self.run_action({"lcov": "", "sarif": "true"})
        self.assertEqual((status, outputs["exit-code"]), (0, "0"))
        self.assertEqual(self.prepared["bloodwork"], "true")
        self.assertEqual(len(self.log("log.bloodwork")), 1)
        self.assertEqual([("--lcov" in args) for args in self.runs()], [False, True, True])

    def test_lcov_from_the_config_needs_no_bloodwork(self):
        for name, inputs in [("my project/crap4blood.json", {}), ("other.json", {"config": "other.json"})]:
            with self.subTest(name=name):
                (self.workspace / name).write_text('{"lcov": "x.info"}')
                self.assertEqual(self.run_action({"lcov": "", **inputs}, FAKE_CONFIG_LCOV="1")[0], 0)
                self.assertEqual(self.prepared["bloodwork"], "false")
                self.assertNotIn("--lcov", sum(self.runs(), []))

    def test_windows_needs_an_lcov_file_before_the_download(self):
        (self.workspace / "other.json").write_text('{"top": 3}')
        for inputs in [{}, {"config": "other.json"}]:
            for fail in ["true", "false"]:
                with self.subTest(inputs=inputs, fail=fail):
                    self.assert_stops("bloodwork does not run on Windows.*lcov", {"lcov": "", "fail-on-breach": fail, **inputs}, **WINDOWS)
        self.assertEqual(self.fetched, [])

    def test_windows_can_use_the_lcov_file_of_the_config(self):
        (self.project / "crap4blood.json").write_text('{"lcov": "x.info"}')
        self.assertEqual(self.run_action({"lcov": ""}, FAKE_CONFIG_LCOV="1", **WINDOWS)[0], 0)
        self.assertEqual(self.prepared["bloodwork"], "false")

    def test_an_absent_variable_is_an_empty_input(self):
        """A shell on Windows can remove a variable that has an empty value."""
        env = {f"INPUT_{name.upper().replace('-', '_')}": value for name, value in DEFAULTS.items() if value}
        self.assertEqual(action.read_inputs(env), DEFAULTS)
        with mock.patch.object(action, "resolve_tag", side_effect=ValueError("resolved")) as resolve:
            self.assertRaisesRegex(ValueError, "resolved", action.prepare, {**env, "INPUT_LCOV": "x", **WINDOWS})
        self.assertEqual(resolve.call_args[0][:2], ("", ""))

    def test_the_config_decides_about_bloodwork(self):
        for text, want in [('{"top": 3}', True), ('{"lcov": "x"}', False), ("{", False), ("[]", False), (None, False)]:
            with self.subTest(text=text):
                file = self.tmp / "config.json"
                file.write_text(text) if text else file.unlink()
                self.assertEqual(action.needs_bloodwork("", action.read_config(file)), want)

    def test_exit_codes(self):
        for code, fail, status, failures in [(0, "true", 0, "0"), (0, "false", 0, "0"), (1, "true", 1, "3"), (1, "false", 0, "3")]:
            with self.subTest(code=code, fail=fail):
                got, outputs = self.run_action({"fail-on-breach": fail, "sarif": "true"}, code=code)
                self.assertEqual((got, outputs["exit-code"], outputs["failures"]), (status, str(code), failures))
                self.assertEqual(json.loads(Path(outputs["sarif-file"]).read_text())["$schema"], "s")
        for fail in ["true", "false"]:
            with self.subTest(code=2, fail=fail):
                got = self.run_action({"fail-on-breach": fail, "sarif": "true"}, code=2)
                self.assertEqual(got, (2, {"exit-code": "2", "failures": "", "sarif-file": ""}))
                self.assertEqual(list(Path(self.prepared["directory"]).glob("*.sarif")), [])

    def test_counts_all_failures_with_a_baseline_and_display_filters(self):
        (self.project / "crap4blood.json").write_text('{"top": 1, "failed": true}')
        outputs = self.run_action({"baseline": "base.json", "fail-on-breach": "false"}, code=1)[1]
        self.assertEqual(outputs["failures"], "3")
        self.assertEqual(self.stdout.getvalue().count("::error"), 2)
        self.assertIn("--baseline", self.runs()[-1])

    def test_format_sarif_writes_the_file_and_the_log(self):
        outputs = self.run_action({"format": "sarif"})[1]
        self.assertTrue(Path(outputs["sarif-file"]).is_relative_to(self.tmp / "runner"))
        self.assertEqual(Path(outputs["sarif-file"]).read_text(), self.stdout.getvalue())
        self.assertEqual(len(self.runs()), 2)

    def test_paths_are_relative_to_the_repository_root(self):
        name = "a:b,c%d é"
        (self.workspace / name).mkdir()
        outputs = self.run_action({"path": name, "sarif": "true"})[1]
        self.assertEqual(self.stdout.getvalue().splitlines(), ["::error file=a%3Ab%2Cc%25d é/src/a b.blood,line=1,endLine=2,title=CRAP::x"] * 2)
        self.assertIn('"uri":"a%3Ab%2Cc%25d%20%C3%A9/src/a%20b.blood"', Path(outputs["sarif-file"]).read_text())
        self.run_action({"path": "."})
        self.assertEqual(self.stdout.getvalue(), REPORTS["github"])
        for report in ["table", "json", "markdown"]:
            self.run_action({"path": name, "format": report})
            self.assertEqual(self.stdout.getvalue(), REPORTS[report])

    def test_repository_root(self):
        inner = self.workspace / "checkout/pkg"
        inner.mkdir(parents=True)
        self.assertEqual(action.repository_prefix(self.workspace, inner), "checkout/pkg")
        self.assertEqual(action.repository_prefix(self.workspace, self.tmp), "")
        (self.workspace / "checkout/.git").mkdir()
        (inner / ".git").write_text("gitdir: a submodule")
        self.assertEqual(action.repository_prefix(self.workspace, inner), "pkg")


class ActionFileTest(unittest.TestCase):
    def test_metadata(self):
        self.assertIn("\nname: CRAP Score for Blood (crap4blood)\n", f"\n{ACTION}")
        self.assertIn("\ndescription: Calculate CRAP scores for Blood functions and fail CI when a function reaches the threshold.\n", ACTION)
        self.assertEqual(yaml_keys(ACTION, "branding"), {"icon": "activity", "color": "red"})
        self.assertEqual(DEFAULTS, {"version": "", "path": ".", "lcov": "", "threshold": "6", "format": "github", "baseline": "",
                                    "config": "", "sarif": "false", "fail-on-breach": "true"})
        self.assertEqual(set(yaml_keys(ACTION, "outputs")), {"exit-code", "failures", "sarif-file"})
        for output, default in [("exit-code", " || '2'"), ("failures", ""), ("sarif-file", "")]:
            self.assertIn(f"value: ${{{{ steps.analyze.outputs.{output} || steps.analyze-windows.outputs.{output}{default} }}}}\n", ACTION)
        self.assertEqual(ACTION.count("description:"), 1 + len(DEFAULTS) + 3)

    def test_each_input_reaches_the_script(self):
        for name in DEFAULTS:
            self.assertEqual(ACTION.count(f"INPUT_{name.upper().replace('-', '_')}: ${{{{ inputs.{name} }}}}\n"), 2)

    def test_steps(self):
        steps = re.split(r"^    - ", ACTION.partition("\n  steps:\n")[2], flags=re.M)[1:]
        scripts = [step for step in steps if "run:" in step]
        self.assertEqual([yaml_value(step, "shell") for step in scripts], ["bash", "pwsh", "bash", "bash", "pwsh"])
        for step in scripts:
            self.assertNotIn("${{", step.partition("run:")[2])
            self.assertNotIn("eval", step)
            windows = yaml_value(step, "shell") == "pwsh"
            self.assertIn(f"if: runner.os {'==' if windows else '!='} 'Windows'", step)
            self.assertEqual('python "$env:GITHUB_ACTION_PATH/scripts/action.py"' in step, windows)
            # The runner changes each other exit code of a pwsh script to 1.
            self.assertEqual(step.rstrip().endswith("[Environment]::Exit($LASTEXITCODE)"), windows)
        self.assertEqual([step.strip() for step in steps if "uses:" in step], ["uses: $/.github/actions/setup-blood"])


if __name__ == "__main__":
    unittest.main()
