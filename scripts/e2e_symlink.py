#!/usr/bin/env python3
"""End-to-end test: crap4blood must match LCOV paths that use a symbolic link to the project.
Usage: python3 -I scripts/e2e_symlink.py BINARY
It creates links in a temporary directory and uses invented data only.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"


def start(binary, args, cwd):
    done = subprocess.run([binary, *map(str, args)], cwd=cwd, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout, done.stderr


def expect(name, result, expected):
    code, out, err = result
    if code != 1 or out != expected:
        print(f"e2e_symlink FAIL: {name}: exit code {code}, stdout equal: {out == expected}\n{err}", file=sys.stderr)
        sys.exit(1)
    print(f"e2e_symlink ok: {name}")


def expect_no_coverage(name, result):
    """Every function row has coverage 0.0%, so no record matched."""
    code, out, err = result
    rows = [line for line in out.splitlines() if " sample." in line]
    if code != 1 or not rows or any(" 0.0%" not in line for line in rows):
        print(f"e2e_symlink FAIL: {name}: exit code {code}\n{out}{err}", file=sys.stderr)
        sys.exit(1)
    print(f"e2e_symlink ok: {name} gives coverage 0")


def lcov_for(work, prefix):
    text = (FIXTURES / "sample.lcov").read_text(encoding="utf-8")
    path = work / f"{prefix.name}.lcov"
    path.write_text(text.replace("SF:src/main.blood", f"SF:{prefix}/src/main.blood"), encoding="utf-8")
    return path


def main(binary):
    expected = (FIXTURES / "sample.expected").read_text(encoding="utf-8")
    binary = str(Path(binary).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        physical = work / "physical"
        shutil.copytree(ROOT / "tests" / "sample", physical)
        link = work / "link"
        link.symlink_to(physical, target_is_directory=True)
        on_physical, on_link = lcov_for(work, physical), lcov_for(work, link)
        expect("control, physical project and LCOV", start(binary, [physical, "--lcov", on_physical], work), expected)
        expect("current directory is a link, physical LCOV", start(binary, ["--lcov", on_physical], link), expected)
        expect("project is a link, physical LCOV", start(binary, [link, "--lcov", on_physical], work), expected)
        expect("physical project, LCOV uses the link", start(binary, [physical, "--lcov", on_link], work), expected)
        expect("project and LCOV use the same link", start(binary, [link, "--lcov", on_link], work), expected)
        expect("current directory is a link, LCOV uses the link", start(binary, ["--lcov", on_link], link), expected)

        # Records for a missing file and for another project with the same file name must not stop the analysis or match.
        other = work / "other"
        (other / "src").mkdir(parents=True)
        shutil.copy(physical / "src" / "main.blood", other / "src" / "main.blood")
        base = (FIXTURES / "sample.lcov").read_text(encoding="utf-8")
        for name, path in [("missing file", work / "gone" / "src" / "main.blood"), ("same name elsewhere", other / "src" / "main.blood")]:
            text = base.replace("SF:src/main.blood", f"SF:{path}")
            (work / "bad.lcov").write_text(text, encoding="utf-8")
            expect_no_coverage(name, start(binary, [physical, "--lcov", work / "bad.lcov"], work))

        # A link inside the project to a directory outside must not make an unrelated file match. Blood refuses links in src.
        outside = work / "outside"
        outside.mkdir()
        shutil.copy(physical / "src" / "main.blood", outside / "main.blood")
        (physical / "out").symlink_to(outside, target_is_directory=True)
        for name, path in [("through the link", physical / "out" / "main.blood"), ("by the outside path", outside / "main.blood")]:
            (work / "outside.lcov").write_text(base.replace("SF:src/main.blood", f"SF:{path}"), encoding="utf-8")
            expect_no_coverage(f"link to an outside directory, LCOV {name}", start(binary, [physical, "--lcov", work / "outside.lcov"], work))
    print("e2e_symlink: all checks passed")


if __name__ == "__main__":
    main(sys.argv[1])
