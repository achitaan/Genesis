# Genesis 0.6

**A programming language for coding agents with proofs built into the compiler.**

Genesis checks the program before it produces JavaScript, a native executable or WebAssembly. A failed proof, a missing rule or exhausted proof search stops the build. The same check applies to code written by a person, an agent patch and the offline playground.

**Preview status.** This version accepts a smaller language than 0.5. Arithmetic, branching, selected list and text operations, assertions and inductive loops are available. Networking, database access, general host calls, recursion and async code remain outside the proof rules. Use 0.5 for projects that depend on those features. The [compatibility run](performance/v06/compatibility.txt) passed 37 of 99 unchanged tests.

[Proof guide](docs/proofs.md) · [Agent reference](docs/agent.md) · [CLI](docs/cli.md) · [Six examples](applications/README.md) · [Measurements](performance/v06/README.md)

## Try it

Open [Genesis.html](playground/Genesis.html) locally in a modern browser. Choose **Find the counterexample**, fix the function, and rerun it. Choose **Loop speed** and switch **Fold loops** off and on to compare two versions of the same verified calculation.

The source kit includes the compiled CLI. Node 24 or newer is sufficient for the checker, JavaScript target and proof replay.

```sh
./genesis06 check applications/certified
./genesis06 prove applications/samples
./genesis06 test applications/verified
printf '100000' | ./genesis06 run applications/tiered
npm run proof
```

The tiered billing example prints `9900005`. For native output, install Rust with `rustc` on PATH or set `RUSTC`. For mixed WebAssembly builds also install the `wasm32-unknown-unknown` target.

```sh
./genesis06 build applications/pairs --native -o out/pairs
printf '10000000' | ./out/pairs
./genesis06 build applications/tiered --wasm price -o out/tiered.mjs
```

## Specify what success means

```genesis
@inc(x:I)I
  requires x<9007199254740991
  ensures result==x+1
  ensures result>x
{
  x+1
}
```

Remove the precondition and the compiler finds a possible overflow at the largest integer. Change the body to `x` and the postconditions fail. Each caller must also show that its argument meets the precondition.

The compiler checks safety even without an `ensures` clause. To prove a business rule, write it down. A function returning zero can be perfectly safe and still give the wrong answer.

### Loops and proof records

[The transfer example](applications/certified/main.gen) uses two invariants and a decreasing integer to prove termination and the exact result for every allowed input. [The measurements example](applications/samples/main.gen) proves bounds while scanning a list. Genesis can also replace certain proved sums with a constant number of arithmetic operations.

```sh
./genesis06 prove applications/certified -o out/demo.gproof
./genesis06 prove applications/certified --input out/demo.gproof --json
```

Use a fresh output path. Replay reconstructs the obligations from the current project and validates the arithmetic evidence. Genesis uses its own exact integer checker. The [proof guide](docs/proofs.md) explains the trusted code, limits and diagnostics. These are source-level guarantees about specified behavior. Generated machine code and the host runtime remain trusted.

## What got faster

In [four controlled comparisons](performance/v06/README.md), the three loop programs ran **11.8–13.8× faster on Node** than the same source on 0.5. The native pairings calculation fell from 8.51 to 2.59 ms. Native billing results were mixed. The hand-written formula already ran in about 2–3 ms natively on both versions. Mandatory checking raised cold check time by about 4–11 ms on these examples.

## Develop and test

```sh
npm ci
npm test
npm run test:compat
```

`npm test` builds the compiler, runs the 0.6 parser and proof tests and replays six saved projects. Native coverage depends on the installed Rust targets. The separate compatibility command runs the full 0.5 test suite and currently exits with failures. The [offline playground](playground/README.md) has its own browser checks.

For the packaged CLI, install the local `genesis-agent-lang-0.6.0.tgz` with npm and run `genesis` in place of `./genesis`. The source kit also contains the playground, benchmark archives and historical applications.
