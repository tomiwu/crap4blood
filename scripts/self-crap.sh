#!/usr/bin/env bash
# CRAP gate for this repository. Every function must have a CRAP score below 6.
# It builds crap4blood into a temporary directory and runs the binary on this repository.
# It needs blood, Clang and bloodwork on PATH (see scripts/install-bloodwork.sh).
set -euo pipefail
cd "$(dirname "$0")/.."

threshold=6
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

blood build crap4blood.main --release -o "$tmp/crap4blood"

# The exit code is 1 when a function has CRAP at or above the threshold, and 2 for a tool error.
status=0
"$tmp/crap4blood" . --threshold "$threshold" >"$tmp/report" || status=$?
cat "$tmp/report"
if [ "$status" -ne 0 ]; then
  echo "self-crap FAIL: crap4blood exit code $status" >&2
  exit "$status"
fi

# A report without functions is not a pass. The last line is "PASS N functions".
count="$(sed -n 's/^PASS \([0-9][0-9]*\) functions$/\1/p' "$tmp/report")"
if [ -z "$count" ] || [ "$count" -eq 0 ]; then
  echo "self-crap FAIL: the report has no functions" >&2
  exit 1
fi
echo "self-crap: $count functions below CRAP $threshold"
