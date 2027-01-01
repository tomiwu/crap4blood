#!/usr/bin/env bash
# Build and install the pinned bloodwork coverage tool.
# The v0.2.1 tag was tested on Blood 0.0.19. This later commit of version 0.2.1
# is tested on Blood 0.0.28.
set -euo pipefail
DEST="${1:?usage: install-bloodwork.sh DESTINATION_DIRECTORY}"
COMMIT=64d0f8ae65b8fe1141298f7d316a8340973706ba
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git init -q "$work/bloodwork"
git -C "$work/bloodwork" fetch -q --depth 1 https://github.com/gothammm/bloodwork "$COMMIT"
git -C "$work/bloodwork" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/bloodwork" rev-parse HEAD)" = "$COMMIT"
cd "$work/bloodwork"
blood build bloodwork.main --release -o "$work/bloodwork-bin"
mkdir -p "$DEST"
install -m 755 "$work/bloodwork-bin" "$DEST/bloodwork"
