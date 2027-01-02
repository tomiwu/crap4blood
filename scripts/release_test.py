#!/usr/bin/env python3
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repo import RELEASE, ROOT, job_names, job_text, needed_jobs, yaml_keys
from release import archive_name, changelog_entry, next_v0, parse_sums, version_key

SCRIPT = ROOT / "scripts/release.py"
WORKFLOW = (ROOT / RELEASE).read_text(encoding="utf-8")
SUMS = "SHA256SUMS.txt"
LINUX = "crap4blood-v0.1.0-linux-x86_64.tar.gz"
MACOS = "crap4blood-v0.1.0-macos-arm64.tar.gz"
WINDOWS = "crap4blood-v0.1.0-windows-x86_64.zip"
CHANGELOG = """# Changelog

## [Unreleased]

## [0.2.0] - 2027-02-01

### Added

- Second.

## [0.1.0] - 2027-01-01

### Added

- First.

## [0.0.9] - 2026-12-01

- Old.

[0.1.0]: https://example.com/v0.1.0
"""

# The fake keeps the releases in gh.json. It changes v0 in the temporary origin repository.
FAKE_GH = f"#!{sys.executable}\n" + r'''
import hashlib, json, os, subprocess, sys
from pathlib import Path
home, args = Path(os.environ["FAKE_GH"]), sys.argv[1:]
state = json.loads((home / "gh.json").read_text())
with (home / "gh.log").open("a") as log:
    log.write(" ".join(args) + "\n")

def git(*words):
    subprocess.run(["git", "-C", str(home / "origin"), *words], check=True, stdout=subprocess.DEVNULL)

def value(name):
    return next(a.partition("=")[2] for a in args if a.startswith(name + "="))

release = next((r for r in state if len(args) > 2 and r["tag_name"] == args[2]), None)
if args[0] == "api" and "--paginate" in args:
    sys.stdout.writelines(json.dumps(r) + "\n" for r in state)
elif args[0] == "api" and "/releases/assets/" in args[-1]:
    sys.stdout.write((home / "assets" / args[-1].rpartition("/")[2]).read_text())
elif args[:3] == ["api", "-X", "POST"]:
    git("update-ref", value("ref"), value("sha"), "0" * 40)
elif args[:3] == ["api", "-X", "PATCH"]:
    git("show-ref", "--verify", "refs/tags/v0")
    git("update-ref", "refs/tags/v0", value("sha"))
elif args[1] == "create" and release is None and {"--draft", "--verify-tag"} <= set(args):
    git("show-ref", "--verify", f"refs/tags/{args[2]}")
    notes, title = args[args.index("--notes") + 1], args[args.index("--title") + 1]
    state.append({"tag_name": args[2], "draft": True, "prerelease": False, "assets": [], "notes": notes, "title": title})
elif args[1] == "upload" and release:
    path = Path(args[3])
    old = [a for a in release["assets"] if a["name"] == path.name]
    if old and "--clobber" not in args:
        sys.exit("already exists")
    number = len(list((home / "assets").iterdir()))
    (home / "assets" / str(number)).write_bytes(path.read_bytes())
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    asset = {"name": path.name, "digest": digest, "id": number, "state": "uploaded"}
    release["assets"] = [a for a in release["assets"] if a not in old] + [asset]
elif args[1] == "edit" and release and "--draft=false" in args:
    release["draft"] = False
else:
    sys.exit(f"unexpected call: {args}")
(home / "gh.json").write_text(json.dumps(state))
'''


class PureTest(unittest.TestCase):
    def test_valid_tags(self):
        self.assertEqual(version_key("v0.1.0"), (0, 1, 0))
        self.assertGreater(version_key("v0.10.0"), version_key("v0.9.9"))

    def test_invalid_tags(self):
        for tag in ["", "v0", "v1", "0.1.0", "v0.1", "v0.1.0-rc.1", "v0.1.0+1", "v00.1.0", "v0.01.0", "v0.1.00",
                    "v0.1.0\n", "v0.1.0.0", "V0.1.0", "v٠.1.0"]:
            with self.subTest(tag=tag):
                self.assertRaises(ValueError, version_key, tag)

    def test_the_entry_between_other_entries(self):
        self.assertEqual(changelog_entry(CHANGELOG, "0.1.0"), "### Added\n\n- First.")
        self.assertEqual(changelog_entry(CHANGELOG, "0.0.9"), "- Old.")

    def test_invalid_entries(self):
        for name, text in {
            "missing": CHANGELOG.replace("## [0.1.0]", "## [0.1.1]"),
            "duplicate": CHANGELOG + "\n## [0.1.0] - 2027-01-02\n\n- Again.\n",
            "empty": CHANGELOG.replace("- First.", ""),
            "no date": CHANGELOG.replace("## [0.1.0] - 2027-01-01", "## [0.1.0]"),
            "wrong date": CHANGELOG.replace("2027-01-01", "2027-13-01"),
            "other characters": CHANGELOG.replace("## [0.1.0]", "## [0x1.0]"),
        }.items():
            with self.subTest(name=name):
                self.assertRaises(ValueError, changelog_entry, text, "0.1.0")

    def test_checksum_lines_have_the_standard_format(self):
        digest = "a" * 64
        self.assertEqual(parse_sums(f"{digest}  a.tar.gz\n"), {"a.tar.gz": digest})
        for text in [f"{digest} a.tar.gz\n", f"{digest.upper()}  a.tar.gz\n", "x\n"]:
            with self.subTest(text=text):
                self.assertRaises(ValueError, parse_sums, text)

    def test_v0_goes_only_to_the_newest_release(self):
        tags = {"v0.1.0": "a", "v0.2.0": "b", "v0.10.0": "c", "v1.0.0": "d"}
        self.assertEqual(next_v0(tags, ["v0.1.0"]), "v0.1.0")
        self.assertEqual(next_v0({**tags, "v0": "a"}, ["v0.1.0", "v0.10.0", "v0.2.0", "v1.0.0"]), "v0.10.0")
        self.assertIsNone(next_v0({**tags, "v0": "b"}, ["v0.1.0", "v0.2.0"]))
        self.assertIsNone(next_v0(tags, ["v1.0.0"]))
        self.assertRaises(ValueError, next_v0, {**tags, "v0": "x"}, ["v0.1.0"])

    def test_the_repository_is_ready_for_its_version(self):
        version = re.search(r'version: "(.*)"', (ROOT / "package.blood").read_text(encoding="utf-8"))[1]
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertTrue(changelog_entry(changelog, version))
        self.assertLess(changelog.index("## [Unreleased]\n"), changelog.index(f"## [{version}]"))
        self.assertIn(f'pub fn version() -> str {{\n    "{version}"\n}}', (ROOT / "src/report.blood").read_text(encoding="utf-8"))


class ScriptTest(unittest.TestCase):
    """Run the script in a temporary clone with a temporary origin and a fake gh."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.work = self.home / "work"
        for name in ["bin", "assets"]:
            (self.home / name).mkdir()
        (self.home / "gh.json").write_text("[]")
        (self.home / "gh.log").write_text("")
        self.write_tool(self.home / "bin/gh", FAKE_GH)
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_", "GITHUB_"))}
        people = {f"GIT_{who}_{key}": value for who in ["AUTHOR", "COMMITTER"]
                  for key, value in [("NAME", "Test"), ("EMAIL", "test@example.com")]}
        self.env = {**clean, **people, "GIT_CONFIG_GLOBAL": os.devnull, "FAKE_GH": str(self.home),
                    "PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        self.call("git", "init", "-q", "--bare", "-b", "main", str(self.home / "origin"), cwd=self.home)
        self.call("git", "clone", "-q", str(self.home / "origin"), str(self.work), cwd=self.home)
        self.call("git", "switch", "-q", "-c", "main")
        (self.work / "CHANGELOG.md").write_text(CHANGELOG)
        (self.work / "LICENSE").write_text("invented license\n")
        self.commits = {"v0.1.0": self.release_commit("0.1.0")}

    @staticmethod
    def write_tool(path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def call(self, *args, cwd=None):
        return subprocess.run(args, cwd=cwd or self.work, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def script(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=self.work, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout if ok else result.stderr

    def release_commit(self, version, push="main"):
        """Commit a version and push an annotated tag for it."""
        (self.work / "package.blood").write_text(f'Package {{\n    name: "crap4blood"\n    version: "{version}"\n}}\n')
        self.call("git", "add", "-A")
        self.call("git", "commit", "-q", "-m", version)
        self.call("git", "tag", "-a", f"v{version}", "-m", version)
        self.call("git", "push", "-q", "origin", f"HEAD:{push}", f"v{version}")
        return self.call("git", "rev-parse", "HEAD")

    def package(self, target, tag="v0.1.0", content="", out=None):
        binary = self.home / "crap4blood"
        self.write_tool(binary, f"#!/bin/sh\necho 'crap4blood {tag[1:]}'\n# {target} {content}\n")
        directory = out or self.home / "dist" / target
        self.script("package", tag, target, binary, directory)
        return directory / archive_name(tag, target)

    def publish(self, tag="v0.1.0", directory="dist", ok=True):
        return self.script("publish", tag, self.commits[tag], self.home / directory, ok=ok)

    def releases(self):
        return json.loads((self.home / "gh.json").read_text())

    def change_release(self, **fields):
        (self.home / "gh.json").write_text(json.dumps([{**r, **fields} for r in self.releases()]))

    def keep_assets(self, *names):
        self.change_release(assets=[a for a in self.releases()[0]["assets"] if a["name"] in names])

    def asset(self, name):
        found = next(a for a in self.releases()[0]["assets"] if a["name"] == name)
        return (self.home / "assets" / str(found["id"])).read_bytes()

    def sums(self):
        return parse_sums(self.asset(SUMS).decode())

    def writes(self):
        """The gh calls that change something, and an empty log for the next calls."""
        log = self.home / "gh.log"
        lines = [line for line in log.read_text().splitlines() if re.match(r"release |api -X ", line)]
        log.write_text("")
        return lines

    def v0(self):
        return self.call("git", "ls-remote", "origin", "refs/tags/v0").partition("\t")[0]

    def test_check_resolves_an_annotated_tag(self):
        commit = self.commits["v0.1.0"]
        self.assertNotEqual(self.call("git", "rev-parse", "v0.1.0"), commit)
        self.assertEqual(self.script("check", "v0.1.0", "false"), f"commit={commit}\npublish=true\n")

    def test_check_reads_the_tagged_commit_and_not_the_selected_ref(self):
        self.release_commit("0.2.0")
        self.assertIn(self.commits["v0.1.0"], self.script("check", "v0.1.0", "false"))

    def test_check_errors(self):
        self.assertIn("vX.Y.Z", self.script("check", "v0", "false", ok=False))
        self.assertIn("does not exist", self.script("check", "v0.2.0", "false", ok=False))
        self.call("git", "push", "-q", "origin", "v0.1.0^{}:refs/tags/v0.2.0")
        self.assertIn("package.blood has version 0.1.0", self.script("check", "v0.2.0", "false", ok=False))
        self.release_commit("0.3.0")
        self.assertIn("0 entries for 0.3.0", self.script("check", "v0.3.0", "false", ok=False))

    def test_a_release_must_be_on_main(self):
        self.release_commit("0.2.0", push="other")
        self.assertIn("is not on main", self.script("check", "v0.2.0", "false", ok=False))
        self.assertIn("publish=false", self.script("check", "v0.2.0", "true"))

    def test_a_dry_run_can_use_a_new_tag_and_calls_no_gh(self):
        self.call("git", "push", "-q", "origin", ":refs/tags/v0.1.0")
        self.assertEqual(self.script("check", "v0.1.0", "true"), f"commit={self.commits['v0.1.0']}\npublish=false\n")
        self.assertIn("package.blood has version", self.script("check", "v0.2.0", "true", ok=False))
        self.package("linux-x86_64")
        self.assertEqual((self.home / "gh.log").read_text(), "")
        self.assertEqual(self.v0(), "")

    def test_archives_and_checksums(self):
        for target in ["linux-x86_64", "macos-arm64"]:
            with self.subTest(target=target):
                archive = self.package(target)
                with tarfile.open(archive) as tar:
                    self.assertEqual([(m.name, m.mode, m.isfile()) for m in tar], [("crap4blood", 0o755, True), ("LICENSE", 0o644, True)])
                    self.assertEqual(tar.extractfile("LICENSE").read(), b"invented license\n")
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                self.assertEqual((archive.parent / SUMS).read_bytes(), f"{digest}  {archive.name}\n".encode())
                self.assertEqual(archive.read_bytes(), self.package(target).read_bytes())

    def test_the_windows_archive_is_a_reproducible_zip(self):
        archive = self.package("windows-x86_64")
        self.assertEqual(archive.name, WINDOWS)
        with zipfile.ZipFile(archive) as packed:
            self.assertEqual([(i.filename, i.external_attr >> 16, i.create_system) for i in packed.infolist()],
                             [("crap4blood.exe", 0o100755, 3), ("LICENSE", 0o100644, 3)])
            self.assertEqual(packed.read("LICENSE"), b"invented license\n")
        before = archive.read_bytes()
        self.assertEqual((archive.parent / SUMS).read_bytes(), f"{hashlib.sha256(before).hexdigest()}  {WINDOWS}\n".encode())
        os.utime(self.work / "LICENSE", (0, 0))
        self.assertEqual(self.package("windows-x86_64").read_bytes(), before)

    def test_checksums_are_sorted_by_file_name(self):
        out = self.home / "all"
        for target in ["windows-x86_64", "macos-arm64", "linux-x86_64"]:
            self.package(target, out=out)
        self.assertEqual(list(parse_sums((out / SUMS).read_text())), [LINUX, MACOS, WINDOWS])

    def test_package_rejects_a_binary_with_a_different_version(self):
        tool = self.home / "old"
        self.write_tool(tool, "#!/bin/sh\necho 'crap4blood 0.0.9'\n")
        self.assertIn("0.0.9", self.script("package", "v0.1.0", "linux-x86_64", tool, self.home / "dist", ok=False))
        self.assertFalse((self.home / "dist").exists())

    def test_the_linux_release_is_a_draft_until_all_files_are_there(self):
        self.package("linux-x86_64")
        self.publish()
        calls = [" ".join(line.split()[:2]) for line in self.writes()]
        self.assertEqual(calls, ["release create", "release upload", "release upload", "release edit"])
        release, = self.releases()
        self.assertEqual((release["title"], release["notes"]), ("crap4blood v0.1.0", "### Added\n\n- First."))
        self.assertFalse(release["draft"])
        self.assertEqual(self.sums(), {LINUX: hashlib.sha256(self.asset(LINUX)).hexdigest()})
        self.publish()
        self.assertEqual(self.writes(), [])

    def test_the_macos_update_keeps_the_linux_checksum(self):
        self.package("linux-x86_64")
        self.publish()
        before = self.sums()
        self.writes()
        self.package("macos-arm64")
        self.publish()
        self.assertEqual([Path(line.split()[3]).name for line in self.writes()], [MACOS, SUMS])
        self.assertEqual(self.sums(), {**before, MACOS: hashlib.sha256(self.asset(MACOS)).hexdigest()})

    def test_macos_and_windows_can_be_published_in_any_order(self):
        linux = self.package("linux-x86_64")
        optional = {name: self.package(target, out=self.home / target / target) for name, target in [(MACOS, "macos-arm64"), (WINDOWS, "windows-x86_64")]}
        want = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in [linux, *optional.values()]}
        for order in [[MACOS, WINDOWS], [WINDOWS, MACOS]]:
            with self.subTest(order=order):
                (self.home / "gh.json").write_text("[]")
                self.publish()
                self.writes()
                for name in order:
                    for changed in [[name, SUMS], []]:
                        self.publish(directory=optional[name].parent.parent)
                        self.assertEqual([Path(line.split()[3]).name for line in self.writes()], changed)
                self.assertEqual(self.sums(), want)
                self.assertEqual(sorted(a["name"] for a in self.releases()[0]["assets"]), [SUMS, *sorted(want)])

    def test_a_rerun_completes_missing_files(self):
        for target in ["linux-x86_64", "macos-arm64", "windows-x86_64"]:
            self.package(target)
        self.publish()
        complete = self.sums()
        for kept in [[], [LINUX], [SUMS], [LINUX, MACOS], [LINUX, WINDOWS], [LINUX, SUMS], [LINUX, MACOS, SUMS]]:
            for draft in [True, False]:
                with self.subTest(kept=kept, draft=draft):
                    self.keep_assets(*kept)
                    self.change_release(draft=draft)
                    self.publish()
                    self.assertEqual(self.sums(), complete)
                    self.assertEqual(sorted(a["name"] for a in self.releases()[0]["assets"]), [SUMS, LINUX, MACOS, WINDOWS])
                    self.assertFalse(self.releases()[0]["draft"])

    def test_a_rerun_replaces_an_incomplete_upload(self):
        archive = self.package("linux-x86_64")
        self.publish()
        broken = {"name": LINUX, "digest": None, "id": 0, "state": "starter"}
        self.change_release(draft=True, assets=[broken])
        self.publish()
        self.assertEqual(self.asset(LINUX), archive.read_bytes())

    def test_a_rerun_never_replaces_an_archive(self):
        archive = self.package("linux-x86_64").read_bytes()
        self.publish()
        self.writes()
        self.package("linux-x86_64", content="other")
        self.publish()
        self.assertEqual(self.writes(), [])
        self.keep_assets(LINUX)
        self.assertIn(LINUX, self.publish(ok=False))
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.asset(LINUX), archive)

    def test_a_rerun_rejects_files_that_do_not_agree(self):
        self.package("linux-x86_64")
        self.publish()
        good = self.releases()[0]["assets"]
        self.writes()
        for name, change in {
            "changed archive": lambda a: {**a, "digest": "sha256:" + "0" * 64} if a["name"] == LINUX else a,
            "no digest": lambda a: {**a, "digest": None} if a["name"] == LINUX else a,
            "unknown file": lambda a: {**a, "name": "other.zip"} if a["name"] == LINUX else a,
        }.items():
            with self.subTest(name=name):
                self.change_release(assets=[change(a) for a in good])
                self.publish(ok=False)
                self.assertEqual(self.writes(), [])

    def test_a_release_needs_the_linux_archive(self):
        self.package("macos-arm64")
        self.assertIn(LINUX, self.publish(ok=False))
        self.assertEqual(self.writes(), [])

    def test_a_moved_tag_is_not_published(self):
        self.package("linux-x86_64")
        self.release_commit("0.2.0")
        self.call("git", "push", "-q", "-f", "origin", "HEAD:refs/tags/v0.1.0")
        self.assertIn("does not point to", self.publish(ok=False))
        self.assertEqual(self.writes(), [])

    def test_v0_follows_the_newest_release(self):
        first = self.commits["v0.1.0"]
        self.package("linux-x86_64")
        self.publish()
        self.script("move-v0", "v0.1.0")
        self.assertEqual(self.v0(), first)
        second = self.commits["v0.2.0"] = self.release_commit("0.2.0")
        self.assertIn("v0.2.0 is not published", self.script("move-v0", "v0.2.0", ok=False))
        self.package("linux-x86_64", "v0.2.0", out=self.home / "dist2")
        self.publish("v0.2.0", "dist2")
        self.script("move-v0", "v0.2.0")
        self.assertEqual(self.v0(), second)
        self.writes()
        self.publish()
        self.script("move-v0", "v0.1.0")
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.v0(), second)
        self.assertEqual(self.call("git", "ls-remote", "origin", "refs/tags/v0.1.0^{}").split("\t")[0], first)

    def test_an_older_version_is_not_the_latest_release(self):
        self.commits["v0.2.0"] = self.release_commit("0.2.0")
        self.package("linux-x86_64", "v0.2.0", out=self.home / "dist2")
        self.publish("v0.2.0", "dist2")
        self.assertIn("--latest=true", self.writes()[-1])
        self.package("linux-x86_64")
        self.publish()
        self.assertIn("--latest=false", self.writes()[-1])


class WorkflowTest(unittest.TestCase):
    def test_triggers(self):
        self.assertEqual(set(yaml_keys(WORKFLOW, "on")), {"push", "workflow_dispatch"})
        pattern = re.search(r'^    tags: \["(.*)"\]$', WORKFLOW, re.M)[1].replace(".", r"\.")
        self.assertTrue(re.fullmatch(pattern, "v0.1.0"))
        self.assertIsNone(re.fullmatch(pattern, "v0"))
        self.assertRegex(WORKFLOW, r"dry-run:\n(?:        .*\n)*        default: true\n")

    def test_only_publication_jobs_can_write(self):
        self.assertEqual(yaml_keys(WORKFLOW, "permissions"), {"contents": "read"})
        writers = [job for job in job_names(WORKFLOW) if "contents: write" in job_text(WORKFLOW, job)]
        self.assertEqual(writers, ["release", "publish-macos", "publish-windows"])
        self.assertIn("needs.validate.outputs.publish == 'true'", job_text(WORKFLOW, "release"))
        for job in writers:
            with self.subTest(job=job):
                self.assertIn("    concurrency:\n      group: release-publication\n", job_text(WORKFLOW, job))

    def test_the_linux_release_does_not_wait_for_an_optional_platform(self):
        self.assertEqual(needed_jobs(WORKFLOW, "release"), {"validate", "build-linux"})
        for name, runner, artifacts in [("macos", "macos-15", "macos-arm64"), ("windows", "windows-latest", "windows-x86_64")]:
            build, publish = job_text(WORKFLOW, f"build-{name}"), job_text(WORKFLOW, f"publish-{name}")
            self.assertEqual(needed_jobs(WORKFLOW, f"build-{name}"), {"validate"})
            self.assertEqual(needed_jobs(WORKFLOW, f"publish-{name}"), {"validate", "build-linux", "release", f"build-{name}"})
            for line in ["    continue-on-error: true\n", "    timeout-minutes: 15\n", f"    runs-on: {runner}\n"]:
                with self.subTest(name=name, line=line):
                    self.assertIn(line, build)
            self.assertIn(f"needs.build-{name}.outputs.complete == 'true'", publish)
            self.assertIn(f'pattern: "{{linux-x86_64,{artifacts}}}"\n', publish)

    def test_shell_scripts_get_inputs_only_from_env(self):
        lines = WORKFLOW.splitlines()
        runs = [i for i, line in enumerate(lines) if re.match(r"\s*(?:- )?run:", line)]
        self.assertTrue(runs)
        for i in runs:
            indent = lines[i].index("run:")
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent), len(lines))
            with self.subTest(line=i + 1):
                self.assertNotIn("${{", "\n".join(lines[i:end]))


if __name__ == "__main__":
    unittest.main()
