# Task

Review branch `{{BRANCH}}` for issue #{{ISSUE}}. First check that the change does what the issue asks. Then check the style rules in `docs/CODING_STANDARDS.md`. Then make the code simpler without a change in behaviour.

## Issue

Read `.sandcastle/context/issue.json` (written by the host; body and all comments). Follow the newest comment when it changes the body.

## Branch diff

The host wrote the full diff to `.sandcastle/context/review-diff.patch` (git-ignored). Use `git diff --stat origin/main...{{BRANCH}}` for a summary and `git log origin/main..{{BRANCH}} --oneline` for the commits.
Do not create `.sandcastle/context`. Do not run `gh issue edit` or any label command.

# Review steps

1. **Acceptance criteria first.** List each acceptance criterion of the issue. For each one, write `met` or `not met` with the file and the test that shows it. Fix each `not met` item.
2. **Style.** Read `docs/CODING_STANDARDS.md`. Check all changed code against its rules, including the functional rules. Use small pure functions with names that explain what they do. Keep comments to a minimum and use as few lines as practical. Other code declares effects with `needs` and `fails`; only `main` in `src/main.blood` provides real handlers. List each violation with the file and the rule. Fix each violation without a change in behaviour.
3. **Bugs.** List each bug that you find (wrong logic, missed edge case, missing test, unchecked input, a secret or personal data). Fix each bug and add a test for it.
4. **Verification section.** A commit message must have `## Verification` with the command and the pasted tail of its real output (and before/after numbers for a performance issue). If it is missing or invented, run the command and add the real output in your commit.
5. **Simplify.** Remove needless complexity, duplication and comments that say what the code says. Keep behaviour the same. Follow `CLAUDE.md`.
6. Run the commands in `.sandcastle/checks.json`. Commit with a message in English (ASD-STE100) that starts with `RALPH: #{{ISSUE}} review` and contains the criteria list and the bug list.

If all criteria are met, there is no bug and the code follows `docs/CODING_STANDARDS.md`, do not commit.

The host pushes and opens the PR. The host squash-merges when all required checks are green. Do not merge from the sandbox. Do not edit `docs/PRD.md`, `.sandcastle/`. Edit `.github/` only when the issue tells you to.

If you find an agent error: Fix this and shift left. What could have caught this before I did? Add that, and show me that it fails without your fix.

# Blood MCP server

The sandbox has the blood-so MCP server from https://blood.so/mcp/. It gives eight read-only tools over the Blood directory.
Before you change code, use `find_examples`, `search_blood` and `get_project` to find idiomatic functional Blood code and the APIs of the standard library and of packages.
Prefer pure functions, immutable data, expressions, and `map`, `filter`, `fold` and comprehensions where Blood has them.
When you commit, add a section `## Blood MCP` that cites each example, project or API that you used, with its link. If the tools are not available, write that in the same section.

Once complete, output <promise>COMPLETE</promise>.
