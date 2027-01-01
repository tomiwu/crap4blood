# Context

You work on `{{PROJECT}}`, issue #{{ISSUE}}, branch `{{BRANCH}}`. Do only this issue.

The host writes the full issue (body and comments) to `.sandcastle/context/issue.json` (git-ignored). If the text below is cut, read that file.

Read the issue first: `.sandcastle/context/issue.json` (the host wrote it; it holds the body and all comments). Comments can hold decisions that change the body. Follow the newest comment.
Do not create `.sandcastle/context`. Do not run `gh issue edit`, `gh issue close` or any label command (the host sets labels). If you need a note on the issue, use `gh issue comment`.

Recent commits: run `git log --oneline -10`.

# Task

1. Read the issue and its acceptance criteria. Read only the `docs/PRD.md` sections that the issue names. Read `CLAUDE.md`.
2. Read the source files and the tests that the change touches.
3. Use Red-Green-Refactor: a failing test first, then the code.
4. Run all commands in `.sandcastle/checks.json`. Fix all failures.
5. Make one commit. Start the message with `RALPH: #{{ISSUE}}`. Write the task, the key decisions and the files changed.
6. End the commit message with `## Verification`: the exact command, and a fenced block with the last lines of its real output (copy them, do not write them). For a performance issue add a before/after table with the measured numbers.

# Facts that the code does not show

- crap4blood: a command-line tool that calculates the CRAP score of functions in the Blood programming language. PUBLIC repo, MIT. Read `docs/PRD.md` and `GLOSSARY.md` for the terms.
- Code, comments, commits and docs: English (ASD-STE100).
- Exact tool versions are in `docs/PRD.md` and in the issue. Do not search the web. Do not upgrade versions that the issue does not name.
- Use Blood 0.0.30. Read `blood guide <topic>` for the language and the standard library.
- Every function must have CRAP below 6 (`scripts/self-crap.sh`). Keep logic in small pure modules. Keep side effects in `src/io.blood` and `src/main.blood`.
- Unit tests do not use the network. No secrets and no personal data anywhere.
- The host pushes and opens the PR. The host squash-merges when all required checks are green. Do not merge from the sandbox. Do not edit `docs/PRD.md` or `.sandcastle/`. Edit `.github/` only when the issue tells you to.
- If you find an agent error, fix it and shift left. Add a check at the earliest point that catches the same class of error. Show that the check fails without the fix.
- If you cannot continue, write the reason with `gh issue comment {{ISSUE}}`.

# Blood MCP server

The sandbox has the blood-so MCP server from https://blood.so/mcp/. It gives eight read-only tools over the Blood directory.
Before you write code, use `find_examples`, `search_blood` and `get_project` to find idiomatic functional Blood code and the APIs of the standard library and of packages.
Prefer pure functions, immutable data, expressions, and `map`, `filter`, `fold` and comprehensions where Blood has them.
In the commit message, add a section `## Blood MCP` that cites each example, project or API that you used, with its link. If the tools are not available, write that in the same section.
The host copies the commit message into the pull request body.

When you are done, output:

<promise>COMPLETE</promise>
