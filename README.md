# crap4blood

crap4blood calculates the CRAP score of each function in a [Blood](https://blood-lang.org) project.

```text
CRAP = cc² × (1 − cov)³ + cc
```

Status: in development. The command measures coverage with bloodwork, or reads an LCOV file. crap4blood checks its own code in CI. See [docs/PRD.md](docs/PRD.md).

## Requirements

- Blood 0.0.30
- Clang 16 or later on x86-64. Clang 18 or later on Linux arm64. Apple Clang 17 or later on macOS arm64.
- [bloodwork](https://github.com/gothammm/bloodwork) 0.2.1 (MIT), unless you give an LCOV file

## Platforms

- Linux x86-64: supported and tested in CI.
- macOS arm64 (macOS 15 or later on Apple Silicon): supported but not tested in CI; it is tested by hand.
- Linux arm64: Blood publishes a toolchain, and `install.sh` installs it. CI does not test this platform because `setup-blood` does not support it.
- Windows x86-64 with WSL2: use the Linux build of Blood and bloodwork inside WSL2.
- Native Windows 10/11 x86-64: Blood is experimental. CI does not test it because `setup-blood` does not support it. bloodwork does not run on native Windows, so use `--lcov FILE` with a UTF-8 LCOV file. Build with `blood build crap4blood.main --release -o crap4blood.exe`.
- macOS on Intel (x86-64): Blood does not publish a toolchain for this host.

## Build

```sh
blood build crap4blood.main --release -o crap4blood
bash scripts/install-bloodwork.sh "$HOME/.local/bin"
```

## Usage

```sh
crap4blood [PROJECT] [--lcov FILE] [--threshold N] [--json]
crap4blood --help
crap4blood --version
```

- `PROJECT` is the directory that contains `package.blood`. Default: `.`.
- Without `--lcov FILE`, the command runs `bloodwork --root PROJECT --lcov TEMP/coverage.info SRC` in a private temporary directory. This runs the tests of `PROJECT`. `SRC` is the source directory of the project. The command removes the temporary directory at the end. The output of bloodwork goes to stderr. If bloodwork is missing, fails or writes no LCOV file, the exit code is 2.
- `--lcov FILE` names an LCOV file, for example from `bloodwork --lcov FILE`. A relative `FILE` is relative to the current directory. The file must be UTF-8. A leading UTF-8 byte order mark is accepted. A UTF-16 file is an error with exit code 2. An absolute path in the file can use a symbolic link to the project, or the project can be a symbolic link. A recorded file that cannot be resolved keeps its own path and has no coverage. With this option, the command does not run bloodwork and does not run tests.
- `--threshold N` sets the threshold. `N` is a positive finite number, for example `4` or `7.5`. Default: 6. A function fails when its exact score is greater than or equal to `N`. The command does not round the score before it compares. Other values, for example `0`, `-1`, `nan` and `inf`, give exit code 2.
- `--json` writes one JSON object instead of the table. See below.
- Unknown options and extra arguments give exit code 2.
- The command runs `blood map SRC --outline --json` in `PROJECT`. `SRC` is the `src` field of `package.blood`. Without this field, `SRC` is the package root. Test files, the standard library and nested packages are not analyzed.

Example:

```sh
crap4blood .
```

```text
FILE            LINE  FUNCTION         CC     COV   CRAP
src/main.blood    15  sample.untested   4    0.0%  20.00  FAIL
src/main.blood     7  sample.classify   2  100.0%   2.00
FAIL 1/2 functions have CRAP >= 6.00
```

The table goes to stdout. It lists the highest CRAP score first. Error messages go to stderr.

### JSON output

`--json` writes one JSON object and a final newline to stdout. The functions have the same order as in the table. The numbers are exact: `coverage` is a fraction from 0 to 1, and `crap` is not rounded.

```sh
crap4blood . --lcov coverage.info --threshold 4 --json
```

```json
{"threshold":4.0,"passed":false,"functions":[{"name":"sample.untested","file":"src/main.blood","start":15,"end":23,"cc":4,"coverage":0.0,"crap":20.0}]}
```

| Field | Meaning |
|---|---|
| `threshold` | The threshold that the command used. |
| `passed` | `true` when every function has a score below the threshold. |
| `functions` | One object for each function. |
| `name`, `file` | The function name from `blood map`, and its file relative to `PROJECT`. |
| `start`, `end` | The first and last line of the function. |
| `cc`, `coverage`, `crap` | Cyclomatic complexity, line coverage and CRAP score. |

The table and the JSON output give the same exit code for the same input.

| Exit code | Meaning |
|---|---|
| 0 | Every function has a score below the threshold (default 6). |
| 1 | One or more functions have a score at or above the threshold. |
| 2 | Invalid input or a tool error, for example malformed LCOV or JSON, or no function found. |

A function without coverage data has coverage 0. If the source range of a function cannot be found, the command stops with exit code 2.

## Development

```sh
bash scripts/precommit.sh
```

`scripts/self-crap.sh` builds crap4blood and runs it on this repository. Every function must have a CRAP score below 6.

See [docs/overview.md](docs/overview.md) and [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md).

## License

This repository is public because crap4blood is a generic tool. It is available under the [MIT license](LICENSE).
