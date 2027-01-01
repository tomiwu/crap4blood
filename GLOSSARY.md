# Glossary

| Term | Meaning |
|---|---|
| Blood | The programming language at https://blood-lang.org. |
| CRAP | Change Risk Anti-Patterns. Score: `cc² × (1 − cov)³ + cc`. |
| Unit | One Blood function or method with a body. |
| Complexity (cc) | Cyclomatic complexity. Blood counts `if`, `match` arms minus one, loops, error-handling arms, `&&` and `||`. |
| Coverage (cov) | The number of covered lines divided by the number of measured lines of a unit. |
| Outline | The list of definitions that `blood map . --outline --json` returns. |
| LCOV | A text format for coverage. `SF:` names a source file. `DA:` gives a line number and its hit count. |
| bloodwork | An external MIT tool that measures line coverage of Blood tests. |
| Range | The first and last source line of a function, inclusive. Lines start at 1. |
| Threshold | The score at which a unit fails. Default: 6. |
| Baseline | A JSON file with the saved scores of all functions. `--write-baseline` writes it. |
| Regression | In baseline mode: a function at or above the threshold that is new or has a higher score than in the baseline. |
| Config file | A JSON file with values for the command-line options. Default: `PROJECT/crap4blood.json`. |
| Self-check | The CRAP gate of this repository. `scripts/self-crap.sh` builds crap4blood and runs it on this repository. |
| Sandcastle | The local loop that implements GitHub issues in containers. |
