#!/usr/bin/env python3
"""End-to-end test: --write-baseline writes the full JSON report, --baseline fails only on a regression.
Usage: python3 -I scripts/e2e_baseline.py BINARY
It works in a temporary directory and uses invented data only.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
LCOV = FIXTURES / "sample.lcov"
BASELINE = FIXTURES / "sample-baseline.json"
ADDED = "\npub fn added(a: bool, b: bool) -> i64 {\n    if a && b {\n        1\n    } else {\n        2\n    }\n}\n"


def check(name, ok, detail=""):
    if not ok:
        print(f"e2e_baseline FAIL: {name}\n{detail}", file=sys.stderr)
        sys.exit(1)
    print(f"e2e_baseline ok: {name}")


def run(binary, cwd, *args):
    done = subprocess.run([binary, *map(str, args)], cwd=cwd, capture_output=True, check=False)
    return done.returncode, done.stdout, done.stderr.decode()


def expect(name, result, code, out=None):
    got, stdout, err = result
    check(name, got == code and out in (None, stdout), f"exit code {got}, expected {code}\n{stdout.decode()}{err}")


def expect_error(name, result, message):
    code, stdout, err = result
    check(name, code == 2 and not stdout and err.startswith("crap4blood: ") and message in err, f"exit code {code}\n{stdout.decode()}{err}")


def write_cases(binary, work, project):
    def write(target, *args):
        return run(binary, work, project, "--lcov", LCOV, "--write-baseline", target, *args)

    expect("write a baseline to a relative path", write("new.json"), 0, b"")
    check("the baseline is equal to the fixture", (work / "new.json").read_bytes() == BASELINE.read_bytes())
    (work / "new.json").write_text("old", encoding="utf-8")
    expect("replace a baseline", write("new.json", "--threshold", "20.5"), 0, b"")
    check("the baseline has the threshold", b'{"threshold":20.5,"passed":true,' in (work / "new.json").read_bytes())
    expect_error("a missing parent directory", write("none/new.json"), "cannot write none/new.json")
    check("no parent directory is created", not (work / "none").exists())
    (work / "link").symlink_to(project, target_is_directory=True)
    (work / "source_link").symlink_to(project / "src" / "main.blood")
    lcov = work / "own.lcov"
    shutil.copy(LCOV, lcov)
    inputs = [project / "package.blood", project / "src" / "main.blood", "link/src/../src/main.blood", "source_link", "own.lcov"]
    for target in inputs:
        before = (work / target).read_bytes()
        result = run(binary, work, project, "--lcov", lcov, "--exclude-fn", "sample.untested", "--write-baseline", target)
        expect_error(f"do not write to the input {Path(target).name}", result, "must not replace the input file")
        check("the input did not change", (work / target).read_bytes() == before)
    before = (work / "new.json").read_bytes()
    failed = run(binary, work, project, "--lcov", FIXTURES / "sample-malformed.lcov", "--write-baseline", "new.json")
    expect_error("a failed analysis", failed, "invalid LCOV")
    check("a failed analysis keeps the baseline", (work / "new.json").read_bytes() == before)


def compare_cases(binary, work, project):
    def compare(baseline, *args):
        return run(binary, work, project, "--lcov", LCOV, "--baseline", baseline, *args)

    expect("the same state", compare(BASELINE), 0, b"PASS 0 regressions\n")
    text = BASELINE.read_bytes()
    (work / "bom.json").write_bytes(b"\xef\xbb\xbf" + text.replace(b"\n", b"\r\n"))
    expect("a baseline with a byte order mark and CRLF", compare("bom.json"), 0, b"PASS 0 regressions\n")

    source = project / "src" / "main.blood"
    source.write_text(source.read_text(encoding="utf-8") + ADDED, encoding="utf-8")
    old = json.loads(text)
    old["functions"] = [f for f in old["functions"] if f["name"] != "sample.identity"]
    old["functions"].append({**old["functions"][0], "name": "sample.gone", "crap": 2.5})
    for function in old["functions"]:
        function["crap"] = {"sample.untested": 19.5, "sample.main": 3.0}.get(function["name"], function["crap"])
        function["start"], function["end"] = function["start"] + 100, function["end"] + 100
    (work / "old.json").write_text(json.dumps(old), encoding="utf-8")
    expect("regressions, table", compare("old.json"), 1, (FIXTURES / "sample-regression.expected").read_bytes())
    expect("regressions, JSON", compare("old.json", "--json"), 1, (FIXTURES / "sample-regression.expected.json").read_bytes())
    expect("a new failing function", compare(BASELINE), 1, b"REGRESSION src/main.blood:48 sample.added none -> 12.00\nFAIL 1 regressions\n")
    expect("a hidden regression", compare("old.json", "--sort", "name", "--top", "1", "--format", "github", "--exclude-fn", "sample.added"), 1, b"")
    expect("an excluded regression", compare(BASELINE, "--exclude-fn", "sample.added"), 0, b"PASS 0 regressions\n")
    expect("a higher threshold", compare("old.json", "--threshold", "20.5", "--format", "github"), 0, b"")

    source.write_text(source.read_text(encoding="utf-8").replace(ADDED, "").replace("\n\n", "\n\n\n\n", 1), encoding="utf-8")
    lines = LCOV.read_text(encoding="utf-8").splitlines()
    moved = [f"DA:{int(l[3:].split(',')[0]) + 2},{l.split(',')[1]}" if l.startswith("DA:") else l for l in lines]
    (work / "moved.lcov").write_text("\n".join(moved) + "\n", encoding="utf-8")
    expect("lines inserted above the functions", run(binary, work, project, "--lcov", "moved.lcov", "--baseline", BASELINE), 0, b"PASS 0 regressions\n")


def error_cases(binary, work, project):
    text = BASELINE.read_text(encoding="utf-8")
    bad = {
        "malformed": (b"{", "invalid baseline"),
        "utf16": (text.encode("utf-16"), "cannot read"),
        "utf16-no-mark": (text.encode("utf-16-le"), "invalid baseline"),
        "summary": ((FIXTURES / "sample-summary.expected.json").read_bytes(), "functions"),
        "comparison": ((FIXTURES / "sample-regression.expected.json").read_bytes(), "--write-baseline FILE"),
        "twice": (json.dumps({**json.loads(text), "functions": json.loads(text)["functions"][:1] * 2}).encode(), "sample.untested in src/main.blood"),
    }
    for name, (content, message) in bad.items():
        (work / f"{name}.json").write_bytes(content)
        expect_error(f"baseline {name}", run(binary, work, project, "--lcov", LCOV, "--baseline", f"{name}.json"), message)
    expect_error("a missing baseline, before the coverage", run(binary, work, project, "--lcov", "none.lcov", "--baseline", "none.json"), "cannot read none.json")
    for option in ["--baseline", "--write-baseline"]:
        expect_error(f"{option} without a value", run(binary, work, project, option), f"{option} needs a file")
        expect_error(f"{option} with an empty value", run(binary, work, project, option, ""), f"{option} needs a file name")
    for other in [["--baseline", BASELINE], ["--json"], ["--format", "table"], ["--summary"], ["--failed"], ["--top", "1"], ["--sort", "crap"]]:
        expect_error(f"--write-baseline with {other[0]}", run(binary, work, project, "--write-baseline", "x.json", *other), "--write-baseline can be used only with")
    check("a conflict writes no file", not (work / "x.json").exists())


def run_cases(cases, binary):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        shutil.copytree(ROOT / "tests" / "sample", work / "sample")
        cases(binary, work, work / "sample")


def main(binary):
    binary = str(Path(binary).resolve())
    with ThreadPoolExecutor() as pool:
        for done in [pool.submit(run_cases, cases, binary) for cases in (write_cases, compare_cases, error_cases)]:
            done.result()
    print("e2e_baseline: all checks passed")


if __name__ == "__main__":
    main(sys.argv[1])
