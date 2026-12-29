#!/usr/bin/env python3
"""Temporary CRAP gate until crap4blood can analyze itself.

It uses the same complexity data, coverage data, formula and threshold as crap4blood.
Delete this file when scripts/self-crap.sh changes to the crap4blood binary.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THRESHOLD = 6.0


class GateError(Exception):
    pass


def tokenize(src):
    """Return (text, line) tokens. Ignore comments and keep literals as single tokens."""
    tokens = []
    i = 0
    line = 1
    n = len(src)
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        if src.startswith("//", i):
            end = src.find("\n", i)
            i = n if end < 0 else end
            continue
        start = i
        raw = re.match(r'r(#*)"', src[i:]) if c == "r" else None
        if raw:
            close = '"' + raw.group(1)
            end = src.find(close, i + len(raw.group(0)))
            if end < 0:
                raise GateError(f"unterminated raw string at line {line}")
            i = end + len(close)
            text = "<literal>"
        elif c == '"' or (c == "b" and src.startswith('b"', i)):
            i += 1 if c == "b" else 0
            quote = '"""' if src.startswith('"""', i) else '"'
            i += len(quote)
            while i < n and not src.startswith(quote, i):
                i += 2 if src[i] == "\\" else 1
            if i >= n:
                raise GateError(f"unterminated string at line {line}")
            i += len(quote)
            text = "<literal>"
        elif c == "'":
            m = re.match(r"'(?:\\(?:u\{[0-9a-fA-F]+\}|x[0-9a-fA-F]{2}|.)|[^\\'\n])'", src[i:])
            if not m:
                raise GateError(f"unterminated character at line {line}")
            i += len(m.group(0))
            text = "<literal>"
        elif c == "r" and src.startswith("r#", i):
            m = re.match(r"r#\w+", src[i:])
            i += len(m.group(0)) if m else 1
            text = src[start:i]
        elif c.isalnum() or c == "_":
            i += 1
            while i < n and (src[i].isalnum() or src[i] == "_"):
                i += 1
            text = src[start:i]
        else:
            i += 1
            text = c
        tokens.append((text, line))
        line += src.count("\n", start, i)
    return tokens


SIGNATURE_CLAUSES = ("needs", "fails", "from")


def matching_brace(tokens, start):
    """Return the index of the brace that closes the brace at `start`."""
    depth = 0
    for k in range(start, len(tokens)):
        if tokens[k][0] == "{":
            depth += 1
        elif tokens[k][0] == "}":
            depth -= 1
            if depth == 0:
                return k
    raise GateError(f"unterminated brace at line {tokens[start][1]}")


def function_ranges(src):
    """Find each function body. Return a list of (declared name, start line, end line)."""
    tokens = tokenize(src)
    result = []
    for i, (text, line) in enumerate(tokens):
        if text != "fn" or i + 1 >= len(tokens):
            continue
        j = i + 1
        name = tokens[j][0]
        if not re.match(r"(r#)?\w+$", name):
            continue
        j += 1
        while j + 1 < len(tokens) and tokens[j][0] == ".":
            name += "." + tokens[j + 1][0]
            j += 2
        if j >= len(tokens) or tokens[j][0] not in ("(", "<"):
            continue
        depth = 0
        body = None
        while j < len(tokens):
            t = tokens[j][0]
            if t in ("(", "["):
                depth += 1
            elif t in (")", "]"):
                depth -= 1
            elif depth == 0 and t == "{" and tokens[j - 1][0] in SIGNATURE_CLAUSES:
                j = matching_brace(tokens, j)
            elif depth == 0 and t == "{":
                body = j
                break
            elif depth == 0 and t in (";", "}", "="):
                break
            j += 1
        if body is None:
            continue
        braces = 0
        for k in range(body, len(tokens)):
            if tokens[k][0] == "{":
                braces += 1
            elif tokens[k][0] == "}":
                braces -= 1
                if braces == 0:
                    result.append((name, line, tokens[k][1]))
                    break
        else:
            raise GateError(f"unterminated function {name} at line {line}")
    return result


def normalize(path, root):
    p = Path(path)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    return os.path.normpath(path).replace(os.sep, "/")


def parse_lcov(text, root):
    files = {}
    current = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("SF:"):
            current = normalize(line[3:], root)
            files.setdefault(current, {})
        elif line.startswith("DA:"):
            if current is None:
                raise GateError(f"LCOV line {number}: DA before SF")
            parts = line[3:].split(",")
            try:
                ln, hits = int(parts[0]), int(parts[1])
            except (ValueError, IndexError):
                raise GateError(f"LCOV line {number}: invalid DA record") from None
            if ln < 1 or hits < 0:
                raise GateError(f"LCOV line {number}: invalid DA record")
            files[current][ln] = files[current].get(ln, 0) + hits
        elif line == "end_of_record":
            current = None
    return files


def is_test(path):
    name = Path(path).name
    return name == "tests.blood" or name.endswith(("_test.blood", "_tests.blood", "_spec.blood"))


def match_range(name, ranges):
    candidates = [
        r for r in ranges
        if name == r[0] or name.endswith("." + r[0])
    ]
    if not candidates:
        raise GateError(f"cannot find the source range of {name}")
    best = max(len(r[0].split(".")) for r in candidates)
    candidates = [r for r in candidates if len(r[0].split(".")) == best]
    if len(candidates) > 1:
        raise GateError(f"ambiguous source range of {name}")
    return candidates[0]


def analyze(outline, lcov, root):
    root = Path(root)
    coverage = parse_lcov(lcov, root)
    cache = {}
    rows = []
    for d in outline:
        file = normalize(d["file"], root)
        if d["kind"] != "fn" or not file.startswith("src/") or is_test(file):
            continue
        if file not in cache:
            cache[file] = function_ranges((root / file).read_text(encoding="utf-8"))
        ranges = cache[file]
        _, start, end = match_range(d["name"], ranges)
        inner = [r for r in ranges if r[1] >= start and r[2] <= end and (r[1], r[2]) != (start, end)
                 and any(
                     o["kind"] == "fn" and normalize(o["file"], root) == file
                     and match_range(o["name"], ranges) == r
                     for o in outline
                 )]
        lines = {}
        for ln, hits in coverage.get(file, {}).items():
            if start <= ln <= end and not any(r[1] <= ln <= r[2] for r in inner):
                lines[ln] = hits
        cov = sum(1 for h in lines.values() if h > 0) / len(lines) if lines else 0.0
        cc = int(d["cc"])
        crap = cc * cc * (1.0 - cov) ** 3 + cc
        rows.append({"name": d["name"], "file": file, "start": start, "end": end,
                     "cc": cc, "coverage": cov, "crap": crap})
    if not rows:
        raise GateError("no functions analyzed")
    rows.sort(key=lambda r: (-r["crap"], r["file"], r["start"], r["name"]))
    return rows


def run(args, root):
    p = subprocess.run(args, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise GateError(f"command failed ({p.returncode}): {' '.join(args)}\n{p.stdout[-4000:]}\n{p.stderr[-4000:]}")
    return p.stdout


def main():
    try:
        with tempfile.TemporaryDirectory(prefix="crap4blood-") as tmp:
            lcov_path = Path(tmp) / "coverage.info"
            mapped = json.loads(run(["blood", "map", "src", "--outline", "--json"], ROOT))
            run(["bloodwork", "--root", str(ROOT), "--lcov", str(lcov_path), "src"], ROOT)
            if not lcov_path.is_file():
                raise GateError("bloodwork did not write an LCOV file")
            rows = analyze(mapped["outline"], lcov_path.read_text(encoding="utf-8"), ROOT)
        print(f"{'CRAP':>8}  {'CC':>3}  {'COV':>6}  FUNCTION")
        for r in rows:
            mark = "  FAIL" if r["crap"] >= THRESHOLD else ""
            print(f"{r['crap']:8.2f}  {r['cc']:3d}  {r['coverage'] * 100:5.1f}%  {r['file']}:{r['start']} {r['name']}{mark}")
        failed = [r for r in rows if r["crap"] >= THRESHOLD]
        if failed:
            print(f"FAIL {len(failed)}/{len(rows)} functions have CRAP >= {THRESHOLD:g}")
            return 1
        print(f"PASS {len(rows)} functions")
        return 0
    except (GateError, OSError, ValueError, KeyError) as e:
        print(f"crap gate error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
