#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$DIR/scripts/podman-env.sh"
IMAGE="${SANDCASTLE_IMAGE:-localhost/sandcastle:crap4blood}"
BASE=docker.io/library/node:22-trixie-slim
mkdir -p /workspace/crap4blood-state
exec 8>/workspace/crap4blood-state/image-build.lock
flock -n 8 || { echo "another image build is in progress" >&2; exit 1; }
free=$(df -BG --output=avail /workspace | tail -1 | tr -dc '0-9')
[ "${free:-0}" -ge 8 ] || { echo "need >=8 GB on /workspace for the image; free=${free}G" >&2; exit 1; }
PM=(podman --cgroup-manager=cgroupfs --events-backend=file)
if ! "${PM[@]}" image exists "$BASE"; then
  echo "pulling $BASE into project store"
  "${PM[@]}" pull "$BASE"
fi
echo "building $IMAGE"
"${PM[@]}" build -t "$IMAGE" -f "$DIR/.sandcastle/Containerfile" "$DIR" \
  2>&1 | tee -a /workspace/crap4blood-state/image-build.log
"${PM[@]}" image exists "$IMAGE"
echo "built $IMAGE"
