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
| Bootstrap gate | The temporary Python CRAP gate that checks this repository until crap4blood can check itself. |
| Sandcastle | The local loop that implements GitHub issues in containers. |
