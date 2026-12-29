# 0003: Use a temporary CRAP gate until the tool can check itself

Status: superseded by [0004](0004-crap4blood-checks-itself.md), 2026-12-29

## Context

The first CI change must include a `crap` job. No step can skip a check when a tool is missing. crap4s added its self-check only after its own analyzer existed, and its first workflow skipped checks. That method does not meet the current rules.

## Decision

The initial commit contains `scripts/bootstrap_crap.py`. It calculates the same score from the same data. `scripts/self-crap.sh` is the stable entry point. When crap4blood can analyze itself, change `scripts/self-crap.sh` to run crap4blood and delete the bootstrap files.

## Consequences

Every change has a real CRAP gate from the first CI run. The temporary gate is not part of the Blood package. There are two implementations for a short time.
