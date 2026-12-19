# Genesis 0.8 · LLVM preview

Genesis is a programming language for coding agents. The compiler checks arithmetic, indexing, termination and declared contracts before it emits LLVM IR. Version 0.8 runs [19 applications](applications/README.md) on Linux x86-64, from a tiny interpreter to a SQLite-backed dashboard.

[Applications](applications/README.md) · [Benchmark results](study08/README.md) · [Validation log](v08/validation.txt) · [Verifier](v08/verify.hpp) · [LLVM backend](v08/llvm.hpp)

## Quick start

Use the extracted kit or a Git checkout. The kit contains the compiler and native runtime object. On Debian 13, install `gcc libstdc++-14-dev libllvm19 libz3-4 libsqlite3-0 zlib1g-dev`. A source build also needs `make g++ libz3-dev`. The kit includes matching Z3 headers and their license under v07/.deps. For a source build or after editing compiler files, run `make -C v08`. The launcher builds missing binaries automatically.

```sh
./genesis --version
./genesis prove applications/transfer07
./genesis test applications/ledger
./genesis run applications/minilang -- '(let n 7 (* n 6))'
./genesis ir applications/pairs > pairs.ll
./genesis build applications/traffic -o traffic-report
./traffic-report applications/traffic/requests.tsv
```

Build output paths must be new. Commands accept a .gen file or a directory containing main.gen. Use `--` before program arguments. Programs can read and modify files. Only run trusted code.

## One checked scan

Save this example as positives.gen and run `printf '3 -7 0 8' | ./genesis run positives.gen`. It returns 2.

```genesis
@count(xs:[I])I
  ensures result>=0 && result<=len(xs)
{
  n:=0
  for i,x in xs invariant n>=0 && n<=i {
    if x>0 {n+=1}
  }
  n
}
@=str(count(numbers(s)))
test "empty" {assertEq(count([]),0)}
```

The invariant holds initially and after every element. At exit the index equals the input length. Try changing `n+=1` to `n+=2` to see the verifier reject the implementation. The contract bounds the result. It does not specify exactly which values count as positive. A strong specification is part of writing a correct program.

## How compilation works

1. The C++20 frontend resolves relative imports and parses each declaration, including unused functions and tests.
2. The [symbolic checker](v08/verify.hpp) generates proof obligations. A counterexample, inconclusive solver answer, timeout, unsupported construct or exhausted proof budget rejects compilation. Both `check` and `prove` run this pass. There is no flag to skip it.
3. The checked tree lowers directly to [LLVM IR](v08/llvm.hpp). The `ir` command prints this representation. For native builds, [LLVM 19](v08/object.hpp) parses and verifies the module, runs its O3 pipeline, verifies it again and emits an x86-64 object. The system C compiler driver only links objects and libraries. No C++ source is generated for the application.
4. A precompiled [native runtime](v08/runtime.cpp) provides text, collections, files and optional [local services](v08/http.hpp). The executable needs neither LLVM nor Z3 at runtime. Browser controls use JavaScript. The interop demo intentionally invokes Python 3.

### Language and limits

- Scalars include I (−9007199254740991 through 9007199254740991), B and byte strings S. Use [I] for integer lists, T for immutable text sequences and D for mutable tables. Record fields can use previously declared record types. Use `let` for immutable bindings and `:=` for mutable locals.
- Use `requires` for caller obligations and `ensures` for results. Each while loop requires invariants and a decreasing integer measure. Direct recursion requires a postcondition, a decreasing measure and an integer or record result. Await performs an immediate call. There is no concurrent scheduler.
- Indexed iteration uses a snapshot of the sequence. Range loops support bounded additive reductions. The shorthand `@=...` defines a text filter from stdin to stdout. `numbers(s)` accepts at most ten million whitespace-separated signed integers of magnitude at most 100000000. Malformed input yields an empty list. Pure scalar loops over this primitive can scan in batches of 1024 and restore the initial accumulators on invalid input.
- The io effect gates files, program arguments, SQLite and external operations. Reads over 10 MB use the specified fallback. Memory for most heap values lasts until program exit or the end of the current HTTP request. Repeated concatenation can be expensive.
- Eleven historical applications were ported to the checked subset. The previous sources remain under legacy07. Release 0.8 does not implement every historical language feature. General-purpose FFI, arbitrary generics, the browser/WebAssembly compiler targets, the editing protocol and independent proof replay remain outside this preview.

### What is trusted

Proofs concern the modeled behavior and the contracts supplied. The compiler, Z3, primitive specifications, native runtime, LLVM and linker are trusted. Many operations, including parsing, table lookups and file reads, use abstract results or bounds. A proof of safe arithmetic or a valid index does not establish database durability, hardware behavior, resource availability, the full correctness of an HTTP service or the intent of a business rule. The proof gate uses no Lean installation or external proof service.

## Reproduce the tests

```sh
make -C v08 test
python3 -B v08/apps.py
python3 -B study08/bench.py
```

Python 3 runs the regression and application suites. The last command checks submission hashes and reports recorded benchmark data. See [the study](study08/README.md) for fresh native timings. To also drive Pulse and Press in Chromium, run `python3 -B v08/apps.py --browser` with Node, Playwright Core installed under playground/node_modules and Chromium at /usr/bin/chromium. The browser harness is optional and its dependencies are excluded from the release archive.

Earlier toolchains remain separate in Git. Use genesis07 for the C++ backend or genesis06 for the historical Node toolchain.
