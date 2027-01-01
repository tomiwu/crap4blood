#!/usr/bin/env bash
# Open one pull request when Blood or bloodwork has a newer version than the pin.
# .github/workflows/update-blood.yml runs this script. It needs GH_TOKEN and the GitHub Actions variables.
set -euo pipefail
cd "$(dirname "$0")/.."
base="${GITHUB_REF_NAME:?}"
run_url="${GITHUB_SERVER_URL:?}/${GITHUB_REPOSITORY:?}/actions/runs/${GITHUB_RUN_ID:?}"

latest_blood="$(gh release view --repo anomalyco/blood --json tagName --jq .tagName)"
latest_bloodwork="$(git ls-remote https://github.com/gothammm/bloodwork HEAD | cut -f1)"
plan="$(python3 scripts/update_pins.py plan "${latest_blood#v}" "$latest_bloodwork")"
get() { sed -n "s/^$1=//p" <<<"$plan"; }
flag() { if [ -n "$1" ]; then echo true; else echo false; fi; }

if [ "$(get changed)" = false ]; then
  echo "The pins are up to date."
  exit 0
fi
branch="$(get branch)"
open_pr="$(gh pr list --head "$branch" --state open --json number --jq '.[].number')"
remote_branch="$(git ls-remote --heads origin "$branch")"
action="$(python3 scripts/update_pins.py next true "$(flag "$open_pr")" "$(flag "$remote_branch")")"
if [ "$action" = exists ]; then
  echo "An open pull request for $branch exists. Nothing to do."
  exit 0
fi

if [ "$action" = create ]; then
  args=()
  if [ "$(get blood_changed)" = true ]; then
    version="$(get blood)"
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT
    sums=()
    for arch in x86_64 arm64; do
      curl -fsSL -o "$work/$arch.tar.gz" "https://github.com/anomalyco/blood/releases/download/v$version/blood-$version-linux-$arch.tar.gz"
      sums+=("$(sha256sum "$work/$arch.tar.gz" | cut -d' ' -f1)")
    done
    args+=(--blood "$version" --x86-sha "${sums[0]}" --arm-sha "${sums[1]}")
  fi
  if [ "$(get bloodwork_changed)" = true ]; then
    args+=(--bloodwork "$(get bloodwork)")
  fi

  git switch -c "$branch"
  python3 scripts/update_pins.py apply "${args[@]}"
  git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -q -a -m "Update pins: Blood $(get blood), bloodwork $(get bloodwork)"
  git push origin "$branch"
fi

body="This pull request moves the pins to Blood $(get blood) and to bloodwork commit $(get bloodwork).
It is made by the workflow run $run_url.
The workflow starts CI on the branch. The pull request merges when the checks check, lint, test, build and crap pass."
url="$(gh pr create --base "$base" --head "$branch" --title "Update pins: Blood $(get blood), bloodwork $(get bloodwork)" --body "$body")"
gh workflow run ci.yml --ref "$branch"
gh workflow run auto-merge-deps.yml --ref "$base" -f pull_request="$url"
echo "$url"
