# Comparison with Rust CRAP tools

This document compares crap4blood with the CRAP tools for Rust and with crap4s, the Scala reference. The data comes from the README and reference documents of each project, read on 2027-01-01.

Tools:

- [cargo-crap](https://github.com/minikin/cargo-crap) (crates.io `cargo-crap` 0.13.0)
- [crap4rs](https://github.com/breezy-bays-labs/crap-rs) (crates.io `crap4rs` 0.6.2)
- [crap4rust](https://github.com/umbgtt10/crap4rust) (crates.io `cargo-crap4rust`)
- [cargo-crappy](https://crates.io/crates/cargo-crappy) 0.1.2 (the source repository is not public)
- [crap4s](https://github.com/tomiwu/crap4s), the Scala reference

## Feature table

| Feature | crap4blood | cargo-crap | crap4rs | crap4rust | cargo-crappy | crap4s |
|---|---|---|---|---|---|---|
| Formula | cc² × (1 − cov)³ + cc, cyclomatic | Same formula, cyclomatic | Same formula, cognitive by default, cyclomatic optional | Same formula, cognitive; `?` is not counted | CRAP × idiom penalty, cyclomatic | Same formula, cyclomatic |
| Default threshold | 6, fails when score ≥ threshold | 30 | 15 (strict 8, lenient 25) | 30, plus a project threshold on the percentage of failing functions | 30 | 6 |
| Output formats | Table, JSON | human, json, github, markdown, pr-comment, sarif, shields | table, json, markdown, csv, sarif, html, advice, scorecard-row, github-annotations | human, json | Clippy-style diagnostics | agent (one line per unit), human |
| Sorting and filtering | Sorted by score, then file, line and name; no filters | `--sort crap\|file`, `--top`, `--min`, `--allow`, `--summary` | `--sort-by`, `--top`, `--only-failing`, coverage bounds, `--group-by file`, `--diff` | Sorted by score | `--top` | `--all` lists every unit |
| Exit codes | 0 pass, 1 fail, 2 error | 0, 1 (a gate failed), 2 error | 0, 1, 2; `--no-fail` | Fails on the threshold; `--warn-only` | 1 when a function exceeds `--threshold` | 0, 1, 2 |
| Coverage input | bloodwork by default, or any LCOV file | LCOV | LCOV | Runs cargo-llvm-cov, or a coverage JSON file | Instrumented tests | Scala `-coverage-out` data |
| Missing coverage | Coverage 0 | pessimistic (0), optimistic (100) or skip | Same three policies | Not documented | Not documented | Not documented |
| File and function selection | One package; excludes tests, `std/` and nested packages | `--path`, `--exclude`, `--include-tests`, workspaces, `-p` | `--src` (repeatable), `--exclude`, `.gitignore` | `--package`, `--exclude-path`, `--include-test-targets` | `--exclude-path`, `--exclude-fn`, `#[allow(crappy)]` | `--tasty` and `--coverage` (repeatable) |
| Config file | No | `.cargo-crap.toml` | `crap.toml`, with presets, per-path thresholds and saved views | No | No | No |
| Baseline or diff mode | No | `--baseline`, `--fail-regression`, `--base`, `--fail-changed` | `--baseline`, `--delta-gate` | No | No | No |
| CI integration | Required `crap` job in GitHub Actions; exit code gate | GitHub Action, PR comment bot, badge, SARIF | Composite scorecard action, SARIF upload | CI on three operating systems | Exit code gate | GitHub Actions example, self-check |

## Missing features

Each item below is a candidate for later work. None is implemented by this comparison.

| Candidate | In these tools |
|---|---|
| More output formats: Markdown, GitHub annotations, SARIF | cargo-crap, crap4rs |
| Display filters: `--top N`, show only failing functions, other sort keys | cargo-crap, crap4rs, cargo-crappy |
| Exclude paths or functions | cargo-crap, crap4rs, crap4rust, cargo-crappy |
| Config file for the threshold and other options | cargo-crap, crap4rs |
| Baseline mode that fails on a regression | cargo-crap, crap4rs |
| Summary output with totals and the worst function | cargo-crap, crap4rs |
