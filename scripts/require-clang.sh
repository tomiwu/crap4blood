#!/usr/bin/env bash
# Print the Clang version. Fail when Clang is older than 16 or the version is not a number.
set -euo pipefail
clang --version
version="$(clang -dumpversion)"
if ! [[ "$version" =~ ^([0-9]+) ]] || [ "${BASH_REMATCH[1]}" -lt 16 ]; then
  echo "Clang 16 or later is necessary. Found: '$version'." >&2
  exit 1
fi
