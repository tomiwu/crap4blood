#!/usr/bin/env bash
# Source this file. Project-private Podman environment for crap4blood only.
_repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PODMAN_ROOT="${PODMAN_ROOT:-/workspace/crap4blood-podman}"
if [ "$PODMAN_ROOT" != "/workspace/crap4blood-podman" ]; then
  echo "PODMAN_ROOT must be /workspace/crap4blood-podman" >&2
  return 1 2>/dev/null || exit 1
fi
export XDG_RUNTIME_DIR="${PODMAN_ROOT}/xdg"
export CONTAINERS_STORAGE_CONF="$PODMAN_ROOT/storage.conf"
export CONTAINERS_CONF="$PODMAN_ROOT/containers.conf"
# Preflight: refuse a desktop-session path.
case "$XDG_RUNTIME_DIR:$CONTAINERS_STORAGE_CONF:$CONTAINERS_CONF" in
  /run/user/*|*:/run/user/*)
    echo "Podman paths point at a desktop session" >&2
    return 1 2>/dev/null || exit 1 ;;
esac
mkdir -p "$XDG_RUNTIME_DIR/libpod/tmp" && chmod 700 "$XDG_RUNTIME_DIR"
mkdir -p "$PODMAN_ROOT/containers/storage" "$PODMAN_ROOT/tmp" "$PODMAN_ROOT/worktrees" "$PODMAN_ROOT/bin"
install -D -m 644 "$_repo/.sandcastle/podman-storage.conf" "$CONTAINERS_STORAGE_CONF"
install -D -m 644 "$_repo/.sandcastle/containers.conf" "$CONTAINERS_CONF"
export TMPDIR="$PODMAN_ROOT/tmp"
if [ ! -e "$_repo/.sandcastle/worktrees" ] && [ ! -L "$_repo/.sandcastle/worktrees" ]; then
  ln -s "$PODMAN_ROOT/worktrees" "$_repo/.sandcastle/worktrees"
elif [ ! -L "$_repo/.sandcastle/worktrees" ]; then
  echo "$_repo/.sandcastle/worktrees exists and is not a symbolic link" >&2
  return 1 2>/dev/null || exit 1
fi
unset DBUS_SESSION_BUS_ADDRESS _repo
