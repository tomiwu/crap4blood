# 0002: Get complexity from blood map and coverage from LCOV

Status: accepted, 2026-12-27

## Context

Blood has no macros and no built-in line coverage. `blood map` gives complexity without line numbers.

## Decision

Read `cc` from `blood map`. Run bloodwork 0.2.1 by default, or read an LCOV file from the user. Find function ranges with a small scanner in the tool.

## Consequences

The tool does not change the analyzed project. The scanner must handle Blood comments and literals. The default mode depends on an external coverage tool.
