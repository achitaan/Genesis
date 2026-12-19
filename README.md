# Genesis

**A typed programming language for coding agents.** Write compact functions, inspect a symbol’s dependencies as JSON, and test a patch before applying it. Ship the same calculation in a CLI, a web page or a native executable.

`v0.5.0 prototype` · `Node.js 24+` · `Zero npm runtime dependencies`

[Quick start](#quick-start) · [Agent guide](docs/agent.md) · [12 examples](applications/README.md) · [Lean proofs](docs/proofs.md) · [Benchmarks](performance/v05/README.md)

## Quick start

The repository includes the compiled CLI. With Node.js 24 or newer, run these commands from a Unix shell.

```sh
git clone https://github.com/achitaan/Genesis.git
cd Genesis
./genesis run applications/pulse/cli.gen -- 18 23 41 92 310
./genesis test applications/traffic
```

Pulse reports five samples with a median of 41 and a 95th percentile of 310. The traffic analyzer runs three tests. On Windows, substitute `node dist/cli/main.js` for `./genesis`.

## New in 0.5

**Write a filter in one line.** Save this as `changes.gen`.

```genesis
@=pack(diff(ints(s)))
```

```sh
printf '10 12 7 8' | ./genesis run changes.gen
```

The output is `2 -5 1`. The same source builds as a [standalone executable](docs/native.md), a Node module or a browser export. See the [ten new column and text operations](docs/library.md#numeric-columns-and-words-in-05).

**Prove what a function guarantees.** This function refuses overdrafts and specifies the exact balance after either decision.

```genesis
@debit(balance:I,amount:I)I
  requires balance>=0 && amount>=0
  ensures result>=0 && result<=balance
  ensures amount<=balance => result==balance-amount
  ensures amount>balance => result==balance
{
  if amount>balance {return balance}
  balance-amount
}
```

With [Lean 4.19](docs/proofs.md) installed, run the checked examples and export a standalone proof.

```sh
./genesis prove applications/verified -o out/Verified.lean
lean out/Verified.lean
npm run proof
```

`prove` checks every declared postcondition in the supported pure integer and Boolean fragment, including arithmetic safety. `patch --prove` requires the candidate to pass before editing files. The existing `verify` command runs tests and finite samples. [Scope and trust assumptions](docs/proofs.md#scope-and-trust).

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
- [Twelve applications](applications/README.md)

## What we measured

In [three five-task sessions](performance/v05/README.md) per language, GPT-6.3 Astra Medium wrote all 15 Genesis solutions correctly on the first attempt. Python also passed 15/15. Median writing time was **8.47 s for Genesis and 10.88 s for Python**. Genesis used fewer source tokens and a longer prompt.

| Native comparison | Genesis | Rust |
| --- | ---: | ---: |
| Four tasks solved correctly by both in every session | 50.68 ms | 52.66 ms |
| All five after tuning Genesis and correcting Rust's percentile bug | 51.61 ms | 59.95 ms |
| Cold build in that five-task replay | 3.90 s | 1.71 s |

The first two rows measure process time after compilation. The five-task replay reused workloads that informed the optimizations. Genesis compiles through rustc. These are small engineering trials. [See the full evidence](performance/v05/README.md) for all five languages, failed cases, timing definitions and reproducible commands.

## Develop locally

```sh
npm ci
npm test
python3 -B performance/verify.py
```

Use Rust 1.88 or newer for native tests and install the `wasm32-unknown-unknown` target for mixed builds. The Python verifier checks saved evidence offline. See the [playground guide](playground/README.md) for browser development.

To install the CLI in another project, run `npm pack` here and install the resulting tarball there with `npm install /path/to/genesis-agent-lang-0.5.0.tgz`.
