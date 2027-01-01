# crap4blood

crap4blood is a CRAP score tool for the Blood programming language. It is one pure-Blood package.

- Read `docs/PRD.md`, `docs/overview.md` and `docs/CODING_STANDARDS.md` before you change code.
- Run `bash scripts/precommit.sh` before each commit.
- Blood is pre-alpha. Use `blood guide <topic>` of the installed Blood 0.0.25 to check syntax and standard library functions.
- Blood has no formatter.
- `tests/sample/` is a separate package. Do not move it into `src/`.
- Write all text in English, ASD-STE100 Simplified Technical English.
- When you fix an agent error, add a check that catches the same class of error as early as possible.
- Coding rules are in `docs/CODING_STANDARDS.md`. In short:
  - Write functional code: small pure functions, comprehensions, `map`, `filter`, `fold`, `count`, `match` and `?`. Use a loop only for a scanner or an algorithm when the functional form is longer.
  - Write a comment only when the reason is not obvious. Use as few lines as possible. Do not add pass-through wrappers.
  - Only `main` in `src/main.blood` provides real handlers. Other code uses `needs` and `fails`. Tests provide only in-memory or fake handlers.
  - Model choices with enums and structs.
