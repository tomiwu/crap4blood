#!/usr/bin/env bash
# End-to-end test of the crap4blood binary with the real bloodwork: crap4blood measures the coverage itself.
# Usage: scripts/e2e-bloodwork.sh BINARY
# It needs blood and bloodwork on PATH (see scripts/install-bloodwork.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
bin="$(cd "$(dirname "${1:?usage: scripts/e2e-bloodwork.sh BINARY}")" && pwd)/$(basename "$1")"
fixtures=tests/fixtures
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# crap4blood puts its private directory in TMPDIR. A private TMPDIR shows what it leaves behind.
export TMPDIR="$tmp/tmpdir"
mkdir "$TMPDIR"

fail() {
  echo "e2e-bloodwork FAIL: $1" >&2
  exit 1
}

# expect_exit CODE NAME COMMAND...: run the command, keep stdout in $tmp/out and stderr in $tmp/err.
expect_exit() {
  local want="$1" name="$2"
  shift 2
  local got=0
  "$@" >"$tmp/out" 2>"$tmp/err" || got=$?
  if [ "$got" -ne "$want" ]; then
    echo "e2e-bloodwork FAIL: $name: exit code $got, expected $want" >&2
    cat "$tmp/err" >&2
    exit 1
  fi
  echo "e2e-bloodwork ok: $name (exit $got)"
}

# snapshot DIRECTORY: every path and every file checksum. sha256sum is a GNU command, so Python computes the checksums.
checksum="$tmp/checksum.py"
cat >"$checksum" <<'PY'
import hashlib, sys
for p in sys.argv[1:]:
    print(hashlib.sha256(open(p, "rb").read()).hexdigest(), p)
PY
snapshot() {
  (cd "$1" && find . | LC_ALL=C sort && find . -type f -exec python3 -I "$checksum" {} + | LC_ALL=C sort)
}

# no_leftovers: crap4blood must remove its temporary directory. Blood can keep its own files in TMPDIR.
no_leftovers() {
  local left
  left="$(find "$TMPDIR" -mindepth 1 -maxdepth 1 -name 'crap4blood-*')"
  [ -z "$left" ] || fail "$1: temporary files are left in TMPDIR: $left"
}

# The scores come from real bloodwork. They are the same as the scores of the stored LCOV file.
snapshot tests/sample >"$tmp/before"
expect_exit 1 "sample project, no --lcov" "$bin" tests/sample
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "the table differs"
grep -q 'bloodwork: 4 tests passed' "$tmp/err" || fail "the bloodwork output is not on stderr"
if grep -q bloodwork "$tmp/out"; then fail "the bloodwork output is on stdout"; fi
snapshot tests/sample >"$tmp/after"
diff -u "$tmp/before" "$tmp/after" || fail "the analyzed project changed"
no_leftovers "sample project"

expect_exit 1 "sample project, --json, no --lcov" "$bin" tests/sample --json
diff -u "$fixtures/sample.expected.json" "$tmp/out" || fail "the JSON differs"
no_leftovers "--json"

# The default project is the current directory.
(cd tests/sample && expect_exit 1 "default project, no --lcov" "$bin")
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "the table of the default project differs"
snapshot tests/sample >"$tmp/after"
diff -u "$tmp/before" "$tmp/after" || fail "the default project changed"
no_leftovers "default project"

# No PWD variable: a program that starts the binary directly does not need to set it.
(cd tests/sample && expect_exit 1 "default project, no PWD, no --lcov" env -u PWD "$bin")
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "the table without PWD differs"
grep -q 'bloodwork: 4 tests passed' "$tmp/err" || fail "no PWD: the bloodwork output is not on stderr"
snapshot tests/sample >"$tmp/after"
diff -u "$tmp/before" "$tmp/after" || fail "the project changed without PWD"
no_leftovers "no PWD"

# A symbolic link to the project, as the project argument and as the current directory, gives the same table.
linked="$tmp/linked"
ln -s "$(pwd)/tests/sample" "$linked"
expect_exit 1 "project is a symbolic link, no --lcov" "$bin" "$linked"
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "the table of the linked project differs"
(cd "$linked" && expect_exit 1 "current directory is a symbolic link, no --lcov" "$bin")
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "the table of the linked directory differs"
no_leftovers "symbolic link"

# A failing test in the analyzed project gives exit code 2 and no report.
copy="$tmp/failing"
cp -r tests/sample "$copy"
printf '\ntest "fails" {\n    assert identity(1) == 2\n}\n' >>"$copy/src/main_tests.blood"
snapshot "$copy" >"$tmp/before-failing"
expect_exit 2 "failing test" "$bin" "$copy"
[ ! -s "$tmp/out" ] || fail "a failing test: stdout is not empty"
grep -q '^crap4blood: bloodwork failed with exit code 2$' "$tmp/err" || fail "a failing test: no error message"
snapshot "$copy" >"$tmp/after-failing"
diff -u "$tmp/before-failing" "$tmp/after-failing" || fail "the failing project changed"
no_leftovers "failing test"

# Fake bloodwork programs. `blood` must stay on PATH.
stub="$tmp/stub"
mkdir "$stub"
printf '#!/bin/sh\nexec "%s" "$@"\n' "$(command -v blood)" >"$stub/blood"
chmod +x "$stub/blood"

# Without bloodwork on PATH, the command prints a clear error.
if PATH="$stub:/usr/bin:/bin" command -v bloodwork >/dev/null; then fail "bloodwork is in /usr/bin or /bin"; fi
expect_exit 2 "bloodwork is missing" env PATH="$stub:/usr/bin:/bin" "$bin" tests/sample
grep -q 'bloodwork is not installed' "$tmp/err" || fail "bloodwork is missing: no error message"
[ ! -s "$tmp/out" ] || fail "bloodwork is missing: stdout is not empty"
no_leftovers "missing bloodwork"

# bloodwork ends with exit code 0 but writes no LCOV file.
printf '#!/bin/sh\necho started >"%s/started"\nexit 0\n' "$tmp" >"$stub/bloodwork"
chmod +x "$stub/bloodwork"
expect_exit 2 "bloodwork writes no LCOV file" env PATH="$stub:$PATH" "$bin" tests/sample
grep -q 'bloodwork wrote no LCOV file' "$tmp/err" || fail "no LCOV file: no error message"
[ -e "$tmp/started" ] || fail "the fake bloodwork did not run"
no_leftovers "no LCOV file"

# With --lcov, bloodwork does not run.
rm "$tmp/started"
expect_exit 1 "--lcov, bloodwork does not run" env PATH="$stub:$PATH" "$bin" tests/sample --lcov "$fixtures/sample.lcov"
[ ! -e "$tmp/started" ] || fail "--lcov: bloodwork ran"
diff -u "$fixtures/sample.expected" "$tmp/out" || fail "--lcov: the table differs"
echo "e2e-bloodwork: all checks passed"
