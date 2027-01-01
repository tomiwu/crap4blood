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
# With pipefail, the script stops with the exit code of crap4blood: 1 for a failed function, 2 for a tool error.
"$tmp/crap4blood" . --no-config --threshold "$threshold" | tee "$tmp/report"

# A report without functions is not a pass. The last line is "PASS N functions".
count="$(sed -n 's/^PASS \([0-9][0-9]*\) functions$/\1/p' "$tmp/report")"
if [ "${count:-0}" -eq 0 ]; then
  echo "self-crap FAIL: the report has no functions" >&2
  exit 1
fi
echo "self-crap: $count functions below CRAP $threshold"
