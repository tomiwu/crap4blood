#!/usr/bin/env python3
"""End-to-end smoke test for native Windows. It also runs on the other platforms.
Usage: python -I scripts/e2e_windows.py BINARY
It starts the binary directly, without a shell, on copies of tests/sample with invented data only.
"""
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2e_pwd
from e2e_pwd import FIXTURES, ROOT, start

BOM = b"\xef\xbb\xbf"


def native_crlf(data, sample):
    return data.replace(b"SF:src/main.blood", f"SF:{sample / 'src' / 'main.blood'}".encode()).replace(b"\n", b"\r\n")


def with_bom(data, sample):
    """Add a byte order mark to the LCOV data, the manifest and the source files."""
    for file in [sample / "package.blood", *sample.glob("src/*.blood")]:
        file.write_bytes(BOM + file.read_bytes())
    return BOM + data


def run_case(binary, work, case):
    """Run the binary on its own copy of the sample, so that the cases can run at the same time."""
    name, fixture, change, code, end = case
    home = work / name
    sample, lcov = home / "my sample", home / "my coverage.info"
    shutil.copytree(ROOT / "tests/sample", sample)
    lcov.write_bytes(change((FIXTURES / fixture).read_bytes(), sample))
    found, out, err = start(binary, [sample, "--lcov", lcov], home, None)
    if found != code or not out.endswith(end):
        sys.exit(f"e2e_windows FAIL: {name}: exit code {found}, expected {code}\n{out}{err}")
    return f"e2e_windows ok: {name}"


def main(binary):
    binary = str(Path(binary).resolve())
    expected = (FIXTURES / "sample.expected").read_text(encoding="utf-8")
    cases = [
        ("a breach", "sample.lcov", lambda data, _: data, 1, expected),
        ("full coverage", "sample-full.lcov", lambda data, _: data, 0, "PASS 6 functions\n"),
        ("an absolute native path with CRLF", "sample.lcov", native_crlf, 1, expected),
        ("a byte order mark in all files", "sample.lcov", with_bom, 1, expected),
    ]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(len(cases) + 1) as pool:
        pwd = pool.submit(e2e_pwd.main, binary)
        print("\n".join(pool.map(partial(run_case, binary, Path(tmp).resolve()), cases)))
        pwd.result()
    print("e2e_windows: all checks passed")


if __name__ == "__main__":
    main(sys.argv[1])
