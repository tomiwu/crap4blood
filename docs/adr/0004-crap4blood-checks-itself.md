# 0004: Check this repository with the crap4blood binary

Status: accepted, 2026-12-29. Supersedes [0003](0003-bootstrap-crap-gate.md).

## Context

ADR 0003 used a temporary Python gate because crap4blood could not analyze itself. crap4blood now reads complexity with `blood map`, measures coverage with bloodwork and reports the score. The Python gate is a second implementation of the same score.

## Decision

`scripts/self-crap.sh` builds crap4blood into a temporary directory and runs that binary on this repository with threshold 6. The script fails when the binary fails. It also fails when the report contains zero functions. The files `scripts/bootstrap_crap.py` and `scripts/bootstrap_crap_test.py` are deleted. `scripts/check_repo.py` fails when the script does not run the crap4blood binary, when it runs Python, or when a bootstrap file comes back. The CI job name `crap` does not change.

## Consequences

There is one implementation of the score. A change to crap4blood is checked by the new binary, so a defect in the tool can fail the gate of its own repository. The gate needs `blood`, Clang and bloodwork, and it runs the tests of this repository.
