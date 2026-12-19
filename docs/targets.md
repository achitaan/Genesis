> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Execution targets and interoperability

A single checked .gen program can contain data processing, web handlers, storage, external library calls and compute kernels. Build the parts that benefit from native code as a standalone executable or embed WebAssembly in an ES module. All commands below use the Unix launcher from the full source kit. An installed package exposes `genesis` instead.

## Which build to use

| Capability | Node ES module | Browser ES module | Native binary | Mixed build |
|---|---|---|---|---|
| Typed data, tests and contracts | Yes | Yes | Supported subset | Yes |
| Async work, network requests, dynamic JSON | Yes | Yes | No | In the host |
| HTTP server, files, SQLite | Yes | No | Synchronous files | In a Node host |
| DOM and UI events | No | Yes | No | In a browser host |
| Binary buffers and 32-bit operations | Yes | Yes | Yes | Both sides |
| External JavaScript modules | Yes | Global bindings | No | In the host |
| Selected WebAssembly functions | With `--wasm` | With `--wasm` | Separate native target | Yes |
| Runtime requirements | Node 24 | Recent browser | System libraries | Node 24 or a WebAssembly-capable browser |

This prototype does not promise every facility or performance characteristic of Python, Rust, C++ or TypeScript. In particular there is no built-in ownership checker, inline assembly, native C ABI, arbitrary precision integer type, preemptive task scheduler or independent native database stack. A host module can wrap existing libraries, coordinate workers or run an installed tool. That dependency remains part of the application.

## Compile one or more functions to WebAssembly

The development environment uses Rust 1.88.0 and Node 24.22.3 on Linux x86-64. With rustup, run `rustup target add wasm32-unknown-unknown` for your active toolchain. Set RUSTC if rustc is outside PATH. The distribution includes precompiled Pulse modules. Running them needs no compiler.

```sh
./genesis build applications/traffic --wasm analyze -o out/report.mjs
node out/report.mjs applications/traffic/requests.tsv
./genesis test applications/traffic --wasm analyze
./genesis verify applications/traffic --wasm analyze
./genesis run applications/traffic --wasm analyze -- applications/traffic/requests.tsv
./genesis build applications/pulse/ui.gen --browser --wasm measure -o out/ui.mjs
```

Use a comma-separated list of unambiguous names, such as `--wasm checksum,bigEndian`. The compiler follows all static dependencies of the chosen functions. Their implementations must be pure, synchronous and compilable by the [native backend](native.md). Selected entry signatures must be concrete. Some generic helpers and function parameters work inside a kernel. Effects, promises, functions, opaque handles and dynamic Any values cannot cross the WebAssembly interface. The rest of the program retains normal JavaScript semantics, including async, host bindings, dynamic JSON and testing.

An optimized Rust build creates one WebAssembly module without host imports. The generated ES module embeds that bytecode, so there is no separate fetch or runtime installation. Imported and internal Genesis calls use the compiled functions. The host retains the original declarations in the ES text. The generated interface copies data across a binary buffer. It supports safe integers, floats, booleans, UTF-16 strings, byte buffers, lists, dictionaries, records, enums, options and results. Strings preserve lone surrogate units. The transfer uses little-endian numbers, type-directed fields and variant indexes. The instance is discarded on a trap. Failed calls are never retried automatically. See `runtime/wasm.ts` and `native/wasm.rs` in the full source.

For small functions, data transfer, startup or compilation can outweigh the speedup. Keep hot loops inside a function and pass complete batches. The synchronous boundary blocks its caller. This browser target expects a content security policy allowing WebAssembly compilation.

## Use existing libraries

```genesis
extern fn compress(raw:Bytes) -> Bytes from "node:zlib" "gzipSync"
extern fn expand(raw:Bytes) -> Bytes from "node:zlib" "gunzipSync"
@main!io,host{
  let raw=utf8("Genesis")
  print(fromUtf8(expand(compress(raw))).value)
}
```

An `extern fn` declares a module, a named export or dotted method path, positional argument types and a result type. Name the default export `"default"`. `extern async fn` awaits a promise before checking its resolved value. External declarations implicitly require `effects(host)`. The source signature is checked on calls. Runtime checks cover concrete primitives, byte arrays, lists, dictionaries, records and tagged values. Typed lists, bytes and records are copied. `Any` deliberately passes opaque data and object identity through. Callback values are checked only for callability. A library can mutate a handle, throw exceptions or perform arbitrary effects. The compiler cannot verify that an external implementation satisfies its declaration. Run only trusted code.

- Node supports standard `node:` modules, relative files and installed packages. During `run` and `test`, relative paths resolve from the declaring file, and the package resolver uses Node's createRequire. Built ES modules resolve dependencies from their output location using ES imports. Place auxiliary modules and installed packages accordingly. Use a short local adapter for export maps that distinguish import and require, overloaded APIs or constructors.
- Both targets can use `from "global" "Math.hypot"` to bind a method of globalThis. Only global bindings are available to browser modules. The isolated playground rejects host effects.
- [The interoperability example](../applications/interop/main.gen) calls zlib in-process and Python through Node's execFileSync with a separate argument list. It requires Python 3. The external process has a startup cost. No shell is used.

## Build cache

```sh
./genesis build applications/traffic --native --cache .genesis-cache -o out/traffic --json
./genesis build applications/traffic --native --cache .genesis-cache -o out/traffic --json
```

The first invocation reports `miss` and the next reports `hit`. The key covers emitted Rust including the runtime, compile flags, rustc version and command, platform and architecture. Host-only edits outside the selected dependency graph can reuse the WebAssembly artifact. The frontend still checks the program and tests always run. Checksums catch accidental corruption. Use a private cache directory you own. A matching checksum does not authenticate a cache controlled by another party. Cache entries persist until the directory is cleared. Choose a fresh directory when changing system linkers or compiler environment settings outside the key.

