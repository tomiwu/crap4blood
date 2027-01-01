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
2. `src/io.blood` reads the files and runs the external commands.
3. `src/outline.blood` reads the functions and their complexity.
4. `src/exclude.blood` checks the path globs of `--exclude`. It removes the functions that match these globs or the patterns of `--exclude-fn`.
5. `src/lcov.blood` reads the coverage data.
6. `src/ranges.blood` finds the line range of each function and calculates its coverage.
7. `src/score.blood` calculates the CRAP score.
8. `src/report.blood` selects and sorts the displayed functions. It makes the table, the JSON report and the summary, and it selects the module for the other formats.
9. `src/markdown.blood` makes the Markdown table and the Markdown summary. `src/github.blood` makes the GitHub annotations. `src/sarif.blood` makes the SARIF report.
10. `src/baseline.blood` reads and checks the file of `--baseline`. This occurs before the coverage is measured.
11. `src/comparison.blood` compares the scores with the baseline, finds the regressions and makes the comparison reports. `--write-baseline` writes the JSON report of `src/report.blood` to a file through `src/io.blood`.
12. `src/main.blood` composes these steps, writes the report through `src/io.blood` and returns the exit code.

Only `src/io.blood` and `src/main.blood` have side effects. The other modules are pure.

The main package loads only `src/`. `tests/sample/` is a separate package. Run its checks from its own directory: `(cd tests/sample && blood test)`.

## Repository gate

`scripts/self-crap.sh` is the CRAP gate for this repository. It builds crap4blood into a temporary directory and runs the binary on this repository with threshold 6. The script fails when the binary fails or when the report has no functions. It needs `blood`, Clang and `bloodwork` on `PATH`. The CI job `crap` runs the script. See [ADR 0004](adr/0004-crap4blood-checks-itself.md).
