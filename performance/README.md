# Genesis 0.4 engineering measurements

See the [0.6 proof and performance results](v06/README.md) and [0.5 agent study](v05/README.md). This page describes the original 0.4 release. Use commit `d4e5547` for its live replay commands. The 0.5 verifier reads the exact archived compiler for the prior study.

**Compact Genesis used 15.5% fewer source tokens than classic Genesis on four fresh tasks.** Its native execution time totaled 47.67 ms compared with 47.10 ms for Rust. One wave favored Rust and the other favored Genesis. All six conditions passed every task. These runs cannot distinguish the languages on correctness, cost per correct solution or general-purpose performance.

## Fresh agent comparison

Twelve independent GPT-6.3 Astra sessions at medium reasoning produced 48 programs. Two groups each covered both Genesis formats, Rust, C++, TypeScript and Python. Agents read their brief and wrote the four source files without compiling, testing or repairs. [Task definitions](study/tasks.md) · [Protocol](study/PROTOCOL.md) · [Submitted source](submissions/) · [Compiler hashes](compiler.sha256)

Each row reports a four-program session. Numbers are the median of two sessions, which for two observations is their average. Each program needed all 101 small checks and seven correct full-size launches to pass. The run columns sum the median of seven measurements for each task. Each entry in the pass column counts a whole program.

| Source and runtime | Passed | Writing, s | Source tokens | Brief tokens | Cold build, s | Run, ms | Function, ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Compact Genesis, native | 8/8 | 11.24 | 527.5 | 1,073 | 3.40 | 47.67 | 34.13 |
| Classic Genesis, native | 8/8 | 11.77 | 624.5 | 1,071 | 3.54 | 47.75 | 35.06 |
| Rust | 8/8 | 10.77 | 592 | 671 | 1.87 | 47.10 | 34.95 |
| C++ | 8/8 | 13.91 | 718.5 | 669 | 8.24 | 56.26 | 40.92 |
| TypeScript, Node | 8/8 | 10.49 | 558 | 681 | 3.28 | 351.71 | 128.08 |
| Python | 8/8 | 8.68 | 410.5 | 662 | 0.10 | 1,754.41 | 1,578.83 |
| Same compact Genesis, Node | 8/8 | — | — | — | 0.32 | 496.15 | 271.56 |
| Same classic Genesis, Node | 8/8 | — | — | — | 0.35 | 467.32 | 253.04 |

The final two rows use the same files as the first two. Including these additional runs, there were 6,464 successful small checks and 448 successful scale executions. Repeats share inputs. Counting each as an independent task would overstate the evidence.

### Generation

- Compact Genesis took 10.30 and 12.18 seconds to write. Classic Genesis took 11.89 and 11.65 seconds. The order reversed. Python had the shortest writing time and output.
- Source length uses the o200k_base reference encoding through gpt-tokenizer 3.4.0. The Genesis language guide increased input length. Compact Genesis used about 1,601 combined visible brief and source tokens compared with 1,696 for classic Genesis, 1,263 for Rust and 1,073 for Python. These estimates omit system prompts, tool arguments and hidden reasoning. They are insufficient for a billing comparison.
- The Linux observer timed first prompt open to final source save. The clock includes thinking, file tools, waiting and scheduling within that interval. It excludes setup and the final agent message. [First trace](study/a.jsonl) · [Second trace](study/b.jsonl) · [Token counts](study/tokens.csv)
- A separate [translation check](compact.csv) converted 66 existing files with `genesis compact`. Total source length dropped from 17,208 to 13,348 tokens, or 22.4%. All 66 produced identical abstract syntax and ES code. All 61 that emitted Rust source also produced identical Rust before and after conversion. This includes whitespace and comment removal. It does not measure model writing time.

### Execution

| Task | Scale | Compact native, ms | Classic native, ms | Rust, ms | C++, ms |
|---|---|---:|---:|---:|---:|
| Threshold runs | 100,000 samples | 5.09 | 5.87 | 4.99 | 8.36 |
| Inventory | 50,000 lines | 8.36 | 9.14 | 6.90 | 11.16 |
| Unsigned digest | 4,000,000 iterations | 13.38 | 11.85 | 12.51 | 11.67 |
| Job selection | 2,000,000 jobs | 20.85 | 20.90 | 22.71 | 25.08 |

Compact Genesis took 53.80 ms against Rust's 47.92 ms in wave A, and 41.53 ms against 46.27 ms in wave B. The 1.2% aggregate difference is smaller than the variation across waves. Inventory took about 21% longer for compact Genesis. The job-selection implementation recovered time. The native backend ran the same compact source about 10.4× faster than Node on these tasks.

Each native executable uses a common Rust wrapper or C++ equivalent with NUL-delimited inputs. Node and Python use JSON. Run time includes launch, transport and the solution. The function timer covers computation and collection of answers. Native Genesis and Rust use rustc 1.88 with edition 2021 and -O. The native comparison measures compiler-generated Rust against independently written Rust. C++ uses g++ 14.2 with -std=c++20 -O2. TypeScript 5.9.3 uses strict mode targeting ES2023. Node is 24.22.3 and Python is 3.12.14. Python's build is a syntax check. All timings come from the same shared Linux x86-64 host.

[Summary](study/summary.csv) · [Both waves](study/sessions.csv) · [All programs](study/programs.csv) · [Raw samples](study/results/)

## Running fast code inside a full application

A supplemental check rebuilt each compact submission with the Node host, then embedded `solve` as WebAssembly. Both paths passed every small case and all five batches of eight repeated large calls per program. The numbers sum the median batch time per call across four programs and average both waves.

| Host and target | Function, ms | Process per call, ms | First CLI build, s | Cached rebuild, s |
|---|---:|---:|---:|---:|
| Node with JavaScript | 219.46 | 255.52 | 0.32 | — |
| Node with WebAssembly | 68.57 | 109.34 | 2.52 | 0.42 |
| Standalone native | — | — | 3.00 | 0.45 |

Embedding WebAssembly cut function time by a factor of 3.20 on these repeated calls, including the data transfer through the generated interface. A mixed app still pays for the host, module instantiation and data exchange. The native row only measures direct CLI builds here. Its separate process timing above used a benchmark harness. The cache measurements use one initial build and three checks of the same source per task, with the median cache hit per task. Cached time includes validation and copying the artifact. [Mixed results](study/mixed.csv) · [Samples](study/mixed.json)

The [Pulse app](../applications/pulse/README.md) exercises a browser and Node server using the same WebAssembly logic, asynchronous requests, host bindings and SQLite persistence. The [browser script](../playground/pulse.mjs) checks live updates, save, rejection, restart and narrow screens. Its interactions are outside the execution table.

## Previous workloads and compatibility

The earlier grid task guided loop optimization. The compiler now proves some arithmetic bounds once per loop, including nonnegative additions to a running minimum, and selects narrower arithmetic for bounded remainders. Unsupported ranges keep checked operations. The paired regression used identical source, 30 small checks per implementation, and 12 rotating batches of six large calls per implementation. Values are median function time per call.

| Task | Genesis 0.3, ms | Genesis 0.4, ms | Rust, ms |
|---|---:|---:|---:|
| Sieve | 9.72 | 9.76 | 14.91 |
| Path grid | 12.11 | 9.54 | 8.10 |
| Sort and rank | 23.70 | 23.37 | 20.65 |
| **Total** | **45.53** | **42.67** | **43.65** |

The grid improved 21.2% and still took about 17.8% longer than Rust. Its signed safe integers differ from the Rust program's 32-bit cells. These regression numbers stay separate from the fresh tasks. All [2,073 legacy examples](regression.json) passed across 27 native programs. The [compiler test log](../release/tests.log) records 89 passing tests with zero skips. [Numeric results](compute/results.csv) · [Raw samples](compute/results.json)

## Verify and reproduce

Use the full source kit on Linux. Validation needs Python 3.12, reads saved evidence and regenerates summary CSVs. To rerun compilers use Node 24, the Rust toolchain and WebAssembly target, g++ and TypeScript. Install the pinned development dependencies with `npm ci`. Benchmark execution runs trusted local programs under your user account. Allow a few minutes. Previous results remain in place.

```sh
python3 -B performance/verify.py
out=$(mktemp -d)
python3 -B performance/study/bench.py "$out/results"
python3 -B performance/study/report.py "$out/results"
python3 -B performance/study/mixed.py "$out/mixed.json"
python3 -B performance/compute/replay.py "$out/compute.json"
python3 -B performance/regression.py "$out/regression.json"
```

For source length verification, install only the optional tokenizer in a temporary prefix.

```sh
export TOKENIZER_DIR=$(mktemp -d)
npm install --prefix "$TOKENIZER_DIR" --ignore-scripts gpt-tokenizer@3.4.0
node performance/study/count.mjs
node performance/compact.mjs
```

Replaying source files does not recreate agent decisions. The original prompts and clock records are included. The two sessions per format do not establish consistent writing-speed gains. The next evaluation needs harder multi-file changes, new untuned workloads, a larger sample and actual cost telemetry. No paper was drafted.

