#!/usr/bin/env python3
"""Download crap4blood and run it on a project. action.yml runs this script."""
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote

from release import SUMS, TAG, WINDOWS, archive_name, binary_name, require

ROOT = Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/tomiwu/crap4blood/releases"
TARGETS = {"Linux/X64": "linux-x86_64", "macOS/ARM64": "macos-arm64", "Windows/X64": WINDOWS}
INPUTS = ["version", "path", "lcov", "threshold", "format", "baseline", "config", "sarif", "fail-on-breach"]
FORMATS = ["", "table", "json", "markdown", "github", "sarif"]


def command_data(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def command_property(text):
    return command_data(text).replace(":", "%3A").replace(",", "%2C")


def read_inputs(env):
    inputs = {name: env.get("INPUT_" + name.upper().replace("-", "_"), "") for name in INPUTS}
    for name, value in inputs.items():
        require(not re.search(r"[\r\n]", value), f"the input {name} must not contain a line break")
    for name in ("sarif", "fail-on-breach"):
        require(inputs[name] in ("true", "false"), f"the input {name} must be true or false, not {inputs[name]!r}")
    require(inputs["format"] in FORMATS, f"the input format must be one of {', '.join(FORMATS[1:])}, not {inputs['format']!r}")
    require(not inputs["threshold"].startswith("-"), f"the input threshold must be a positive number, not {inputs['threshold']!r}")
    return inputs


def platform_target(system, machine):
    host = f"{system}/{machine}"
    require(host in TARGETS, f"crap4blood has no binary for {host}. The supported platforms are {', '.join(TARGETS)}. Build crap4blood locally")
    return TARGETS[host]


def release_url(test_url):
    require(test_url is None or re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", test_url),
            "CRAP4BLOOD_TEST_RELEASE_URL must be http://127.0.0.1:PORT")
    return test_url or RELEASES


def fetch(url):
    """The final URL after all redirects, and the content."""
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.geturl(), response.read()


def download(url, name):
    try:
        return fetch(url)
    except OSError as error:
        problem = "does not exist" if getattr(error, "code", None) == 404 else "cannot be downloaded"
        raise ValueError(f"{name} {problem}: {error}") from error


def resolve_tag(version, ref, manifest, releases):
    """The release tag for the input `version`. Without it, the version of the Action, and then the latest release."""
    own = re.search(r'^\s*version:\s*"([^"]*)"', manifest, re.M)
    wanted = version or (ref if TAG.fullmatch(ref) else own[1] if own else "latest")
    if wanted == "latest":
        # This page needs no token. It redirects to the latest release, which is never a draft or a prerelease.
        tag = download(f"{releases}/latest", "the latest release of crap4blood")[0].rpartition("/")[2]
        require(TAG.fullmatch(tag), "crap4blood has no published stable release")
        return tag
    tag = f"v{wanted.removeprefix('v')}"
    require(TAG.fullmatch(tag), f"the version must be vX.Y.Z, X.Y.Z or latest, not {wanted!r}")
    return tag


def verified_archive(releases, tag, target):
    name = archive_name(tag, target)
    sums = download(f"{releases}/download/{tag}/{SUMS}", f"the release {tag} for {target} ({SUMS})")[1].decode()
    found = [line.split()[0] for line in sums.splitlines() if line.split()[1:] == [name]]
    require(found, f"the release {tag} has no archive for {target}")
    require(len(found) == 1, f"{SUMS} of {tag} has {len(found)} entries for {name}")
    data = download(f"{releases}/download/{tag}/{name}", f"the archive of {tag} for {target}")[1]
    require(hashlib.sha256(data).hexdigest() == found[0], f"{name} has a wrong checksum")
    return data


def tar_files(data):
    """The name and the content of each member. The content of a member that is not a regular file is None."""
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        return [(member.name, tar.extractfile(member).read() if member.isreg() else None) for member in tar.getmembers()]


def zip_files(data):
    """The same as tar_files. `orig_filename` is the name before zipfile corrects it."""
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        return [(info.orig_filename, packed.read(info) if stat.S_ISREG(info.external_attr >> 16) else None) for info in packed.infolist()]


def install(data, tag, target, directory):
    """Extract the archive and return the path of the binary."""
    files = (zip_files if target == WINDOWS else tar_files)(data)
    expected = sorted(name for name, _ in files) == ["LICENSE", binary_name(target)] and all(content is not None for _, content in files)
    require(expected, f"the archive of {tag} has unexpected files")
    for name, content in files:
        (directory / name).write_bytes(content)
    binary = directory / binary_name(target)
    binary.chmod(0o755)
    printed = subprocess.run([binary, "--version"], stdout=subprocess.PIPE, encoding="utf-8").stdout
    require(printed == f"crap4blood {tag[1:]}\n", f"the binary of {tag} does not run or has a different version: {printed!r}")
    return str(binary)


def read_config(file):
    """The config object, or None for a bad file. crap4blood reports a bad file before it measures the coverage."""
    try:
        config = json.loads(Path(file).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return config if isinstance(config, dict) else None


def needs_bloodwork(lcov, config):
    return not lcov and config is not None and "lcov" not in config


def repository_prefix(workspace, project):
    """The path of the project in its repository. It is empty for the root and for a project outside the workspace."""
    inside = [d for d in (project, *project.parents) if d.is_relative_to(workspace)]
    repositories = [d for d in inside if (d / ".git").exists()]
    root = (repositories or inside or [project])[-1]
    return "" if project == root else project.relative_to(root).as_posix()


def file_argument(value):
    return f"./{value}" if value.startswith("-") else value


def cli_arguments(inputs):
    files = {name: file_argument(inputs[name]) for name in ("lcov", "baseline", "config")}
    options = {"lcov": files["lcov"], "threshold": inputs["threshold"], "baseline": files["baseline"], "config": files["config"]}
    return [file_argument(inputs["path"] or "."), *(word for name, value in options.items() if value for word in (f"--{name}", value))]


def write_outputs(env, outputs):
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as file:
        file.writelines(f"{name}={value}\n" for name, value in outputs.items())


def prepare(env):
    """Check the inputs, install the binary and write the plan for `analyze`."""
    inputs = read_inputs(env)
    target = platform_target(env["RUNNER_OS"], env["RUNNER_ARCH"])
    releases = release_url(env.get("CRAP4BLOOD_TEST_RELEASE_URL"))
    project = Path(inputs["path"] or ".").resolve()
    file = Path(inputs["config"] or project / "crap4blood.json")
    config = read_config(file) if inputs["config"] or file.exists() else {}
    bloodwork = needs_bloodwork(inputs["lcov"], config)
    require(not (bloodwork and target == WINDOWS), "bloodwork does not run on Windows. Set the input lcov to an LCOV file")
    tag = resolve_tag(inputs["version"], env.get("ACTION_REF", ""), (ROOT / "package.blood").read_text(encoding="utf-8"), releases)
    directory = Path(tempfile.mkdtemp(prefix="crap4blood-", dir=env["RUNNER_TEMP"]))
    binary = install(verified_archive(releases, tag, target), tag, target, directory)
    report_format = inputs["format"] or (config or {}).get("format", "table")
    plan = {
        "command": [binary, *cli_arguments(inputs)],
        "format_option": ["--format", inputs["format"]] if inputs["format"] else [],
        "format": report_format,
        "sarif": inputs["sarif"] == "true" or report_format == "sarif",
        "fail_on_breach": inputs["fail-on-breach"] == "true",
        "prefix": repository_prefix(Path.cwd().resolve(), project),
        "bloodwork": bloodwork,
    }
    (directory / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    write_outputs(env, {"directory": directory, "bloodwork": json.dumps(bloodwork)})
    return 0


def from_repository_root(report, report_format, prefix):
    """GitHub needs paths from the repository root in annotations and in SARIF."""
    if prefix and report_format == "github":
        return re.sub(r"^::error file=", lambda start: f"{start[0]}{command_property(prefix)}/", report, flags=re.M)
    if prefix and report_format == "sarif":
        log = json.loads(report, object_hook=lambda o: {**o, "uri": f"{quote(prefix)}/{o['uri']}"} if "uri" in o else o)
        return json.dumps(log, ensure_ascii=False, separators=(",", ":")) + "\n"
    return report


def analyze(env):
    """Write the selected report, count the failures and write the SARIF file."""
    directory = Path(env["DIRECTORY"])
    plan = json.loads((directory / "plan.json").read_text(encoding="utf-8"))
    measured = directory / "coverage.info"
    # The bloodwork in action-bin keeps the LCOV file of the first run, so that the tests run only once.
    tools = {
        **env, "PATH": f"{ROOT / 'scripts/action-bin'}{os.pathsep}{env['PATH']}",
        "CRAP4BLOOD_BLOODWORK": shutil.which("bloodwork", path=env["PATH"]) or "bloodwork", "CRAP4BLOOD_LCOV": str(measured),
    } if plan["bloodwork"] else env

    def run(*options):
        lcov = ["--lcov", str(measured)] if measured.exists() else []
        done = subprocess.run([*plan["command"], *lcov, *options], stdout=subprocess.PIPE, env=tools)
        require(done.returncode in (0, 1), f"crap4blood stopped with exit code {done.returncode}")
        return done.returncode, done.stdout.decode()

    code, text = run(*plan["format_option"])
    report = from_repository_root(text, plan["format"], plan["prefix"])
    sys.stdout.write(report)
    sys.stdout.flush()
    failures = json.loads(run("--summary", "--format", "json")[1])["summary"]["failed"]
    require(code == int(failures > 0), f"crap4blood has exit code {code}, but the summary has {failures} failures")
    sarif_file = directory / "crap4blood.sarif" if plan["sarif"] else ""
    if sarif_file:
        sarif = report if plan["format"] == "sarif" else from_repository_root(run("--format", "sarif")[1], "sarif", plan["prefix"])
        sarif_file.write_bytes(sarif.encode())
    write_outputs(env, {"exit-code": code, "failures": failures, "sarif-file": sarif_file})
    return code if plan["fail_on_breach"] else 0


def main(argv):
    env = dict(os.environ)
    try:
        os.chdir(env["GITHUB_WORKSPACE"])
        return {"prepare": prepare, "analyze": analyze}[argv[0]](env)
    except (ValueError, OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"::error::{command_data(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main(sys.argv[1:]))
