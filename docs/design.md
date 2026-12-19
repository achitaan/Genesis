> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Genesis 0.5 language and implementation

## Programming model

The [compact notation](compact.md) and full notation share a syntax tree. A file contains relative imports, records, tagged unions, functions and executable tests. Import order is depth-first, with one global declaration namespace. A duplicate name or import cycle fails compilation. Give files distinct stems to keep qualified identifiers unambiguous. The optional project manifest records a local entry point and validates local dependencies. Actual source inclusion always uses relative imports. The compiler performs no network resolution.

Public signatures have explicit types. Local types are inferred from initializers. Lambda parameters can omit their type when an enclosing call provides a concrete callback type or a local has a function type annotation. Inference can resolve a callback from a later argument. Otherwise supply explicit parameter types. Compound assignment operators `+=`, `-=`, `*=`, `/=`, `%=` apply to mutable local names. Functions may take type parameters, e.g. `fn id<T>(x: T) -> T { x }`. A closure has type `Fn<Input,Output>` where the final parameter is the return type. Unify generic parameters from arguments at a direct call. For an empty collection use an explicit binding type. The internal bottom type represents empty containers and absent variant payloads. Float accepts Int inputs. `Any` is an unchecked escape for dynamically shaped JSON and database results. Validate external data in application code.

Records have named fields. A custom enum may give each variant zero or one payload, which can be a record. Construct with a bare variant name or a call. A match expression needs all variants or a final `_` pattern. A binding extracts the payload inside the arm. `Option` and `Result` support checked access, which throws when the tag is wrong. Use match for exhaustive error handling.

Bindings declared with `let`, parameters and loop variables cannot be reassigned. A `var` permits rebinding and indexed list updates, which preserve the previous list value. The [optimizer](optimizer.md) can reuse storage when the prior value cannot be observed. Use explicit return or a final expression in a non-Unit function. If both branches of a terminal conditional produce a value, they determine the result. Use semicolons to disambiguate adjacent expressions. Strings use JSON escaping. Comments use // or /* ... */. Identifiers use ASCII letters, digits and underscore and cannot start with digits.

Integer arithmetic checks JavaScript's safe range. Signed division truncates toward zero. Index reads reject negative and out-of-range indexes. String indexing and slicing use UTF-16 offsets. A for loop uses the JavaScript iterator, which iterates code points for strings. Equality compares plain data recursively. Avoid comparing functions and promises. Float expressions follow JavaScript arithmetic.

## Architecture and editing

A handwritten lexer preserves source offsets and comments. A recursive descent parser with operator precedence constructs the syntax tree. The checker resolves references, instantiates generic signatures, checks expression types, tracks effects and records a graph of declarations as it lowers to JavaScript. Each compiled file exports the functions from its import closure and includes a copy of the runtime. Naming a function `then` is reserved to avoid promise assimilation during dynamic import.

Use `genesis inspect file.gen name --json` to obtain the declaration, inferred expression types, resolved references, direct dependencies, effects and hash. Offset intervals are zero-based half-open JavaScript string indices, and lines and columns start at one. Symbol identity uses file stem and declaration name. Edits change the content digest. Renaming changes the symbol ID. `context` returns neighboring interfaces. For smaller prompts, `focus` returns the target source, dependency signatures and caller IDs.

The compiler reuses syntax trees keyed by absolute path and SHA-256 in a bounded process-local cache. It rechecks the full reachable graph for a patch. Test selection can restrict validation during development. Patch commits always run the full embedded suite. See [the tool protocol](cli.md) for transaction guarantees.

## What the checks establish

- Type, scope, direct effect use and match coverage are checked before code emission. This is a small experimental checker. Higher-order functions do not carry effect rows in their types. Dynamic values and calls from JavaScript can bypass type assumptions.
- Calls evaluate preconditions before the body and postconditions on each successful return. A failure throws. Contracts should be pure. They can be incomplete, incorrect or nonterminating. Verification checks up to 128 deterministic input tuples for eligible functions with primitive parameters. A sample is evidence only for the tested inputs.
- `async fn f() -> Int` produces a Promise<Int> at a call site. Await it or use `await all(tasks)` for ordered group completion including failure. Promises stored in variables can still be abandoned. There is no task cancellation or lifetime proof.
- Native tools, the host filesystem, SQLite, DOM and network access remain subject to host permissions. The compiler does not provide a security sandbox. Run only trusted projects, including during patch validation.
- The default targets are Node 24 and modern browsers. The [native backend](native.md) compiles a synchronous subset through Rust. A [mixed target](targets.md) embeds selected functions as WebAssembly inside a host ES module.
