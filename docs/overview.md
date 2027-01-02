# Overview

```text
Blood project
   |-- blood map src --outline --json --> outline --> exclude --> functions and cc --+
   |                                                                                 |
   |-- bloodwork --lcov FILE  (or --lcov FILE from the user) --> lcov ---------------+--> ranges --> score --> report (markdown, github, sarif)
   |
   +-- source files --------------------------------------------------------------> ranges
```

1. `src/cli.blood` parses the arguments.
2. `src/config.blood` reads the JSON of `PROJECT/crap4blood.json` or of `--config FILE`. It makes a relative path relative to the directory of this file.
3. `src/settings.blood` has the rules for the values of the options and of the config keys. It combines the command line, the config and the defaults into one plan, and it finds conflicts. This occurs before the coverage is measured.
4. `src/io.blood` reads the files and runs the external commands.
5. `src/outline.blood` reads the functions and their complexity.
6. `src/exclude.blood` checks the path globs of `--exclude`. It removes the functions that match these globs or the patterns of `--exclude-fn`.
7. `src/lcov.blood` reads the coverage data.
8. `src/ranges.blood` finds the line range of each function and calculates its coverage.
9. `src/score.blood` calculates the CRAP score.
10. `src/report.blood` selects and sorts the displayed functions. It makes the table, the JSON report and the summary, and it selects the module for the other formats.
11. `src/markdown.blood` makes the Markdown table and the Markdown summary. `src/github.blood` makes the GitHub annotations. `src/sarif.blood` makes the SARIF report.
12. `src/baseline.blood` reads and checks the file of `--baseline`. This occurs before the coverage is measured.
13. `src/comparison.blood` compares the scores with the baseline, finds the regressions and makes the comparison reports. `--write-baseline` writes the JSON report of `src/report.blood` to a file through `src/io.blood`.
14. `src/main.blood` composes these steps, writes the report through `src/io.blood` and returns the exit code.

Only `src/io.blood` and `src/main.blood` have side effects. The other modules are pure.

The main package loads only `src/`. `tests/sample/` is a separate package. Run its checks from its own directory: `(cd tests/sample && blood test)`.

## Release

`.github/workflows/release.yml` starts on a tag `vX.Y.Z`. `scripts/release.py` has the logic: it checks the tag, makes the archives and the checksums, publishes the release and moves the tag `v0`.

```text
validate --+--> build-linux --> release (publish, move v0) --+--> publish-macos
           |                                                 +--> publish-windows
           |
           +--> build-macos (can fail) ----> publish-macos
           +--> build-windows (can fail) --> publish-windows
```

`scripts/check_repo.py` permits macOS only in the job `build-macos` of this workflow, and `continue-on-error` only in the jobs `build-macos` and `build-windows`. It also checks that only `publish-macos` waits for `build-macos`, and only `publish-windows` waits for `build-windows`.

## GitHub Action

`action.yml` is a composite Action for other repositories. `scripts/action.py` has the logic.

```text
prepare (inputs, version, download, checksum) --> setup-blood --> bloodwork (only without LCOV, not on Windows) --> analyze (report, failures, SARIF)
```

`analyze` runs the command two or three times: for the report, for the number of failures and for SARIF. `scripts/action-bin/bloodwork` keeps the LCOV file of the first run, so that the tests of the project run only once. `.github/workflows/action-test.yml` tests the Action of the current commit with a local release server, on Linux and on Windows.

## Windows

`.github/actions/setup-blood/action.yml` installs Blood on all platforms. CI, the releases and the Action use it. On Windows, it has its own version pin and runs the PowerShell installer of Blood. `scripts/e2e_windows.py` is the smoke test for a Windows binary. `scripts/e2e.sh` also runs it on Linux. The jobs on Windows are not required checks.

## Repository gate

`scripts/self-crap.sh` is the CRAP gate for this repository. It builds crap4blood into a temporary directory and runs the binary on this repository with threshold 6. The script fails when the binary fails or when the report has no functions. It needs `blood`, Clang and `bloodwork` on `PATH`. The CI job `crap` runs the script. See [ADR 0004](adr/0004-crap4blood-checks-itself.md).

The CI workflow calls `tomiwu/actions/.github/workflows/blood-ci.yml@v1` for check, lint, test and build. The jobs `test-loop`, `crap`, `windows` and `action-test` stay in this repository. The job `gate` needs all of them. The only required check is `gate`.
