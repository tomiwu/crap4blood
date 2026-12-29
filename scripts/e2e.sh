#!/usr/bin/env bash
# End-to-end test of the crap4blood binary on tests/sample with stored LCOV files.
# Usage: scripts/e2e.sh BINARY
set -euo pipefail
cd "$(dirname "$0")/.."
bin="$(cd "$(dirname "${1:?usage: scripts/e2e.sh BINARY}")" && pwd)/$(basename "$1")"
fixtures=tests/fixtures
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# expect_exit CODE NAME COMMAND...: run the command, compare the exit code.
expect_exit() {
  local want="$1" name="$2"
  shift 2
  local got=0
  "$@" >"$tmp/out" 2>"$tmp/err" || got=$?
  if [ "$got" -ne "$want" ]; then
    echo "e2e FAIL: $name: exit code $got, expected $want" >&2
    cat "$tmp/err" >&2
    exit 1
  fi
  echo "e2e ok: $name (exit $got)"
}

expect_exit 1 "failing function" "$bin" tests/sample --lcov "$fixtures/sample.lcov"
diff -u "$fixtures/sample.expected" "$tmp/out" || { echo "e2e FAIL: table differs" >&2; exit 1; }
[ ! -s "$tmp/err" ] || { echo "e2e FAIL: stderr is not empty" >&2; exit 1; }

expect_exit 0 "all functions pass" "$bin" tests/sample --lcov "$fixtures/sample-full.lcov"
grep -qx 'PASS 4 functions' "$tmp/out" || { echo "e2e FAIL: no PASS line" >&2; exit 1; }

(cd tests/sample && expect_exit 1 "default project, absolute LCOV path" "$bin" --lcov "$OLDPWD/$fixtures/sample.lcov")
expect_exit 2 "malformed LCOV" "$bin" tests/sample --lcov "$fixtures/sample-malformed.lcov"
expect_exit 2 "missing LCOV file" "$bin" tests/sample --lcov "$fixtures/none.lcov"
expect_exit 2 "missing --lcov" "$bin" tests/sample
expect_exit 2 "missing project" "$bin" tests/none --lcov "$fixtures/sample.lcov"
expect_exit 0 "--version" "$bin" --version
expect_exit 0 "--help" "$bin" --help
echo "e2e: all checks passed"
