#!/usr/bin/env python3
"""End-to-end test: crap4blood.json of the project, --config and --no-config.
Usage: python3 -I scripts/e2e_config.py BINARY
It works in a temporary directory and uses invented data only.
"""
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
CONFIGS = FIXTURES / "config"
PROJECT_OPTIONS = ["--threshold", "20.5", "--format", "json", "--top", "2", "--sort", "name", "--exclude", "src/generated/**",
                   "--exclude-fn", "sample.Counter.*", "--lcov", "sample/coverage.lcov"]
BAD = {
    "conflict": "--summary cannot be used with --top",
    "duplicate": "`threshold`",
    "null": "sort must not be null",
    "type": "`top`",
    "unknown": "`json`",
    "value": "threshold needs a positive finite number, not: 0",
    "comma": "expected",
}


def check(name, ok, detail=""):
    if not ok:
        print(f"e2e_config FAIL: {name}\n{detail}", file=sys.stderr)
        sys.exit(1)
    print(f"e2e_config ok: {name}")


def run(binary, cwd, *args):
    done = subprocess.run([binary, *map(str, args)], cwd=cwd, capture_output=True, check=False)
    return done.returncode, done.stdout, done.stderr.decode()


def expect(name, result, code, out):
    got, stdout, err = result
    check(name, got == code and stdout == out and not err, f"exit code {got}, expected {code}\n{stdout.decode()}{err}")


def expect_error(name, result, message):
    code, stdout, err = result
    check(name, code == 2 and not stdout and err.startswith("crap4blood: ") and message in err, f"exit code {code}\n{stdout.decode()}{err}")


def use(project, name):
    shutil.copy(CONFIGS / f"{name}.json", project / "crap4blood.json")


def discovery_cases(binary, work, project):
    table = (FIXTURES / "sample.expected").read_bytes()
    lcov = ["--lcov", "sample/coverage.lcov"]
    options = run(binary, work, "sample", *PROJECT_OPTIONS)
    check("the options of project.json pass", options[0] == 0 and options[1].count(b'"name"') == 2, str(options))
    use(project, "project")
    expect("the config of the project is the same as the options", run(binary, work, "sample"), 0, options[1])
    expect("the config of the current directory as the project", run(binary, project), 0, options[1])
    expect("--no-config", run(binary, work, "sample", "--no-config", *lcov), 1, table)
    shutil.copy(project / "crap4blood.json", work / "crap4blood.json")
    (project / "crap4blood.json").unlink()
    expect("a config in the current directory or a parent directory is not read", run(binary, work, "sample", *lcov), 1, table)
    use(project, "bad-unknown")
    for option in ["--help", "--version"]:
        check(f"{option} reads no config", run(binary, project, option)[0] == 0)


def explicit_cases(binary, work, project):
    use(project, "bad-unknown")
    (work / "own").mkdir()
    shutil.copy(project / "coverage.lcov", work / "own")
    text = (CONFIGS / "summary.json").read_bytes()
    (work / "own" / "c.json").write_bytes(b"\xef\xbb\xbf" + text.replace(b"\n", b"\r\n"))
    summary = (FIXTURES / "sample-summary.expected").read_bytes()
    expect("--config with a byte order mark and CRLF, from another directory", run(binary, work, "sample", "--config", "own/c.json"), 1, summary)
    expect("--config with an absolute path", run(binary, project, "--config", work / "own" / "c.json"), 1, summary)
    expect_error("a missing explicit config", run(binary, work, "sample", "--config", "none.json"), "cannot read none.json")
    expect_error("an empty config name", run(binary, work, "sample", "--config", ""), "--config needs a file name")
    expect_error("--config and --no-config", run(binary, work, "sample", "--no-config", "--config", "own/c.json"), "--config cannot be used with --no-config")


def override_cases(binary, work, project):
    use(project, "project")
    plain = ["--threshold", "6", "--format", "table", "--top", "99", "--sort", "crap", "--exclude", "none", "--exclude-fn", "none"]
    expect("options replace the config values", run(binary, work, "sample", *plain), 1, (FIXTURES / "sample.expected").read_bytes())
    summary = run(binary, work, "sample", "--summary", "--threshold", "6", "--exclude-fn", "none")
    expect("--summary ignores the display keys", summary, 1, (FIXTURES / "sample-summary.expected.json").read_bytes())
    use(project, "summary")
    expect("--failed ignores the summary key", run(binary, work, "sample", "--failed"), 1, (FIXTURES / "sample-failed.expected").read_bytes())
    expect("--format github ignores the summary key", run(binary, work, "sample", "--format", "github"), 1, (FIXTURES / "sample.expected.github").read_bytes())


def baseline_cases(binary, work, project):
    use(project, "baseline")
    saved = project / "crap4blood-baseline.json"
    expect("--write-baseline ignores the baseline key", run(binary, work, "sample", "--write-baseline", saved), 0, b"")
    check("the baseline is equal to the fixture", saved.read_bytes() == (FIXTURES / "sample-baseline.json").read_bytes())
    expect("the baseline of the config", run(binary, work, "sample"), 0, b"PASS 0 regressions\n")
    saved.write_bytes(saved.read_bytes().replace(b'"crap":20.0', b'"crap":19.5'))
    expect("a regression", run(binary, work, "sample"), 1, b"REGRESSION src/main.blood:15 sample.untested 19.50 -> 20.00\nFAIL 1 regressions\n")
    (work / "link.json").symlink_to(project / "crap4blood.json")
    for target in ["sample/crap4blood.json", "link.json"]:
        expect_error(f"do not replace the config {target}", run(binary, work, "sample", "--write-baseline", target), "must not replace the input file")
    check("the config did not change", (project / "crap4blood.json").read_bytes() == (CONFIGS / "baseline.json").read_bytes())


def bad_cases(binary, work, project):
    check("each bad fixture has a case", {f.stem for f in CONFIGS.glob("bad-*.json")} == {f"bad-{name}" for name in BAD})
    for name, message in BAD.items():
        use(project, f"bad-{name}")
        result = run(binary, work, "sample", "--threshold", "99", "--lcov", "sample/coverage.lcov")
        expect_error(f"bad config {name}", result, message)
        check(f"bad config {name} names the file", "invalid config sample/crap4blood.json: " in result[2], result[2])
    (project / "crap4blood.json").write_bytes("{}".encode("utf-16"))
    expect_error("bad config UTF-16", run(binary, work, "sample"), "cannot read sample/crap4blood.json")


def run_cases(cases, binary):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        project = work / "sample"
        shutil.copytree(ROOT / "tests" / "sample", project)
        shutil.copy(FIXTURES / "sample.lcov", project / "coverage.lcov")
        cases(binary, work, project)


def main(binary):
    binary = str(Path(binary).resolve())
    groups = (discovery_cases, explicit_cases, override_cases, baseline_cases, bad_cases)
    with ThreadPoolExecutor() as pool:
        for done in [pool.submit(run_cases, cases, binary) for cases in groups]:
            done.result()
    print("e2e_config: all checks passed")


if __name__ == "__main__":
    main(sys.argv[1])
