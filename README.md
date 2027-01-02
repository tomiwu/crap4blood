# crap4blood

crap4blood calculates the CRAP score of each function in a [Blood](https://blood-lang.org) project.

![crap4blood demo in a terminal](docs/demo/demo.gif)

```text
CRAP = cc² × (1 − cov)³ + cc
```

Status: in development. The command measures coverage with bloodwork, or reads an LCOV file. crap4blood checks its own code in CI. See [docs/PRD.md](docs/PRD.md).

## Requirements

- Blood 0.0.30
- Clang 16 or later on x86-64. Clang 18 or later on Linux arm64. Apple Clang 17 or later on macOS arm64.
- [bloodwork](https://github.com/gothammm/bloodwork) 0.2.1 (MIT), unless you give an LCOV file

## Platforms

| Platform | Support |
|---|---|
| Linux x86-64 | Supported and tested in CI. |
| macOS arm64 (macOS 15 or later on Apple Silicon) | Supported but not tested in CI; it is tested by hand. The release workflow tries to build a binary for it. |
| Linux arm64 | Blood publishes a toolchain, and `install.sh` installs it. CI does not test this platform because `setup-blood` does not support it. |
| Windows x86-64 with WSL2 | Use the Linux build of Blood and bloodwork inside WSL2. |
| native Windows 10/11 x86-64 | Support is experimental, as in Blood. CI tests it on `windows-latest` with `--lcov FILE`. The release workflow tries to build `crap4blood-vX.Y.Z-windows-x86_64.zip`. bloodwork [does not run on native Windows](https://github.com/gothammm/bloodwork/issues/1), so use `--lcov FILE` with a UTF-8 LCOV file. Build with `blood build crap4blood.main --release -o crap4blood.exe`. |
| macOS on Intel (x86-64) | Blood does not publish a toolchain for this host. |

## Build

```sh
blood build crap4blood.main --release -o crap4blood
bash scripts/install-bloodwork.sh "$HOME/.local/bin"
```

On native Windows, install Blood with its [PowerShell installer](https://github.com/anomalyco/blood/blob/v0.0.30/tools/install/install.ps1). The build needs Clang, `lld-link`, MSVC and the Windows SDK:

```powershell
& .\install.ps1 -Version 0.0.30
blood build crap4blood.main --release -o crap4blood.exe
```

## Usage

```sh
crap4blood [PROJECT] [--lcov FILE] [--threshold N] [--format FORMAT] [--json] [--summary] [--top N] [--failed] [--sort KEY] [--exclude GLOB] [--exclude-fn PATTERN] [--baseline FILE] [--config FILE | --no-config]
crap4blood [PROJECT] --write-baseline FILE [--lcov FILE] [--threshold N] [--exclude GLOB] [--exclude-fn PATTERN] [--config FILE | --no-config]
crap4blood --help
crap4blood --version
```

- `PROJECT` is the directory that contains `package.blood`. Default: `.`.
- Without `--lcov FILE`, the command runs `bloodwork --root PROJECT --lcov TEMP/coverage.info SRC` in a private temporary directory. This runs the tests of `PROJECT`. `SRC` is the source directory of the project. The command removes the temporary directory at the end. The output of bloodwork goes to stderr. If bloodwork is missing, fails or writes no LCOV file, the exit code is 2.
- `--lcov FILE` names an LCOV file, for example from `bloodwork --lcov FILE`. A relative `FILE` is relative to the current directory. The file must be UTF-8. A leading UTF-8 byte order mark is accepted. A UTF-16 file is an error with exit code 2. An absolute path in the file can use a symbolic link to the project, or the project can be a symbolic link. A recorded file that cannot be resolved keeps its own path and has no coverage. With this option, the command does not run bloodwork and does not run tests.
- `--threshold N` sets the threshold. `N` is a positive finite number, for example `4` or `7.5`. Default: 6. A function fails when its exact score is greater than or equal to `N`. The command does not round the score before it compares. Other values, for example `0`, `-1`, `nan` and `inf`, give exit code 2.
- `--format FORMAT` selects the output: `table` (default), `json`, `markdown`, `github` or `sarif`. See [Output formats](#output-formats).
- `--json` is the same as `--format json`. `--json` with a different `--format` gives exit code 2.
- `--summary` writes totals and the worst function instead of the list of functions. It works with the formats `table`, `json` and `markdown`. See [Summary output](#summary-output).
- `--failed` shows only the functions with a score at or above the threshold.
- `--sort KEY` selects the order of the functions. Default: `crap`. See [Display options](#display-options).
- `--top N` shows at most the first `N` functions. `N` is an integer from 1 to 18446744073709551615, with decimal digits only.
- `--exclude GLOB` removes each source file whose path matches `GLOB`. You can repeat this option. See [Exclusions](#exclusions).
- `--exclude-fn PATTERN` removes each function whose full name matches `PATTERN`. You can repeat this option.
- `--write-baseline FILE` saves the scores of all analyzed functions in `FILE`. See [Baseline](#baseline).
- `--baseline FILE` compares the scores with `FILE` and fails only on a regression.
- `--config FILE` reads the options from `FILE` instead of `PROJECT/crap4blood.json`. See [Config file](#config-file).
- `--no-config` reads no config file. `--no-config` with `--config` gives exit code 2.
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

The table goes to stdout. By default, it lists the highest CRAP score first. Error messages go to stderr.

### Output formats

| `FORMAT` | Output |
|---|---|
| `table` | The table above. |
| `json` | One JSON object with exact numbers. See [JSON output](#json-output). |
| `markdown` | A GitHub Flavored Markdown table. See [Markdown output](#markdown-output). |
| `github` | One GitHub Actions annotation for each failing function. See [GitHub annotations](#github-annotations). |
| `sarif` | One SARIF 2.1.0 object for code scanning. See [SARIF output](#sarif-output). |

The values are case-sensitive. If you repeat `--format`, the last value wins. All formats use the exclusions and the display options. The config key `format` has the same values.

Paths in all formats are relative to `PROJECT` and use `/`. GitHub needs paths relative to the repository root. In CI, run the command in the repository root and give the repository root as `PROJECT`. If the package is in a subdirectory, GitHub cannot connect an annotation or a SARIF result to its file. The [GitHub Action](#github-action) corrects these paths.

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
| `passed` | `true` when every analyzed function has a score below the threshold. |
| `functions` | One object for each function, or for each function that the display options select. |
| `name`, `file` | The function name from `blood map`, and its file relative to `PROJECT`. |
| `start`, `end` | The first and last line of the function. |
| `cc`, `coverage`, `crap` | Cyclomatic complexity, line coverage and CRAP score. |

### Markdown output

`--format markdown` writes a table, a blank line and the last line of the default table. Add it to the job summary in GitHub Actions:

```sh
crap4blood . --lcov coverage.info --format markdown >>"$GITHUB_STEP_SUMMARY"
```

```markdown
| FILE | LINE | FUNCTION | CC | COV | CRAP | STATUS |
|---|---:|---|---:|---:|---:|---|
| src/main.blood | 15 | sample.untested | 4 | 0.0% | 20.00 | FAIL |
| src/main.blood | 7 | sample.classify | 2 | 100.0% | 2.00 | PASS |

FAIL 1/2 functions have CRAP >= 6.00
```

File names and function names are escaped, so that Markdown and HTML characters show as text.

### GitHub annotations

`--format github` writes one line for each displayed function with a score at or above the threshold. It writes nothing else. If no displayed function fails, stdout is empty.

```text
::error file=src/main.blood,line=15,endLine=23,title=CRAP::sample.untested has CRAP 20.00, threshold 6.00
```

### SARIF output

`--format sarif` writes one compact JSON object and a final newline. It has one result with the rule `CRAP` and the level `error` for each displayed function with a score at or above the threshold. The message is the same as in the GitHub annotation. If no displayed function fails, `results` is `[]`.

```sh
crap4blood . --lcov coverage.info --format sarif >crap.sarif
```

### Display options

`--failed`, `--sort KEY` and `--top N` change only the functions that a report shows. The command analyzes all functions, applies `--failed`, sorts, and then applies `--top`.

| `KEY` | Order |
|---|---|
| `crap` | CRAP score, highest first, then file, start line and name. |
| `file` | File, then start line and name. |
| `coverage` | Coverage, lowest first, then the order of `crap`. |
| `cc` | Cyclomatic complexity, highest first, then the order of `crap`. |
| `name` | Name, then file and start line. |

```sh
crap4blood . --lcov coverage.info --sort file --top 1
```

```text
FILE            LINE  FUNCTION         CC     COV  CRAP
src/main.blood     3  sample.identity   1  100.0%  1.00
FAIL 1/6 functions have CRAP >= 6.00
```

The last line of the table and of the Markdown output, the JSON `passed` field and the exit code always describe all analyzed functions. If no function remains, the table and the Markdown output have only the header and the last line, and the JSON output has `"functions":[]`. `--summary` with one of these options gives exit code 2.

### Exclusions

`--exclude GLOB` and `--exclude-fn PATTERN` remove functions from the analysis. The command removes a function when one or more globs or patterns match. An excluded function is not in any output format or summary, and it does not change the exit code. The command does not read a source file when all of its functions are excluded. Test files, the standard library and nested packages are always excluded.

```sh
crap4blood . --lcov coverage.info --exclude 'src/generated/**' --exclude-fn sample.untested
```

```text
FILE            LINE  FUNCTION             CC     COV  CRAP
src/main.blood     7  sample.classify       2  100.0%  2.00
src/main.blood    44  sample.main           1    0.0%  2.00
src/main.blood     3  sample.identity       1  100.0%  1.00
src/main.blood    30  sample.Counter.step   1  100.0%  1.00
src/main.blood    35  sample.literals       1  100.0%  1.00
PASS 5 functions
```

Put each glob and pattern in quotation marks, so that the shell does not change it. Matching is case-sensitive on every platform. A glob must match the whole path in the report, and a pattern must match the whole function name in the report.

| Syntax | In `GLOB` | In `PATTERN` |
|---|---|---|
| `*` | Zero or more characters, but not `/`. | Zero or more characters, also dots. |
| `?` | One Unicode character, but not `/`. | One Unicode character. |
| `**` | As a complete path segment: zero or more path segments. In other positions: the same as `*`. | The same as `*`. |
| Other characters | Literal, also `[`, `]`, `{` and `.`. | Literal. |

- `**/generated.blood` matches `generated.blood` and `src/a/generated.blood`. `src/**` matches each file below `src/`. `sample.Counter.*` matches each method of `sample.Counter`.
- One `./` at the start of a glob is ignored. On Windows, a `\` in a glob is the same as `/`.
- A glob or a pattern that matches nothing is not an error.
- These values give exit code 2: an empty value, and a glob that is only `./`, starts or ends with `/`, or contains a `..` segment.
- If the exclusions remove every function, the exit code is 2.
- Without `--lcov`, bloodwork still runs all tests of the project.

### Summary output

`--summary` writes six lines to stdout. The summary always uses every analyzed function.

```sh
crap4blood . --lcov coverage.info --summary
```

```text
functions: 6
passed: 5
failed: 1
average CRAP: 4.50
worst: src/main.blood:15 sample.untested CRAP 20.00
FAIL 1/6 functions have CRAP >= 6.00
```

`failed` is the number of functions with a score at or above the threshold. The average is the arithmetic mean of the exact scores. The worst function is the first function in the default order of the table.

`--summary --json` writes one JSON object and a final newline:

```json
{"threshold":6.0,"passed":false,"summary":{"functions":6,"passed":5,"failed":1,"average_crap":4.5,"worst":{"name":"sample.untested","file":"src/main.blood","start":15,"end":23,"cc":4,"coverage":0.0,"crap":20.0}}}
```

`--summary --format markdown` writes the same lines as a Markdown list, a blank line and the last line:

```markdown
- functions: 6
- passed: 5
- failed: 1
- average CRAP: 4.50
- worst: src/main.blood:15 sample.untested CRAP 20.00

FAIL 1/6 functions have CRAP >= 6.00
```

`--summary` with the format `github` or `sarif` gives exit code 2.

In the JSON summary, `average_crap` is not rounded. `worst` has the same fields as a function in the full JSON output. The object has no top-level `functions` field.

### Baseline

Use a baseline when a project already has functions at or above the threshold. The command then fails only when a function at or above the threshold is new or has a higher score than in the baseline.

```sh
crap4blood . --lcov coverage.info --write-baseline crap-baseline.json
crap4blood . --lcov coverage.info --baseline crap-baseline.json
```

`--write-baseline FILE`:

- It writes the same bytes as `--json`, writes nothing to stdout and returns 0, also when functions are at or above the threshold.
- It replaces an existing `FILE`, but only after the analysis succeeds. It does not create directories.
- It does not replace `package.blood`, the LCOV file, the config file of this run or an analyzed source file. This gives exit code 2.
- You can use it only with `PROJECT`, `--lcov`, `--threshold`, `--exclude`, `--exclude-fn`, `--config` and `--no-config`.

`--baseline FILE`:

- `FILE` is a full JSON report in UTF-8 from `--write-baseline`. A JSON report from `--json` without display options is also valid. A JSON summary and a JSON report from `--baseline` are not valid.
- The command finds a function by its file and its name. Line numbers do not change the result. A renamed or moved function is one removed function and one new function. If the same file and name occur twice, the exit code is 2.
- The current threshold applies, not the threshold in `FILE`. The command compares exact scores, without rounding.
- `--exclude` and `--exclude-fn` also apply to the functions in `FILE`.

A relative `FILE` is relative to the current directory.

| Status | Meaning |
|---|---|
| `REGRESSION` | The score is at or above the threshold, and the function is new or its score is higher than in the baseline. |
| `NEW` | The function is not in the baseline and is not a regression. |
| `CHANGED` | The score is different from the baseline and is not a regression. |
| `UNCHANGED` | The score is the same. Reports do not show these functions. |
| `REMOVED` | The function is only in the baseline. It does not change the exit code. |

```text
REGRESSION src/main.blood:15 sample.untested 19.50 -> 20.00
REGRESSION src/main.blood:48 sample.added none -> 12.00
CHANGED src/main.blood:44 sample.main 3.00 -> 2.00
NEW src/main.blood:3 sample.identity none -> 1.00
REMOVED src/main.blood sample.gone
FAIL 2 regressions
```

The last line is `PASS 0 regressions` when there is no regression. The other formats show the same comparison:

- `markdown` has the columns `FILE`, `LINE`, `FUNCTION`, `BASELINE`, `CRAP` and `STATUS`.
- `json` has the displayed functions in `functions` and one more field, `baseline`. This object has the counts `regressions`, `new`, `changed` and `unchanged` of all functions, the displayed `changes` and all `removed` functions. `passed` is `true` when there is no regression.
- `github` and `sarif` have only the displayed regressions.
- With `--summary`, `failed` is the number of regressions. The summary has one more line, `removed: R`, or the JSON field `removed`.

The display options apply to the functions that are not `UNCHANGED`. `--failed` shows only regressions. The display options do not hide removed functions.

### Config file

The command reads `PROJECT/crap4blood.json` when this file exists. It does not search other directories. `--config FILE` reads only `FILE`, and a missing `FILE` gives exit code 2. `--help` and `--version` read no config file.

```json
{
  "threshold": 6,
  "format": "table",
  "summary": false,
  "top": 20,
  "failed": false,
  "sort": "crap",
  "exclude": ["src/generated/**"],
  "exclude_fn": ["sample.Counter.*"],
  "lcov": "coverage.info",
  "baseline": "crap4blood-baseline.json"
}
```

- Every key is optional. Each key has the same rules as the option with the same name. `exclude` and `exclude_fn` are lists for `--exclude` and `--exclude-fn`. There is no key for `--write-baseline`.
- The file is strict JSON in UTF-8, with an optional byte order mark. Comments, trailing commas, `null`, unknown keys, duplicate keys and invalid values give exit code 2, also when the command line replaces the value. The command checks the file before it runs bloodwork.
- A relative `lcov` or `baseline` path in the file is relative to the directory of the file.

An option on the command line replaces the value of its key. One or more `--exclude` options replace the complete `exclude` list, and `--exclude-fn` replaces `exclude_fn` in the same way. `--json` also replaces `format`. No option sets `summary` or `failed` to `false`. Use `--no-config` or a different `--config` file instead.

Some options also ignore other keys:

| Option | Ignored keys |
|---|---|
| `--summary` | `top`, `failed` and `sort`. Also `format` when it is `github` or `sarif`. |
| `--top`, `--failed` or `--sort` | `summary` |
| `--format github` or `--format sarif` | `summary` |
| `--write-baseline` | `format`, `summary`, `top`, `failed`, `sort` and `baseline` |

Each other conflict, for example `summary` and `top` in the same file, gives exit code 2.

### Exit codes

All output formats and all summaries give the same exit code for the same input.

| Exit code | Meaning |
|---|---|
| 0 | Every analyzed function that is not excluded has a score below the threshold (default 6). With `--baseline`: no regression. With `--write-baseline`: the file is written. |
| 1 | One or more of these functions have a score at or above the threshold, also when a display option hides them. With `--baseline`: one or more regressions. |
| 2 | Invalid input, an unknown format, an invalid or missing option value, a conflict of options or a tool error, for example malformed LCOV or JSON, an invalid baseline, a missing `--config` file, an invalid config file, no function found, or every function excluded. |

A function without coverage data has coverage 0. If the source range of a function cannot be found, the command stops with exit code 2.

## GitHub Action

The Action downloads a released crap4blood binary, checks its checksum, sets up Blood and runs the analysis.

```yaml
name: CRAP

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  security-events: write

jobs:
  crap:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
      - uses: tomiwu/crap4blood@v0
        id: crap
        with:
          sarif: true
      - uses: github/codeql-action/upload-sarif@v4
        if: ${{ !cancelled() && steps.crap.outputs.sarif-file != '' }}
        with:
          sarif_file: ${{ steps.crap.outputs.sarif-file }}
```

Pull requests from forks and some other pull requests cannot upload to code scanning, because their token has no `security-events: write`. In that case, upload the file as an artifact:

```yaml
      - uses: actions/upload-artifact@v7
        if: ${{ !cancelled() && steps.crap.outputs.sarif-file != '' }}
        with:
          name: crap-sarif
          path: ${{ steps.crap.outputs.sarif-file }}
```

Without `lcov`, the Action installs Clang, lld and bloodwork when necessary, and bloodwork runs the tests of the project one time. If a step before the Action writes an LCOV file, use that file. The Action then does not install bloodwork and does not run tests:

```yaml
      - uses: tomiwu/crap4blood@v0.1.0
        with:
          path: packages/app
          lcov: coverage.info
```

On native Windows x86-64, bloodwork does not run, so the Action needs an LCOV file. Set `lcov`, or set the key `lcov` in the config file. Without both, the Action stops with exit code 2 before it downloads anything, also with `fail-on-breach: false`.

```yaml
  crap-windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v7
      - uses: tomiwu/crap4blood@v0
        with:
          lcov: coverage.info
```

### Action inputs

| Input | Default | Meaning |
|---|---|---|
| `version` | empty | The crap4blood release: `vX.Y.Z`, `X.Y.Z` or `latest`. Empty selects the version of the Action. |
| `path` | `.` | The project directory that contains `package.blood`. |
| `lcov` | empty | An LCOV file for `--lcov`. Necessary on Windows when the config file has no `lcov`. |
| `threshold` | `6` | The value of `--threshold`. |
| `format` | `github` | The report in the job log, as for `--format`: `table`, `json`, `markdown`, `github` or `sarif`. |
| `baseline` | empty | A baseline file for `--baseline`. |
| `config` | empty | A config file for `--config`. Empty reads `crap4blood.json` in `path` when this file exists. |
| `sarif` | `false` | With `true`, the Action writes a SARIF file. `format: sarif` also writes this file. |
| `fail-on-breach` | `true` | With `false`, a function that fails the gate does not fail the step. An error always fails the step. |

- Relative paths are relative to `GITHUB_WORKSPACE`. In annotations and in SARIF, the Action makes the paths relative to the repository root. The formats `table`, `json` and `markdown` keep paths relative to `path`.
- Precedence: an Action input that is not empty, then the config file, then the default of the command. `threshold` and `format` have default values in the Action. Set `threshold: ''` or `format: ''` to use the value of the config file.

### Action outputs

| Output | Meaning |
|---|---|
| `exit-code` | The [exit code](#exit-codes) of crap4blood. It is `2` for each error of the Action. |
| `failures` | The number of functions that fail the gate, or the number of regressions with a baseline. Display options do not change it. It is empty after an error. |
| `sarif-file` | The absolute path of the SARIF file, or an empty value. |

### Action versions and runners

- `tomiwu/crap4blood@v0` follows the newest `0.x` release. An exact tag, for example `tomiwu/crap4blood@v0.1.0`, always uses the same release.
- If `version` selects a different release, Blood and bloodwork still have the versions that the Action pins.
- Supported runners: Linux x86-64 with glibc 2.39 or later (`ubuntu-24.04`), macOS 15 or later on Apple Silicon (`macos-15`), and Windows x86-64 (`windows-latest`, experimental, only with an LCOV file). macOS and Windows work only when the release has an archive for them. Release 0.1.0 has no Windows archive. Other runners, for example Windows arm64, stop with an error.
- The Windows runner needs PowerShell 7 (`pwsh`) and Python 3 as `python`. GitHub-hosted runners have both.

To list the Action on GitHub Marketplace, the owner opens `action.yml` on GitHub, selects "Draft a release", selects "Publish this Action to the GitHub Marketplace" and publishes the release by hand.

## Dependency updates

Two tools keep the dependencies up to date. Both make pull requests, and the branch protection on `main` stays on.

- Dependabot (`.github/dependabot.yml`) updates the GitHub Actions and the npm packages of `.sandcastle` each week. It makes one pull request for each ecosystem for the minor and patch updates. It does not change `anomalyco/blood/*`.
- `.github/workflows/update-blood.yml` runs each week and on `workflow_dispatch`. It reads the newest release of `anomalyco/blood` and the newest commit of `gothammm/bloodwork`. When one is newer than the pin, it opens one pull request on the branch `deps/blood-<version>`. The pull request changes the toolchain in the manifests, the version and the checksums in `.sandcastle/Containerfile`, the `setup-blood` version and the Windows version in `.github/actions/setup-blood/action.yml`, the Blood version in this README and the commit in `scripts/install-bloodwork.sh`. It does nothing when a pull request or a branch for the same versions exists. You must still update the Blood version in `docs/` by hand.
- `.github/workflows/auto-merge-deps.yml` enables squash auto-merge for the pull requests of `dependabot[bot]` and for the `deps/blood-*` branches of this repository. A pull request merges only when check, lint, test, build and crap pass. Nobody uses an admin merge.

The workflows use only `GITHUB_TOKEN`. A push or a pull request from `GITHUB_TOKEN` does not start other workflows, so `scripts/update-blood.sh` starts CI with `gh workflow run ci.yml --ref <branch>` and starts the auto-merge workflow for the new pull request. For this reason `update-blood.yml` has `actions: write` in addition to `contents: write` and `pull-requests: write`. `GITHUB_TOKEN` cannot change a file in `.github/workflows`, so the `setup-blood` pin and the Windows pin are in the local action `.github/actions/setup-blood/action.yml`. Run `bash scripts/protect-main.sh` once. It enables `allow_auto_merge` and lets `GITHUB_TOKEN` open pull requests.

After a Blood version bump merges, you must rebuild the container image of the loop with `bash scripts/build-image.sh`. `scripts/start-loop.sh` rebuilds only an image that does not run, so it keeps an old image with the old Blood version.

## Release

A release has one archive for each platform and the file `SHA256SUMS.txt`. Each archive contains the executable `crap4blood` (`crap4blood.exe` on Windows) and `LICENSE`.

| Archive | Requirements |
|---|---|
| `crap4blood-vX.Y.Z-linux-x86_64.tar.gz` | Linux x86-64 with glibc 2.39 or later, because the build uses Ubuntu 24.04. The binary needs no other shared library. |
| `crap4blood-vX.Y.Z-macos-arm64.tar.gz` | macOS 15 or later on Apple Silicon. This archive can be missing. |
| `crap4blood-vX.Y.Z-windows-x86_64.zip` | Windows 10/11 x86-64, experimental. The binary needs `VCRUNTIME140.dll` from the [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist), because Blood [links the C runtime dynamically](https://github.com/anomalyco/blood/issues/1470). This archive can be missing. |

The binary also needs the `blood` command and, without `--lcov FILE`, the `bloodwork` command. See [Requirements](#requirements).

### Download and verify

```sh
tag=v0.1.0
gh release download "$tag" --repo tomiwu/crap4blood --pattern '*linux-x86_64.tar.gz' --pattern SHA256SUMS.txt
sha256sum --check --ignore-missing SHA256SUMS.txt
tar -xzf "crap4blood-$tag-linux-x86_64.tar.gz"
./crap4blood --version
```

On macOS, use the pattern `'*macos-arm64.tar.gz'` and `shasum -a 256 --check --ignore-missing SHA256SUMS.txt`.

On native Windows, use PowerShell:

```powershell
$tag = 'vX.Y.Z'
$zip = "crap4blood-$tag-windows-x86_64.zip"
gh release download $tag --repo tomiwu/crap4blood --pattern $zip --pattern SHA256SUMS.txt
$digest = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if ((Get-Content SHA256SUMS.txt) -notcontains "$digest  $zip") { throw 'The checksum is wrong.' }
Expand-Archive $zip -DestinationPath .
.\crap4blood.exe --version
```

### Make a release

The first release must include the reusable GitHub Action. Do not push the first tag before the Action is on `main`.

1. Merge a pull request that sets the same new version in `package.blood` and in every other place that reports the version: `version()` in `src/report.blood`, the tests in `src/` and `tests/fixtures/sample.expected.sarif`. In the same pull request, move the `Unreleased` changes of `CHANGELOG.md` into an entry `## [X.Y.Z] - YYYY-MM-DD`. For the first release, use the prepared entry 0.1.0. Correct its date if the release happens on a different day.
2. Wait for CI on `main` to pass.
3. Create and push the tag:

   ```sh
   git tag -a v0.1.0 -m "crap4blood v0.1.0" <commit>
   git push origin v0.1.0
   ```

4. `.github/workflows/release.yml` does the rest. It checks the version and the changelog, builds the binaries, uploads the archives and the checksums, creates the GitHub Release and moves the tag `v0` to the newest `0.x` release. It adds the macOS archive and the Windows archive later, each one when its build succeeds. A failure on macOS or Windows does not change the Linux release or the other archive.

Do not move a version tag. Do not enable immutable releases for this repository, because the workflow adds the macOS and Windows archives after the publication.

### Dry run and manual run

A manual run is a dry run by default. It does the checks and the builds and stores the files as workflow artifacts. It publishes nothing. A dry run does not need an existing tag: without the tag, it builds the commit of the selected branch. The version in `package.blood` and the changelog entry must still agree with `tag`.

```sh
gh workflow run release.yml -f tag=v0.1.0
```

To publish an existing tag by hand, set `dry-run` to `false`:

```sh
gh workflow run release.yml -f tag=v0.1.0 -f dry-run=false
```

### Rerun

You can rerun a job or the complete workflow. A rerun adds only missing files. It never replaces an archive, moves a version tag or deletes a release. It stops with an error when the files of the release do not agree with the checksums. A rerun of an older release does not move `v0` back.

To add a missing macOS or Windows archive, rerun the job `build-macos` or `build-windows` of the release run. GitHub then also runs `publish-macos` or `publish-windows`. The run can be green although this job failed, so look at the job itself:

```sh
gh run view <run-id> --json jobs --jq '.jobs[] | select(.name == "build-windows") | .databaseId'
gh run rerun --job <job-id>
```

GitHub permits a rerun for 30 days. After that, start a manual run with `dry-run` set to `false`.

## Development

```sh
bash scripts/precommit.sh
```

`scripts/self-crap.sh` builds crap4blood and runs it on this repository. Every function must have a CRAP score below 6.

### CI

The CI workflow `.github/workflows/ci.yml` uses the shared workflows of [tomiwu/actions](https://github.com/tomiwu/actions) at the major tag `v1`.

- Job `ci` calls `tomiwu/actions/.github/workflows/blood-ci.yml@v1`. It runs the old jobs `check`, `lint`, `test` and `build` with the same commands. The lint command also runs `scripts/check_repo.py`.
- Job `test-loop` runs the loop tests with Node 22.
- Job `crap` runs `scripts/self-crap.sh`.
- Job `windows` runs the Windows checks.
- Job `action-test` calls `.github/workflows/action-test.yml`. This workflow runs only when `ci.yml` calls it, so it does not run twice.
- Job `gate` needs every other job and runs with `if: always()`. It fails unless every needed job succeeded.

The branch protection of `main` requires only the check `gate`. `scripts/protect-main.sh`, `REQUIRED_CI_JOBS` in `.sandcastle/main.mts` and `scripts/check_repo.py` use the same name.

### Windows checks

The CI job `windows` and the job `action-test-windows` of `.github/workflows/action-test.yml` run on native Windows. They are not required checks by name, but job `gate` needs job `windows` and job `action-test`. If one of them fails, `gate` fails, and the pull request cannot merge.

### Record the demo again

The GIF at the top of this page is a recording of the real command on a copy of `tests/sample/`. Record it again when a new version changes the output:

```sh
bash scripts/record-demo.sh
```

The script builds crap4blood, plays [docs/demo/demo.tape](docs/demo/demo.tape) with [VHS](https://github.com/charmbracelet/vhs) 2.0.1 and replaces `docs/demo/demo.gif`. It needs Blood, Clang, bloodwork, `curl` and [FFmpeg](https://ffmpeg.org) on `PATH`. VHS also needs an installed monospace font, for example JetBrains Mono or DejaVu Sans Mono. If `vhs` 2.0.1 is not on `PATH`, the script downloads it to a temporary directory and checks its SHA-256. This download works on Linux x86-64 and macOS arm64.

The tape waits for the expected output. If the output of a command changes, the recording stops with an error: change the tape and record again. Look at the new GIF before you commit it. `scripts/check_repo.py` checks that the GIF is smaller than 1 MB.

See [docs/overview.md](docs/overview.md) and [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md).

## License

This repository is public because crap4blood is a generic tool. It is available under the [MIT license](LICENSE).
