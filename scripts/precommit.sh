#!/usr/bin/env bash
# Run every local check in the same order as CI. Stop at the first failure.
# Blood has no formatter.
set -euo pipefail
cd "$(dirname "$0")/.."

step() {
  printf '\n==> %s\n' "$1"
}

step "check"
bash scripts/require-clang.sh >/dev/null
blood check
(cd tests/sample && blood check)

step "lint"
blood lint
python3 scripts/check_repo.py

step "test"
blood test
(cd tests/sample && blood test)
python3 scripts/check_repo_test.py
python3 scripts/update_pins_test.py
python3 scripts/require_clang_test.py
python3 scripts/release_test.py
python3 scripts/action_test.py

step "build"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
blood build crap4blood.main --release -o "$out/crap4blood"
"$out/crap4blood" --version >/dev/null
bash scripts/e2e.sh "$out/crap4blood"
bash scripts/e2e-bloodwork.sh "$out/crap4blood"

step "crap"
scripts/self-crap.sh

printf '\nprecommit: all checks passed\n'
