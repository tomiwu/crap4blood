#!/usr/bin/env bash
# Print the Clang version. Fail when Clang is too old for the host or the version is not a number.
# Blood 0.0.30 needs Clang 16 on x86-64, Clang 18 on Linux arm64 and Apple Clang 17 on macOS arm64.
set -euo pipefail
info="$(clang --version)"
echo "$info"
version="$(clang -dumpversion)"
minimum=16
case "$(uname -m)" in
  aarch64|arm64) if [[ "$info" == *"Apple clang"* ]]; then minimum=17; else minimum=18; fi ;;
esac
if ! [[ "$version" =~ ^([0-9]+) ]] || [ "${BASH_REMATCH[1]}" -lt "$minimum" ]; then
  echo "Clang $minimum or later is necessary on this host. Found: '$version'." >&2
  exit 1
fi
