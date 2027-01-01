#!/usr/bin/env bash
# Enable branch protection on main after the CI workflow is on main.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=tomiwu/crap4blood
workflow=$(gh api "repos/$REPO/contents/.github/workflows/ci.yml?ref=main" -H 'Accept: application/vnd.github.raw') || {
  echo "The CI workflow is not on main. Branch protection is not enabled." >&2
  exit 1
}
for job in check lint test build crap; do
  grep -qE "^  $job:[[:space:]]*$" <<<"$workflow" || { echo "CI job $job is missing on main." >&2; exit 1; }
done
gh api --method PUT "repos/$REPO/branches/main/protection" --input - >/dev/null << 'JSON'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["check", "lint", "test", "build", "crap"]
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
# Allow auto-merge. The merge still waits for the required checks. Allow GITHUB_TOKEN to open pull requests.
gh api --method PATCH "repos/$REPO" -F allow_auto_merge=true >/dev/null
gh api --method PUT "repos/$REPO/actions/permissions/workflow" -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true >/dev/null
echo "Branch protection and auto-merge are enabled on main."
