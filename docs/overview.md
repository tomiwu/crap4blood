# Overview

```text
Blood project
   |-- blood map src --outline --json --> outline --> functions and cc --+
   |                                                                     |
   |-- bloodwork --lcov FILE  (or --lcov FILE from the user) --> lcov ---+--> ranges --> score --> report
   |
   +-- source files --------------------------------------------------> ranges
```

1. `src/main.blood` reads the arguments and runs the external commands.
2. `src/outline.blood` reads the functions and their complexity.
3. `src/lcov.blood` reads the coverage data.
4. `src/ranges.blood` finds the line range of each function and calculates its coverage.
5. `src/score.blood` calculates the CRAP score.
6. `src/report.blood` makes the table or the JSON report.
7. `src/main.blood` writes the report and returns the exit code.

Only `src/main.blood` does input and output. The other modules are pure.

The main package loads only `src/`. `tests/sample/` is a separate package. Run its checks from its own directory: `(cd tests/sample && blood test)`.

## Repository gate

`scripts/self-crap.sh` is the CRAP gate for this repository. At the start, it runs the temporary `scripts/bootstrap_crap.py`. After crap4blood is complete, the script runs the crap4blood binary on this repository.
