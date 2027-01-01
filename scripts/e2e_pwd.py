#!/usr/bin/env python3
"""End-to-end test: crap4blood must not depend on the PWD environment variable.
Usage: python3 -I scripts/e2e_pwd.py BINARY
It starts the binary directly, without a shell, on a copy of tests/sample with invented data only.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"


def start(binary, args, cwd, pwd):
    """Run the binary with a clean environment. `pwd` is None (absent), or the value of PWD."""
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin"}
    if pwd is not None:
        env["PWD"] = str(pwd)
    done = subprocess.run([binary, *map(str, args)], cwd=cwd, env=env, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout, done.stderr


def expect(name, result, expected):
    code, out, err = result
    if code != 1 or out != expected:
        print(f"e2e_pwd FAIL: {name}: exit code {code}, stdout equal: {out == expected}\n{err}", file=sys.stderr)
        sys.exit(1)
    print(f"e2e_pwd ok: {name}")


def prepare(work):
    """A copy of the sample, one relative and one absolute LCOV file."""
    sample = work / "sample"
    shutil.copytree(ROOT / "tests" / "sample", sample)
    text = (FIXTURES / "sample.lcov").read_text(encoding="utf-8")
    (sample / "relative.lcov").write_text(text, encoding="utf-8")
    absolute = text.replace("SF:src/main.blood", f"SF:{sample}/src/main.blood")
    (sample / "absolute.lcov").write_text(absolute, encoding="utf-8")
    return sample


def main(binary):
    expected = (FIXTURES / "sample.expected").read_text(encoding="utf-8")
    binary = str(Path(binary).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        sample = prepare(work)
        other = work / "other"
        other.mkdir()
        for label, pwd in [("absent", None), ("empty", ""), ("another directory", other), ("correct", sample)]:
            for lcov in ["relative.lcov", "absolute.lcov"]:
                arg = sample / lcov if lcov.startswith("abs") else lcov
                expect(f"PWD {label}, {lcov}", start(binary, ["--lcov", arg], sample, pwd), expected)
        # Without PWD: the default project, a relative project path and an absolute project path.
        expect("no PWD, relative project", start(binary, ["sample", "--lcov", "sample/relative.lcov"], work, None), expected)
        expect("no PWD, absolute project", start(binary, [sample, "--lcov", sample / "absolute.lcov"], work, None), expected)
        expect("no PWD, absolute project, relative LCOV", start(binary, [sample, "--lcov", "sample/relative.lcov"], work, None), expected)
    print("e2e_pwd: all checks passed")


if __name__ == "__main__":
    main(sys.argv[1])
