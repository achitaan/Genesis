> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Native compilation in Genesis 0.5

The native backend lowers the checked Genesis syntax tree to safe Rust and invokes rustc with edition 2021 and optimization enabled. It needs Node.js 24 for the Genesis frontend and a Rust toolchain for compilation. Rust 1.88.0 was tested on Linux x86-64. No Cargo dependencies or network requests are needed. The finished executable does not require Node.js, the Genesis compiler or a Rust toolchain.

Install rustc on PATH or set RUSTC to an absolute compiler path. The source checkout also includes a Unix launcher, `./genesis`, which can find the existing toolchain in this workspace. Use `genesis` after installing the npm tarball.

## Compile once, execute many times

From the project root, try the traffic report on its sample data.

```sh
./genesis test applications/traffic --native
./genesis build applications/traffic --native -o out/traffic
./out/traffic applications/traffic/requests.tsv
./out/traffic applications/traffic/requests.tsv 500 50
```

Programs with a zero-argument `main` receive command line arguments through `args()`. A program with only `fn solve(input: Str) -> Str` becomes a filter. It reads all of stdin as UTF-8, calls the function once and writes the returned text verbatim. If both exist, main takes precedence.

```sh
./genesis build performance/submissions/a/compact/stock.gen --native -o out/stock
printf 'z -1\na 2\nz 1\na -3' | ./out/stock
```

Expect `2 a=2 z=1`. This sample source ships in the full kit.

To inspect the generated source, use `./genesis build applications/ledger --emit-rust -o out/ledger.rs`. The executable path defaults to the entry file stem with a .bin extension. The native build stages a temporary file beside the destination. A compiler failure leaves the previous executable intact. For a one-off use, `./genesis run applications/ledger --native -- 500 25 80` compiles to a temporary location and runs immediately. It recompiles on each invocation unless you enable the [artifact cache](targets.md). Time the built executable to measure execution alone.

## What runs natively

- Synchronous functions, recursive calls, multiple .gen files, basic generic helpers, direct function parameters, lambdas and collection callbacks, typed local bindings, branches, loops, safe integers, floats, booleans, strings, checked byte buffers and 32-bit operations.
- Ordinary records, tagged unions, options, results, pattern matches, lists and dictionaries. Runtime preconditions and postconditions are checked in optimized builds.
- The typed data operations such as map, filter, fold, groupBy, countBy, uniqueStrings, sortBy and sum. JSON serialization of supported data, local text and binary file operations, arguments and printing.
- Native embedded tests use `assert` and `assertEq` and stop on the first failure. Use the default verification command for generated property samples. The native compiler does not run the JavaScript program as a fallback.

## Limits

The backend is experimental. Use a [mixed build](targets.md) or JavaScript for asynchronous work, services, SQLite, DOM, dynamic Any values, JSON parsing, complex generic functions, functions returned as values, property generators and unsupported built-ins. Some valid Genesis programs may require explicit type annotations, or may fail native type inference. Unsupported operations return E_NATIVE or E_NATIVE_BUILD. Higher-order calls and escaping closures have limited support. A build checks the whole reachable module graph, including functions that the entry point never calls. The browser playground continues to use the JavaScript backend.

Strings are stored as byte slices with one to three bytes per UTF-16 unit. ASCII and ordinary BMP strings can use their original UTF-8 bytes. Whole strings convert at external boundaries. Indexing, slicing and split with an empty delimiter follow UTF-16 offsets. Character iteration follows code points. Isolated surrogate units at text I/O boundaries become replacement characters. Unicode case tables follow the Rust toolchain. Float formatting, conversion of unusual numeric text, recursive data, record field order in serialized JSON, and error messages can differ from the Node runtime. Lists and dictionaries have value semantics. Assignment can copy storage when an earlier version remains visible. No native memory, stack or CPU quotas are imposed by the executable. Run trusted programs only.

## How the speedups work

The backend emits native loops, checked integer operations and mutable local updates. Calls can borrow whole collections. A local list used only for appending strings and a final literal join can write directly into one output buffer. The pass preserves delimiter placement even for empty fields. Eligible string functions can write directly to that buffer. Fixed split projections read just the required prefix or suffix, with missing values checked only when accessed. Some indexed splits store offsets, while proven forward traversals can stream fields. A boolean dictionary used only to mark membership can use a hash set and combine an adjacent duplicate check and insertion. The analysis rejects transformations when aliasing, shadowing or unrelated uses invalidate the assumptions. See compiler/native-opt.ts and tests/native.test.mjs in the source kit.

Use `nativeSource(compile(path), 'program', false)` in the built compiler API to disable the additional fusion passes for comparisons. This still generates native Rust. The complete benchmark driver also uses the library form to insert both languages into an identical timing harness.

## Numeric loops

The numeric pass in compiler/native-numeric.ts recognizes counted loops. It can grow a list of repeated integers or flags in one operation, reserve storage for appends and traverse a bounded slice for regular writes. It retains the counter's final value. A conditional sum over a boolean list can become a branchless reduction. Fast paths check their assumptions about bounds, steps, integer ranges and starting totals once before entering the loop. Other inputs execute the ordinary checked implementation.

For eligible addition and multiplication in a simple loop, the compiler calculates conservative bounds with arbitrary-precision integers. It emits an unchecked operation only within a guarded path where the result must fit. For example, the product of two nonnegative integers below 2²⁶ fits within the safe integer range. More complex expressions keep individual checks wherever the bound is inconclusive. A local list with no remaining reads can give its storage to a sort or reverse. Large all-unsigned columns that fit in 32 bits can use narrower temporary sort keys. Other integers retain the full signed representation. This can trade additional temporary memory for sorting speed.

The source kit includes tests for skipped iterations, invalid indices, negative values, wide arithmetic, reused lists, overflow and the optimized and ordinary paths. The benchmark programs contain only standard Genesis code. The compiler uses no task names or predetermined answers.

