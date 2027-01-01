#!/usr/bin/env bash
# Enable branch protection on main after the CI workflow is on main.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=tomiwu/crap4blood
workflow=$(gh api "repos/$REPO/contents/.github/workflows/ci.yml?ref=main" -H 'Accept: application/vnd.github.raw') || {
  echo "The CI workflow is not on main. Branch protection is not enabled." >&2
  exit 1
}
for job in check lint test build crap platforms; do
  grep -qE "^  $job:[[:space:]]*$" <<<"$workflow" || { echo "CI job $job is missing on main." >&2; exit 1; }
done
gh api --method PUT "repos/$REPO/branches/main/protection" --input - >/dev/null << 'JSON'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["check", "lint", "test", "build", "crap", "platforms (macos-15)"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 0
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
echo "Branch protection is enabled on main."
