# Genesis

**A typed programming language for coding agents.** Write compact functions, inspect a symbol’s dependencies as JSON, and test a patch before applying it. Ship the same calculation in a CLI, a web page or a native executable.

`v0.4.0 prototype` · `Node.js 24+` · `Zero npm runtime dependencies`

[Quick start](#quick-start) · [Agent guide](docs/agent.md) · [11 examples](applications/README.md) · [Benchmarks](performance/README.md)

## Quick start

The repository includes the compiled CLI. With Node.js 24 or newer, run these commands from a Unix shell.

```sh
git clone https://github.com/achitaan/Genesis.git
cd Genesis
./genesis run applications/pulse/cli.gen -- 18 23 41 92 310
./genesis test applications/traffic
```

Pulse reports five samples with a median of 41 and a 95th percentile of 310. The traffic analyzer runs three tests. On Windows, substitute `node dist/cli/main.js` for `./genesis`.

## A function, a pipeline and a test

Save this as `squares.gen`.

```genesis
@sumSquares(xs:[I])I{
  n:=0
  for x in xs {n+=x*x}
  n
}
@main!io{print([2,3,4] |> sumSquares)}
test "sum of squares" {assertEq(sumSquares([2,3,4]),29)}
```

```sh
./genesis test squares.gen
./genesis run squares.gen
```

The program prints `29`. In [compact notation](docs/compact.md), `@sumSquares(xs:[I])I` declares a function from a list of integers to an integer. The final expression returns the result. Compact and conventional declarations can share a file.

## Editing with an agent

```sh
./genesis focus applications/pulse measure --json
./genesis patch applications/pulse --input plan.json --dry-run --verify
```

Use the first command to fetch the function and its revision hash. Create `plan.json` with the [editing protocol](docs/cli.md), then preview the change with the second command. Remove `--dry-run` to apply it after verification. Run only trusted projects, since verification executes code.

## Try Pulse

[![Pulse latency explorer with sample distribution and saved runs](applications/pulse/preview.png)](applications/pulse/README.md)

Run the precompiled [Pulse app](applications/pulse/README.md) without Rust or npm dependencies.

```sh
node applications/pulse/server.mjs 8765 pulse.sqlite applications/pulse
```

After starting the app, visit [Pulse on localhost](http://127.0.0.1:8765/). The browser and server use the same compiled Genesis calculation. Drag or paste numbers into the input, then save a summary.

## Choose a target

- `./genesis build applications/binary --native -o out/checksum` builds a standalone executable using rustc. Try `./out/checksum applications/traffic/requests.tsv`.
- `./genesis build applications/traffic -o out/traffic.mjs` uses Node. Run `node out/traffic.mjs applications/traffic/requests.tsv`.
- Add `--wasm analyze` to that build to embed the analysis function as WebAssembly. This requires rustc with the wasm32-unknown-unknown standard library. Add `--cache .genesis-cache` for repeated development builds.
- `./genesis build applications/press --browser -o out/press.mjs` builds a browser module. [Contour Press](applications/press/studio.html) contains a prebuilt UI and can run offline.

Node handles services, storage and external library calls. Browser modules handle the DOM. The standalone native target supports a synchronous subset. The [target matrix](docs/targets.md) covers runtime requirements, restrictions, data transfer and external dependencies.

## Language and tools

- [Compact notation](docs/compact.md) and [agent reference](docs/agent.md)
- [CLI, queries and edits](docs/cli.md)
- [Standard library](docs/library.md)
- [Native compilation](docs/native.md) and [mixed builds](docs/targets.md)
- [Compiler design](docs/design.md) and [collection optimization](docs/optimizer.md)
- [Eleven applications](applications/README.md)

## What we measured

In a [four-task pilot](performance/README.md), GPT-6.3 Astra at medium reasoning generated 48 programs across six conditions. All 48 passed. Compact Genesis used **15.5% fewer source tokens** than conventional Genesis. The prompts also consumed tokens, and this pilot did not establish a cost advantage.

| Four tasks per session | Writing | Cold build | Execution |
| --- | ---: | ---: | ---: |
| Compact Genesis via rustc | 11.24 s | 3.40 s | 47.67 ms |
| Conventional Genesis via rustc | 11.77 s | 3.54 s | 47.75 ms |
| Rust | 10.77 s | 1.87 s | 47.10 ms |

Each row summarizes two sessions. Native times were close on these workloads, while Rust built faster. See the [full results including Python, TypeScript and C++](performance/README.md) for timing definitions and limitations.

## Develop locally

```sh
npm ci
npm test
python3 -B performance/verify.py
```

Use Rust 1.88 or newer for native tests and install the `wasm32-unknown-unknown` target for mixed builds. The Python verifier checks saved evidence offline. See the [playground guide](playground/README.md) for browser development.

To install the CLI in another project, run `npm pack` here and install the resulting tarball there with `npm install /path/to/genesis-agent-lang-0.4.0.tgz`.
