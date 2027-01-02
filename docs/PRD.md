# crap4blood product requirements

## Purpose

crap4blood calculates the CRAP (Change Risk Anti-Patterns) score of each function in a [Blood](https://blood-lang.org) project. It combines cyclomatic complexity with test coverage. It works as a gate in continuous integration.

The formula is the same as in [crap4s](https://github.com/tomiwu/crap4s):

```text
CRAP = cc² × (1 − cov)³ + cc
```

- `cc` is the cyclomatic complexity.
- `cov` is the line coverage, from 0 to 1.

The default threshold is 6. A function fails when its score is 6 or more.

## Decisions (veto allowed)

| ID | Decision |
|---|---|
| PS1 | Repository: `tomiwu/crap4blood`. |
| PS2 | Public repository with the MIT license. The project is a generic tool and has no personal data. `GATE=github`. |
| PS3 | A fine-grained GitHub token for this repository only: `GH_PAT_CRAP4BLOOD`. Permissions: Contents, Issues, Pull requests, Workflows, Administration and Actions, all read and write. |
| PS4 | Other secrets: `CLAUDE_CODE_OAUTH_TOKEN`, optional `CURSOR_API_KEY`, and the host-only `LOOP_WEBHOOK_URL` and `LOOP_WEBHOOK_KEY`. |
| PS5 | One pure-Blood package. No external package dependencies. Blood 0.0.30. Clang 16 or later on x86-64. Clang 18 or later on Linux arm64. Apple Clang 17 or later on macOS arm64. |
| PS6 | Required CI checks: `check`, `lint`, `test`, `build`, `crap` (all on `ubuntu-24.04`). macOS arm64 is supported but not tested in CI; it is tested by hand. Every function must have CRAP below 6. No step skips a check when a file or tool is missing. Blood has no formatter, so there is no format job. |
| D1 | Scope of v1: CRAP score only. Other analyses are later work. |
| D2 | Complexity comes from the `cc` field of `blood map . --outline --json`. Separate counting of `?` and `??` is later work. |
| D3 | By default, run bloodwork to get coverage. The `--lcov FILE` option reads an existing LCOV file and does not run tests. |
| D4 | Blood version: 0.0.30 is the newest release on 2027-01-01. Pin this version. See [ADR 0005](adr/0005-blood-0-0-30.md). |
| D5 | bloodwork: use version 0.2.1 at commit `64d0f8ae65b8fe1141298f7d316a8340973706ba`. The tag `v0.2.1` documents tests on Blood 0.0.19. This later commit has the same version number and documents tests on Blood 0.0.28. It built and measured the sample project with Blood 0.0.28 and Blood 0.0.30 on Linux. |
| D6 | Manifest: use one field per line without commas, as `blood new` does. The compiler also accepts the comma-separated form. |
| D7 | A unit is a function or a method with a body. Closures are part of the enclosing function. Exclude test files, the standard library and dependencies. |
| D8 | A function without coverage data has coverage 0. A function whose source range cannot be found is an error. Do not silently omit a function. |
| D9 | Exit codes: 0 when all functions pass, 1 when one or more functions fail the threshold, 2 for invalid input or a tool error. Zero analyzed functions is an error. |
| D10 | Analyze one package in v1. The default project is the current directory. Workspaces are later work. |
| D11 | Bootstrap: the initial commit contains a temporary Python gate, `scripts/bootstrap_crap.py`. Issue #1 adds all CI jobs with this gate. A later issue changes the gate to crap4blood and deletes the Python gate. |
| D12 | Branch protection: enable it after issue #1 merges. The loop runs `scripts/protect-main.sh` before it starts the next issue. |
| D13 | Development: GitHub issues and the Sandcastle loop on the local box. One worker. No cloud agents. All text is English (ASD-STE100). |
| D14 | Owner rule (2027-01-01): Claude Code writes the code. The local Cursor CLI with a Grok model checks the style rules in `docs/CODING_STANDARDS.md` and reviews the code. `REVIEW_AGENT=cursor` uses the first available model from `grok-5-high`, `grok-4.7-high`, `gpt-6-luna-medium`. The loop skips models that `agent --list-models` does not list. A failure or stall changes to the next model. This is an exception to the Grok restriction only for the Cursor reviewer in this project. Composer 2.5, fast models and Cursor cloud agents remain prohibited. |
| D15 | Owner request (2027-01-01 17:06): Claude Code with `claude-opus-5-6` (Claude Opus 5.6) writes the code for the simplification pass. The Cursor CLI reviewer from D14 does not change. |
| D16 | Owner request (2027-01-01 18:43): the loop agents use the blood-so MCP server (https://blood.so/mcp/) to find idiomatic functional Blood code. The image downloads `blood-so.mjs` from the pinned URL and checks its SHA-256, because the file has no license of its own. The image writes the MCP config for Claude Code (`~/.claude.json`) and for the Cursor CLI (`~/.cursor/mcp.json`). Owner rule (2027-01-01): the implementer is Claude Code with `claude-opus-5-6`. On a Claude usage limit, the Cursor CLI uses `claude-opus-5-6-high`, then `gpt-6.3-astra-high`. The loop returns to Claude Code after the reset. The reviewer stays the Cursor CLI with `grok-5-high` when listed, else `grok-4.7-high`. Never Composer, and no `-fast` model. |
| D17 | CI uses tomiwu/actions blood-ci.yml@v1; the only required check is gate. |

### Fallback model order

1. Primary agent: Claude Code with `claude-opus-5-6` (see D15). Default reviewer: the local Cursor CLI as in D14. With `REVIEW_AGENT=claude`, the reviewer is Claude Code with `claude-opus-5-5`.
2. When Claude reaches a usage limit, use the local Cursor CLI in this order (D16):
   1. `claude-opus-5-6-high`
   2. `gpt-6.3-astra-high`
3. With `REVIEW_AGENT=claude`, the fallback reviewer is `gpt-6-luna-medium`. When the author is Luna, the reviewer is `gemini-4-hydrogen-medium`.
4. When the Claude limit resets, the loop returns to Claude Code.
5. If no fallback model can run, the loop waits for the Claude reset.
6. Do not use Composer 2.5, Grok 4.7, fast models or Cursor cloud agents. D14 permits Grok models only for the Cursor reviewer.

## Command-line interface

```text
crap4blood [PROJECT] [--lcov FILE] [--threshold N] [--json]
crap4blood --help
crap4blood --version
```

- `PROJECT` is the directory that contains `package.blood`. Default: `.`.
- `--lcov FILE` reads coverage from `FILE`. A relative `FILE` is relative to the current directory.
- `--threshold N` sets a positive finite threshold. Default: 6.
- `--json` writes JSON. The default output is a table.
- Reports go to stdout. Diagnostics go to stderr.
- Sort rows by CRAP score, highest first. Use the file, the start line and the name to break ties.

## Requirements

1. Run external commands with argument lists, without a shell.
2. Do not change the analyzed project.
3. Find the line range of each function in its source, because `blood map` does not give line numbers and bloodwork LCOV has only file and line records.
4. Ignore braces in comments, strings, raw strings and character literals.
5. Normalize absolute and relative LCOV paths.
6. Merge duplicate LCOV records for the same file and line.
7. Ignore other valid LCOV record types. Reject malformed `SF` and `DA` records.
8. If bloodwork fails, for example because a test fails, exit with 2.
9. Remove temporary files after success and after failure.

## Layout

- `package.blood`: the package manifest.
- `src/main.blood`: compose the pipeline and return the exit code.
- `src/cli.blood`: parse the command line.
- `src/io.blood`: files, processes and output.
- `src/outline.blood`: read the JSON of `blood map`.
- `src/lcov.blood`: read LCOV.
- `src/ranges.blood`: find function ranges and calculate coverage.
- `src/score.blood`: calculate the CRAP score.
- `src/report.blood`: write the table and JSON reports.
- `src/markdown.blood`: write the Markdown report.
- `src/github.blood`: write the GitHub annotations.
- `src/sarif.blood`: write the SARIF report.
- `src/*_tests.blood`: tests beside the modules.
- `tests/sample/`: a separate Blood package for end-to-end tests. The main package does not compile it.

## Test decisions

- Write unit tests in Blood for each pure module. Give the parsers strings. Do not use the file system in these tests.
- Use invented test data only.
- Test the formula with full coverage, no coverage and partial coverage.
- Test the threshold boundary: a score equal to the threshold fails.
- Test malformed input and missing coverage.
- Test ranges with methods, generic functions, nested functions, comments and literals.
- Run end-to-end tests on `tests/sample/` with a stored LCOV file and with real bloodwork.
- CI does not use paid services.
- The `crap` job fails if it analyzes zero functions.
- Each issue adds or changes tests for the behavior that it changes.

## Limits

- Blood is pre-alpha. A new Blood version can change the language or the `blood map` output.
- Blood has no built-in line coverage (anomalyco/blood#4158).
- bloodwork measures line coverage only. Tests with busy loops can take minutes. Functions that a `const` calls are not measured.
- `blood map . --outline --json` also returns the standard library. In a small test, the output was about 4.8 MB. Filter the definitions to the source directory of the project.
- `blood map src --outline --kind fn --json` returns a different JSON format without `cc`. Do not add `--kind`.
- Platforms: Linux x86-64 with AVX2 is supported and tested in CI (`ubuntu-24.04`). `setup-blood` supports only Linux x86-64 and macOS arm64.
- macOS arm64 (macOS 15 or later on Apple Silicon): supported but not tested in CI; it is tested by hand.
- Linux arm64: Blood publishes a toolchain and `install.sh` installs it. CI does not test it.
- Windows x86-64: use WSL2 with the Linux build. Native Windows 10/11 is experimental in Blood and is not tested in CI. bloodwork does not run on native Windows (gothammm/bloodwork#1), so use `--lcov FILE`.
- macOS on Intel (x86-64): Blood does not publish a toolchain for this host.
- GitHub REST API: 5000 requests per hour for an authenticated user. Search API: 30 requests per minute.
- The development box had 39 GB of free disk space at setup. The image build needs at least 8 GB.
- This project has no target device.

## Access

- The repository clone for the loop is `/workspace/crap4blood` on the development box.
- The loop uses the Podman store `/workspace/crap4blood-podman` and the state directory `/workspace/crap4blood-state`.

## Licenses

- Blood: MIT.
- bloodwork: MIT. It is an external command. This repository does not include its code.
- The project does not collect or store personal data.

## Later work

- Count `?`, `??` and `let else` in complexity.
- Support Blood workspaces.
- Use built-in Blood coverage if it becomes available.
