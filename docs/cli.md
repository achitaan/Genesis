# Genesis CLI and editing protocol

Genesis 0.6.0 runs on Node.js 24. In a source checkout, use `node dist/cli/main.js` for `genesis` after `npm ci && npm run build`. The installed package supplies the `genesis` executable.

## First project

```sh
genesis new greeting
cd greeting
genesis check
genesis test
genesis run
genesis build -o out/greeting.mjs
node out/greeting.mjs
```

The scaffold prints `Hello, Genesis`. Both `main.gen` and `genesis.json` are created only if absent.

An entry may be a `.gen` file, a directory containing `genesis.json` or `main.gen`, or an explicit manifest path. The default is the current directory. Use `--entry DIR` to distinguish a project path from a symbol name. The working directory stays fixed when you supply a path. Relative paths opened by application code resolve there.

```json
{
  "name": "billing",
  "entry": "src/main.gen",
  "dependencies": {
    "pricing": "src/pricing.gen"
  }
}
```

The optional dependency map checks that the named local files exist under the project root. Import the actual file with `import "./pricing.gen"` in `src/main.gen`. Only reachable imports enter the compiler graph. Paths are relative to the importing file and always include the extension. The dependency map does not alias imports, download packages, or lock versions. Use source control to pin the whole tree. A direct `.gen` entry bypasses the manifest and uses its containing directory as the editing root.

## Commands

| Operation | Usage |
|---|---|
| Check types, effects and proofs across the import graph | `genesis check [ENTRY] [--browser]` |
| Execute a zero-argument main | `genesis run [ENTRY] [-- arg1 arg2]` |
| Compile one self-contained ES module | `genesis build [ENTRY] [-o target.mjs] [--browser]` |
| Return a compact view of the entry module | `genesis compact [ENTRY]` |
| Embed a WebAssembly dependency graph | `genesis build [ENTRY] --wasm NAME[,NAME] [--browser] [-o target.mjs]` |
| Build a standalone executable | `genesis build [ENTRY] --native [-o PROGRAM]` |
| Inspect generated Rust | `genesis build [ENTRY] --emit-rust [-o target.rs]` |
| Compile and invoke once | `genesis run [ENTRY] --native [-- arg1 arg2]` |
| Run embedded tests as a native binary | `genesis test [ENTRY] --native` |
| Run embedded tests | `genesis test [ENTRY] [--affected NAME]` |
| [Inspect or export proofs](proofs.md) | `genesis prove [ENTRY] [-o FILE.gproof]` |
| Replay evidence | `genesis prove [ENTRY] --input FILE.gproof` |
| Run embedded tests and sampled postconditions | `genesis verify [ENTRY]` |
| Format a checked import graph | `genesis fmt [ENTRY] [--check]` |
| List declarations or inspect one | `genesis inspect [ENTRY] [NAME]` |
| Show graph edges or dependencies of one symbol | `genesis deps [ENTRY] [NAME]` |
| Find reverse dependencies | `genesis callers [ENTRY] NAME` |
| Fetch a declaration and adjacent signatures | `genesis context [ENTRY] NAME` |
| Fetch compact input for a function edit | `genesis focus [ENTRY] NAME [--transitive] --json` |
| Check and apply a JSON edit plan | `genesis patch [ENTRY] [--input plan.json] [--dry-run] [--verify] [--prove]` |

Use `--wasm NAME[,NAME]` with build, test, run or verify. Add `--cache PRIVATE_DIR` to native or WebAssembly commands to reuse compiled code. The JSON result includes the cache status. See [mixed builds and host bindings](targets.md).

See [native compilation](native.md) for supported types, entry points and the rustc requirement. Native mode is incompatible with `--browser` and `--affected`.

When a program has no main and defines `solve(s: Str) -> Str`, Node and native execution read stdin once and print the result verbatim. The Node module exports each Genesis function by name and calls `main()` only when run directly. The 0.6 proof rules currently exclude the `args()` builtin. Print output explicitly. A returned value from `main` is ignored. Browser modules have no automatic entry point. Use `import { main } from "./app.mjs"` and call `main()` from a module script.

`fmt --check` reports files with pending changes and exits 1. Plain `fmt` writes the reachable files after checking that formatting preserves the parsed tree. Fix compiler errors before formatting.

### Programmatic usage

Pass `--json` before the argument separator. A successful response contains `ok: true` and the command name. Failures return `ok: false`, diagnostics, and exit status 1. Compiler diagnostics may include a source path, a one-based line and column, a zero-based UTF-16 offset range with exclusive end, a symbol ID, a node, type information, and suggestions.

`run --json` executes in a child process and captures stdout, stderr and status. Plain `run` inherits the terminal and works for long-running services. The test, verification, patch validation and captured run processes have a 30-second default timeout each. Use `--timeout MS` to change it. Captured output is bounded to 8 MiB per stream. Run trusted projects only. Tests and program code execute with the current user's privileges.

### Selecting context

```sh
genesis inspect --json
genesis inspect main.greet --json
genesis callers main.greet --transitive --json
genesis deps main.main --json
genesis context main.greet --json
genesis focus main.greet --json
genesis test --affected main.greet --json
```

Use the qualified ID `<file-stem>.<declaration>`, or an unambiguous short name. A test ID takes the form `main.test:greeting`. The global import namespace requires distinct declaration names. A symbol hash covers its declaration text. Use the project-wide `base` for edits.

Graph queries show direct neighbors by default. `--transitive` follows the entire reachable graph in the requested direction. `context` includes the target source and neighboring interfaces, suppressing neighboring bodies. `test --affected` follows reverse dependency edges to choose embedded tests. This is a convenience for iteration. Run the full suite to validate effects or behavior outside the static graph.

`focus` returns the project `base`, qualified target `id`, exact declaration `source`, a `deps` object mapping dependency IDs to signatures, and a `callers` array of IDs. It omits paths, symbol hashes and caller bodies and signatures. Fetch a caller with another `focus` if its implementation matters. Use `focus --transitive` to include indirect interfaces such as record types referenced only by a callee.

### Verification scope

Every build checks types, safety, call preconditions, loop invariants and declared postconditions. The supported [proof rules](proofs.md) limit which programs compile. `prove` displays the results, exports a new record or replays a saved one. `verify` runs additional tests and bounded samples. In its JSON, `status` describes the compiler proof and `sampleStatus` is `passed`, `failed` or `none`. An eligible property with no valid sample can still fail the sampling stage.

All patches preserve existing contracts and their dependencies. `--prove` includes additional proof information in the response. A typed project with a proof failure remains available to inspection and repair commands.

## Transactional edits

Read the current `base` from a query against the same entry you intend to patch. The SHA-256 digest covers the entry, manifest when used, and every reachable file path and its contents. All operations in one request address that original version.

For a local implementation change, copy `base` and `id` directly from `focus`. This example rewrites the scaffold's greeting, checks the candidate and leaves files unchanged. Omit `--dry-run` to commit it.

```sh
genesis focus main.greet --json |
  node --input-type=module -e '
    import { readFileSync } from "node:fs";
    const { base, id } = JSON.parse(readFileSync(0, "utf8"));
    const source = `"Hello" + ", " + name`;
    console.log(JSON.stringify({ base, edits: [{ op: "body", symbol: id, source }] }));
  ' | genesis patch --verify --dry-run --json
```

The following example renames the scaffold function and all its resolved references in the caller and test.

```sh
node --input-type=module <<'JS'
import {execFileSync} from 'node:child_process';
function invoke(args, input) {
  return JSON.parse(execFileSync('genesis', [...args, '--json'], {
    encoding: 'utf8', input
  }));
}
const {base} = invoke(['inspect', 'main.greet']);
const plan = JSON.stringify({
  base, edits: [{op:'rename', symbol:'main.greet', to:'welcome'}]
});
const preview = invoke(['patch', '--dry-run'], plan);
console.log(preview.changed, preview.affected);
const result = invoke(['patch'], plan);
console.log(result.applied, result.base);
JS
```

Alternatively, use `genesis patch --input plan.json --dry-run --json`. The request is an object with a `base` string and a nonempty `edits` array. Each edit has one of these shapes.

```json
[
  {"op":"body","symbol":"lib.cube","source":"n * n * n"},
  {"op":"replace","symbol":"lib.twice","source":"fn twice(n: Int) -> Int requires n>=-1000 && n<=1000 { n + n }"},
  {"op":"rename","symbol":"main.greet","to":"welcome"},
  {"op":"add","file":"lib.gen","source":"fn square(n: Int) -> Int requires n>=-1000 && n<=1000 { n * n }"},
  {"op":"remove","symbol":"lib.obsolete"}
]
```

- Body accepts only the statements or final expression inside a function. Omit the outer braces. The compiler locates both braces from the parsed function and preserves the signature, effects and contracts byte for byte. Body edits replace all comments inside the old body. The CLI rejects attempts to insert another top-level declaration or change the function boundary.
- Replace keeps the declaration kind and name. Add takes one complete declaration, defaults to the entry file, and accepts an existing project-relative file in the import graph. Imports cannot be edited with these operations.
- Rename applies to functions and follows the compiler's references. Comments, literals and unrelated bindings are preserved. The CLI rejects a rename that changes the function's reference count.
- Overlapping changes are rejected. To replace a declaration that calls a function being renamed, use two successive transactions and the new base.
- Candidate source stays in memory while the project is rechecked and all embedded tests run. Unchanged files reuse parsed trees within this process. A dry run still executes tests. Avoid side effects in tests as external writes cannot be rolled back.
- Add `--verify` to run generated checks for eligible functions across the entire candidate project. A failing sample, timeout or absence of valid samples for an eligible property prevents the commit. Check the response's `contracts` and `propertyGroups` for coverage. Functions with `sampleStatus` of `none` receive no generated checks.
- A successful response includes changed symbol IDs, affected IDs, previous and proposed project hashes, test results and `applied`. Preview leaves `base` unchanged and returns the candidate digest as `nextBase`. A stale request fails with `E_STALE`. Inspect again and recompute the plan instead of reusing a stale request.
- A writer acquires `.genesis-edit.lock`, stages files beside the originals and rereads the project before committing. Each rename is atomic per file. A commit error triggers restoration of previously replaced sources. This does not provide crash recovery or a simultaneous multi-file snapshot for noncooperating readers. The CLI refuses source edits outside the project root and through a symlink file.
