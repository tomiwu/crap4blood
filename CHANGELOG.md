# Changelog

This file records all important changes to crap4blood.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Experimental support for native Windows x86-64 with `--lcov FILE`: CI tests it, and the release workflow tries to build a ZIP archive with a SHA-256 checksum.
- The GitHub Action runs on Windows x86-64 with an LCOV file.

## [0.1.0] - 2027-01-01

### Added

- CRAP score `cc² × (1 − cov)³ + cc` for each function of a Blood package. The complexity comes from `blood map`.
- Line coverage from bloodwork, or from an LCOV file with `--lcov FILE`.
- `--threshold N` (default 6) and exit codes for CI: 0 for pass, 1 for a function at or above the threshold, 2 for invalid input or a tool error.
- `--summary` for the totals, the average score and the worst function.
- Display options: `--failed`, `--top N` and `--sort KEY` with the keys `crap`, `file`, `coverage`, `cc` and `name`.
- Exclusions: `--exclude GLOB` for source files and `--exclude-fn PATTERN` for functions.
- Output formats: `--format` with `table`, `json`, `markdown`, `github` (annotations) and `sarif` (SARIF 2.1.0). `--json` is the same as `--format json`.
- Baseline: `--write-baseline FILE` saves the scores, and `--baseline FILE` fails only on a regression.
- Config file `crap4blood.json` with `--config FILE` and `--no-config`.
- Platforms: Linux x86-64, tested in CI. macOS arm64, tested by hand. Windows x86-64 through WSL2. Linux arm64 and native Windows are not tested.
- Release binaries for Linux x86-64 and, when the build succeeds, macOS arm64, with SHA-256 checksums.
- Reusable GitHub Action `tomiwu/crap4blood` that downloads a release, checks its checksum and runs the analysis.
