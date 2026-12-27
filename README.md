# crap4blood

crap4blood calculates the CRAP score of each function in a [Blood](https://blood-lang.org) project.

```text
CRAP = cc² × (1 − cov)³ + cc
```

Status: in development. The initial program only prints its version. See [docs/PRD.md](docs/PRD.md).

## Requirements

- Blood 0.0.25
- Clang 16 or later
- [bloodwork](https://github.com/gothammm/bloodwork) 0.2.1 (MIT), unless you give an LCOV file

## Build

```sh
blood build crap4blood.main --release -o crap4blood
bash scripts/install-bloodwork.sh "$HOME/.local/bin"
```

## Planned use

```sh
crap4blood .                         # run bloodwork and print a table
crap4blood . --lcov coverage.info    # read an existing LCOV file
crap4blood . --json --threshold 6    # print JSON
```

The exit code is 0 when every function has a score below the threshold. The exit code is 1 when a function has a score at or above the threshold. The exit code is 2 for an error.

## Development

```sh
bash scripts/precommit.sh
```

See [docs/overview.md](docs/overview.md) and [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md).

## License

This repository is public because crap4blood is a generic tool. It is available under the [MIT license](LICENSE).
