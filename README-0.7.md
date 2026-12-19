# Genesis 0.7 · native preview

Genesis is a language for coding agents. The native compiler checks safety, loop termination and declared contracts before building an executable. The default path on Linux uses C++20 and a linked Z3 solver. The frontend, verification and generated executable run without Node, JavaScript, Rust, Lean or a network service.

[Compiler implementation](v07/) · [Application compatibility](v07/compatibility.txt) · [Astra benchmark](study07/README.md)

## First run

The Linux x86-64 kit includes a compiler, built on Debian 13 with GCC 14.2 and Z3 4.13.3. On a compatible system install the Z3 runtime library (libz3.so.4) and g++. Building from Git requires make and libz3-dev. The kit bundles matching headers under v07/.deps. The launcher builds the compiler if it is missing.

```sh
make -C v07
./genesis --version
./genesis prove applications/transfer07
./genesis test applications/native07
./genesis run applications/native07
./genesis build applications/pairs -o tournament
printf '10000000' | ./tournament
```

The native example prints 42. The tournament program returns 49999995000000. Output paths must be new. Use a directory with main.gen or name a .gen file. Relative imports are checked recursively. The compiler accepts check, prove, test, run and build. Check and prove both run the full proof pass. Generated programs require only ordinary C++ runtime libraries. A program may read and write files, so run trusted code only.

## Writing verified programs

```genesis
@count(n:I)I
  requires n>=0 && n<=1000
  ensures result==n
  decreases n
{
  if n==0 {return 0}
  count(n-1)+1
}
```

Each recursive call needs a strictly smaller nonnegative integer measure. Changing n-1 to n blocks compilation. Recursion currently supports direct integer-returning functions with postconditions. A termination proof gives no bound on stack usage.

[Account transfer](applications/transfer07/main.gen) proves conservation of funds across nested records. [List updates](applications/samples/main.gen) checks a write and an inductive scan. [Billing](applications/tiered/main.gen) reduces a proved accumulation loop to multiplication. [The async example](applications/native07/main.gen) awaits a native task with immediate joining.

### Data and effects

- Types include I (signed integers within ±9007199254740991), B, S, [I], Unit and previously declared record types. Locals introduced with let are immutable. Use var or := for mutable locals.
- Use requires for input domains and ensures for the behavior callers need. Arithmetic, division, indexing, allocation and assertions must be safe on every modeled path. Each while needs invariants and a decreases expression. The native for rules support additive and subtractive reductions over a bounded range, including sums of consecutive indices starting at zero.
- A filter such as `@=pack(prefix(numbers(s)))` expands to a function from stdin text to stdout text. numbers accepts up to ten million whitespace-separated signed decimals with absolute value up to 100000000. Invalid or out-of-domain input returns an empty list. This explicit total conversion has different semantics from the old partial ints parser.
- With the io effect, readTextOr(path,fallback) and readBytesOrEmpty(path) return fallback values on failed or oversized reads (10 MB cap). tryWriteText(path,text) creates or truncates a file and returns a Boolean. The checker models unknown file contents and write success conservatively. It does not guarantee filesystem availability or durability.

## Verification boundary

Genesis constructs symbolic states for branches, function calls, records and arrays. At each obligation it asks whether the current path and the negation of the required property can hold together. A satisfiable query, unknown answer, timeout, unsupported operation or exhausted proof budget stops compilation. Functions with preconditions also need a satisfiable domain. Integer loop variables are replaced with fresh values, then the compiler checks invariant preservation and a strict decrease. For direct recursion it assumes the postcondition only at smaller arguments. List primitives use bounds on element magnitude and length. For example, prefix requires enough integer range for every intermediate sum.

The trusted components include the compiler rules, Z3, runtime primitives and GCC. This version uses a native SMT solver for logical decisions and has no independent certificate replay. The old .gproof format belongs to 0.6. Correctness is relative to explicit contracts and primitive models. Safety alone cannot prove business intent. Host failures, resource limits, the machine code and the compiler itself remain outside these proofs.

## Coverage

The new compiler accepts all six 0.6 proof examples and two new applications. Eleven older applications remain unsupported. Missing pieces include general enums and generics, non-integer collections, unrestricted loops and callbacks, host FFI, database and web APIs, the browser and WebAssembly targets, the editing protocol and proof replay. The backend emits C++ and calls g++ -O3. Direct LLVM and Cranelift backends are still open work.

Run `make -C v07 test` with Python 3 to exercise the preview. Run `python3 v07/compat.py` for the application inventory. The historical Node-based toolchain remains separate in the Git checkout under [genesis06](genesis06) and [its documentation](README-0.6.md). npm commands and the earlier offline playground target 0.6. The native kit excludes the historical toolchain.
