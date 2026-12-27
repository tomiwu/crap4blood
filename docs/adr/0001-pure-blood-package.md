# 0001: Use one pure-Blood package

Status: accepted, 2026-12-27

## Context

The tool analyzes Blood projects. The project must use the standard structure of Blood projects.

## Decision

Use one package with `package.blood`, sources in `src/` and no external package dependencies. Pin Blood 0.0.25.

## Consequences

Users build the tool with the standard `blood` commands. Blood is pre-alpha, so an upgrade can require changes.
