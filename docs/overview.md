# Overview

```text
Blood project
   |-- blood map src --outline --json --> outline --> exclude --> functions and cc --+
   |                                                                                 |
   |-- bloodwork --lcov FILE  (or --lcov FILE from the user) --> lcov ---------------+--> ranges --> score --> report (markdown, github, sarif)
   |
   +-- source files --------------------------------------------------------------> ranges
```

1. `src/main.blood` reads the arguments and runs the external commands.
2. `src/outline.blood` reads the functions and their complexity.
3. `src/exclude.blood` checks the path globs of `--exclude`. It removes the functions that match these globs or the patterns of `--exclude-fn`.
4. `src/lcov.blood` reads the coverage data.
5. `src/ranges.blood` finds the line range of each function and calculates its coverage.
6. `src/score.blood` calculates the CRAP score.
7. `src/report.blood` selects and sorts the displayed functions. It makes the table, the JSON report and the summary, and it selects the module for the other formats.
8. `src/markdown.blood` makes the Markdown table and the Markdown summary. `src/github.blood` makes the GitHub annotations. `src/sarif.blood` makes the SARIF report.
9. `src/main.blood` writes the report and returns the exit code.

Only `src/main.blood` does input and output. The other modules are pure.

The main package loads only `src/`. `tests/sample/` is a separate package. Run its checks from its own directory: `(cd tests/sample && blood test)`.

## Repository gate

`scripts/self-crap.sh` is the CRAP gate for this repository. It builds crap4blood into a temporary directory and runs the binary on this repository with threshold 6. The script fails when the binary fails or when the report has no functions. It needs `blood`, Clang and `bloodwork` on `PATH`. The CI job `crap` runs the script. See [ADR 0004](adr/0004-crap4blood-checks-itself.md).
