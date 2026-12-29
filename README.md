# crap4blood

crap4blood calculates the CRAP score of each function in a [Blood](https://blood-lang.org) project.

```text
CRAP = cc² × (1 − cov)³ + cc
```

Status: in development. The command reads coverage from an LCOV file. Running bloodwork by default, `--threshold` and `--json` are not available yet. See [docs/PRD.md](docs/PRD.md).

## Requirements

- Blood 0.0.25
- Clang 16 or later
- [bloodwork](https://github.com/gothammm/bloodwork) 0.2.1 (MIT), unless you give an LCOV file

## Build

```sh
blood build crap4blood.main --release -o crap4blood
bash scripts/install-bloodwork.sh "$HOME/.local/bin"
```

## Usage

```sh
crap4blood [PROJECT] --lcov FILE
crap4blood --help
crap4blood --version
```

- `PROJECT` is the directory that contains `package.blood`. Default: `.`.
- `--lcov FILE` is required. It names an LCOV file, for example from `bloodwork --lcov FILE`. A relative `FILE` is relative to the current directory. The command does not run tests.
- The command runs `blood map SRC --outline --json` in `PROJECT`. `SRC` is the `src` field of `package.blood`. Without this field, `SRC` is the package root. Test files, the standard library and nested packages are not analyzed.

Example:

```sh
bloodwork --lcov coverage.info src
crap4blood . --lcov coverage.info
```

```text
FILE            LINE  FUNCTION         CC     COV   CRAP
src/main.blood    15  sample.untested   4    0.0%  20.00  FAIL
src/main.blood     7  sample.classify   2  100.0%   2.00
FAIL 1/2 functions have CRAP >= 6.00
```

The table goes to stdout. It lists the highest CRAP score first. Error messages go to stderr.

| Exit code | Meaning |
|---|---|
| 0 | Every function has a score below the threshold (6). |
| 1 | One or more functions have a score at or above the threshold. |
| 2 | Invalid input or a tool error, for example malformed LCOV or JSON, or no function found. |

A function without coverage data has coverage 0. If the source range of a function cannot be found, the command stops with exit code 2.

## Development

```sh
bash scripts/precommit.sh
```

See [docs/overview.md](docs/overview.md) and [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md).

## License

This repository is public because crap4blood is a generic tool. It is available under the [MIT license](LICENSE).
