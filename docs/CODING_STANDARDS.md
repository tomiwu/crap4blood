# crap4blood coding standards

Scope: all Blood code in this repository. Use Blood 0.0.25 and the standard `package.blood` manifest.

## 1. Design

1. **Keep each concern in its own file.** The modules are `main`, `outline`, `lcov`, `ranges`, `score` and `report`. Reason: a change then touches a small part of the code.
2. **Compose the pipeline in `src/main.blood`.** Read, map, score and write. Reason: each step is easy to test alone.
3. **Model the domain with structs and enums.** Use `Option` for a value that can be absent. Reason: the compiler finds mix-ups.
4. **Use a trait or a service only when there are two or more real implementations, or when a test needs a replacement.** Reason: an abstraction has a cost.
5. **Keep side effects at the edge.** Only `src/main.blood` reads files, runs processes, reads the environment and writes output. `scripts/check_repo.py` checks this rule. Reason: pure code is predictable.
6. **Write a unit test for each rule.** Put tests for `src/x.blood` in `src/x_tests.blood`. Reason: small tests find the exact failure.
7. **Do not add external package dependencies.** Reason: the package stays simple to build.

## 2. Blood code

8. **Start each file with `namespace crap4blood`.** Mark public items `pub` and internal items `priv`. Reason: the visibility is explicit.
9. **Use the least access for parameters.** A bare parameter reads. `mut` changes. `move` takes ownership. Reason: the caller sees what the function does.
10. **Clone only when necessary.** Use a borrow when a borrow is sufficient. Reason: unnecessary clones cost time and memory.
11. **Report errors with typed `fails` values.** Use an enum or a struct for errors. Propagate errors with `?`. Reason: errors stay visible in types.
12. **Do not hide an error with a default value.** Use `??` only when the default is correct for the domain. Reason: a hidden error can make a bad project pass the gate.
13. **Use local mutation only for local accumulators.** Reason: local changes are easy to follow.
14. **Use `defer` to remove temporary resources.** Reason: cleanup also occurs after an error.
15. **Do not use unsafe code or FFI.** Reason: the tool does not need them.
16. **Keep the CRAP score of every function below 6.** Write small functions with few branches and good test coverage. Reason: the tool must pass its own gate.
17. **Do not disable a lint rule to pass a check.** Fix the code. Reason: the rules protect the code.
18. **Give an explicit result type to every public function.** Reason: the interface is clear.
19. **Run external commands with argument lists.** Do not use a shell. Reason: paths and arguments cannot become shell commands.

## 3. Layout of text

Blood has no formatter. Use four spaces for indentation and LF line endings. Keep lines at or below 120 characters when this is practical. Write all code, comments and documents in English.

## 4. Checks

| Check | Command |
|---|---|
| Types and ownership | `blood check` |
| Lint | `blood lint` |
| Tests | `blood test` |
| Build | `blood build crap4blood.main --release -o crap4blood` |
| CRAP | `scripts/self-crap.sh` |
| All checks | `bash scripts/precommit.sh` |

## 5. Errors in the process

When you find an agent error, fix the error. Then add a check at the earliest point that catches the same class of error. Show that the check fails without the fix and passes with the fix. Record the check in the pull request description.
