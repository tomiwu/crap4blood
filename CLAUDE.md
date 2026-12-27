# crap4blood

crap4blood is a CRAP score tool for the Blood programming language. It is one pure-Blood package.

- Read `docs/PRD.md`, `docs/overview.md` and `docs/CODING_STANDARDS.md` before you change code.
- Run `bash scripts/precommit.sh` before each commit.
- Blood is pre-alpha. Use `blood guide <topic>` of the installed Blood 0.0.25 to check syntax and standard library functions.
- Blood has no formatter.
- `tests/sample/` is a separate package. Do not move it into `src/`.
- Write all text in English, ASD-STE100 Simplified Technical English.
- When you fix an agent error, add a check that catches the same class of error as early as possible.
