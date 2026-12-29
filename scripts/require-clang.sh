#!/usr/bin/env bash
# Print the Clang version. Fail when Clang is older than the required major version.
set -euo pipefail
MIN_MAJOR="${1:-16}"
clang --version
major="$(clang -dumpversion | cut -d. -f1)"
if [ "$major" -lt "$MIN_MAJOR" ]; then
  echo "Clang $major is older than Clang $MIN_MAJOR." >&2
  exit 1
fi
