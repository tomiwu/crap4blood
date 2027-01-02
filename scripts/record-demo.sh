#!/usr/bin/env bash
# Record docs/demo/demo.gif again from docs/demo/demo.tape on a copy of tests/sample.
# Needs blood, Clang, bloodwork, curl and ffmpeg. Uses vhs on PATH only when it is the pinned version.
# VHS also needs an installed monospace font.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$(pwd)"

VHS_VERSION=2.0.1
VHS_SHA256_LINUX_X86_64=3924d3e9fc9ae84704171475c4bc3d139a22b292025ed9d1c26dca1bd73ae9f2
VHS_SHA256_DARWIN_ARM64=fd6ebdca9c4d824926c6eaf1d52c3ab164d47b122bcd155dbcb5bb8d0c5d0438
MAX_BYTES=1000000

fail() {
  echo "record-demo FAIL: $1" >&2
  exit 1
}

for tool in blood bloodwork ffmpeg; do
  command -v "$tool" >/dev/null || fail "$tool is not on PATH"
done

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin" "$tmp/vhs"
export PATH="$tmp/bin:$PATH"

if [[ "$(vhs --version 2>/dev/null)" != *" v$VHS_VERSION "* ]]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) target=Linux_x86_64 sum="$VHS_SHA256_LINUX_X86_64" ;;
    Darwin-arm64) target=Darwin_arm64 sum="$VHS_SHA256_DARWIN_ARM64" ;;
    *) fail "install VHS $VHS_VERSION on PATH, the script has no download for this platform" ;;
  esac
  command -v curl >/dev/null || fail "curl is not on PATH"
  curl -fsSL -o "$tmp/vhs.tar.gz" \
    "https://github.com/charmbracelet/vhs/releases/download/v$VHS_VERSION/vhs_${VHS_VERSION}_$target.tar.gz"
  if command -v sha256sum >/dev/null; then
    checksum=(sha256sum -c -)
  elif command -v shasum >/dev/null; then
    checksum=(shasum -a 256 -c -)
  else
    fail "sha256sum or shasum is not on PATH"
  fi
  echo "$sum  $tmp/vhs.tar.gz" | "${checksum[@]}" >/dev/null || fail "the checksum of VHS is wrong"
  tar -xzf "$tmp/vhs.tar.gz" -C "$tmp/vhs" --strip-components 1
  mv "$tmp/vhs/vhs" "$tmp/bin/vhs"
fi

blood build crap4blood.main --release -o "$tmp/bin/crap4blood"
cp -r tests/sample "$tmp/sample"
(cd "$tmp/sample" && vhs "$root/docs/demo/demo.tape" --output "$tmp/demo.gif")

bytes="$(wc -c <"$tmp/demo.gif" | tr -d ' ')"
[ "$bytes" -lt "$MAX_BYTES" ] || fail "the GIF has $bytes bytes, the maximum is $((MAX_BYTES - 1))"
mv "$tmp/demo.gif" docs/demo/demo.gif
echo "record-demo: docs/demo/demo.gif has $bytes bytes"
