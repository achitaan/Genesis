# Working on Genesis

Genesis 1.5 compiles checked programs to Linux x86-64 through LLVM 19. The current launcher is [genesis](genesis), the toolchain lives in [v15](v15), and the [README](README.md) covers dependencies and syntax. The versioned directories preserve previous releases. Check the launcher before choosing a compiler to change.

## First run

Run these commands from the repository root. Rebuild after source edits because the launcher only builds missing artifacts.

```sh
make -C v15
./genesis --version
./genesis prove study15/weighted.gen
printf 'oak 12\nash 7\n' | ./genesis run study15/weighted.gen
./genesis test applications/ledger
```

The filter should print `oak 24` and `ash 14` on separate lines. The proof output shows the inferred domain of `twice`. To inspect generated code, run `./genesis ir study15/weighted.gen`.

## Write a program

Start with a small filter and an independent example of its expected output.

```genesis
@{
  #counts
  for word in words(s) {
    ?counts[word]+=1
  }
  for key in sortedKeys(counts) {
    emit(key,?counts[key])
  }
}
```

- The input is `s`. Use `emit` for space-separated lines or a final string expression for exact output.
- The first assignment declares a mutable local. Initialize it before any branches that need to share it. Parameters, loop variables and `let` bindings are immutable.
- Use `#d` to create an empty table. To populate a new table from records, use `d=indexRows(lines,0,2)` directly. Combining these declarations attempts to reassign an immutable binding.
- Define a helper with `@twice(n)=n*2` and call it with `twice(n)`. Use explicit types and contracts when the inferred numeric domain is too narrow.
- Check the application rule as well as the type. For example, when errors depend on input order, compare the positions returned by `repeatAt` and `missingAt`.

See [events.gen](study15/events.gen) for state transitions, [samples](applications/samples/main.gen) for quantified contracts and [api](applications/api/main.gen) for a SQLite service.

## Change the compiler

| Concern | Start here |
|---|---|
| CLI, imports and compilation order | [main.cpp](v15/main.cpp) |
| Grammar, declaration resolution and inferred bounds | [parse.hpp](v15/parse.hpp), [infer.hpp](v15/infer.hpp) |
| Types, proof obligations and loop induction | [verify.hpp](v15/verify.hpp) |
| Code generation and index fusion | [llvm.hpp](v15/llvm.hpp), [join.hpp](v15/join.hpp), [object.hpp](v15/object.hpp) |
| Runtime, text and collections | [runtime.cpp](v15/runtime.cpp), [runtime.hpp](v15/runtime.hpp), [services.hpp](v15/services.hpp) |
| Numeric scanning and local services | [decimal.hpp](v15/decimal.hpp), [http.hpp](v15/http.hpp) |

Keep verification mandatory before code generation. Every proposed bound needs a proof, including at call sites. If a solver returns an inconclusive result, preserve the rejection. Add a negative test showing that unsafe code fails before an executable is produced. Use a separate runtime oracle for behavior outside the verifier's model.

For optimizations, compare the fast path with the general path on identical inputs. Include missing fields, duplicates, boundary values and partial reads where applicable. Check that values retained across iterations remain valid. Preserve SQLite durability and test restart recovery after changing writes.

## Validate and report

| Command | Coverage |
|---|---|
| `make -C v15 test` | Compiler regressions, rejected programs and runtime behavior |
| `make -C v15 apps` | Proofs, builds and independent checks for all 19 apps |
| `make -C v15 browser` | Application suite plus Chromium checks for Pulse and Press |
| `v15/sanitize.sh` | Runtime checks under AddressSanitizer and UndefinedBehaviorSanitizer |
| `python3 -B study15/report.py` | Validate and summarize archived measurements |

The browser suite needs the optional dependencies in the [test instructions](README.md#reproduce-the-tests). For fresh native timings, follow the [study protocol](study15/README.md#reproduce) and write to a new directory. Keep the inputs, compiler flags, correctness checks and number of passes comparable. Report latency alongside solved tasks for each model. Distinguish fresh attempts from replays after compiler changes.

Use the [public Evals trial kit](study15/trials/README.md) for the 1.5 briefs and 43 synthetic checks. Keep site code, private data and participant submissions in the separate replay workspace. Before committing, inspect `git status --short` and `git diff --cached --check`. State what ran and identify any untested paths.
