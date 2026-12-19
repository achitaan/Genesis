# Genesis 0.6 proof and execution measurements

We used identical source files with the archived 0.5 compiler and the 0.6 preview. Each of the three loop programs benefits from a new rule for reducing a sum to arithmetic. The fourth program implements the same pairing count directly to measure what happens when the programmer has already removed the loop.

## Execution

Median milliseconds from launching a fresh process to collecting its answer, including stdin, parsing, formatting and process startup. Lower times are better. Speedup divides the 0.5 median by the 0.6 median.

| Program | Node 0.5 | Node 0.6 | Speedup | Native 0.5 | Native 0.6 | Speedup |
|---|---:|---:|---:|---:|---:|---:|
| [Fixed rate](../../applications/meter/main.gen) | 649.21 | 55.15 | 11.77× | 2.51 | 2.61 | 0.96× |
| [Tiered rate](../../applications/tiered/main.gen) | 676.77 | 49.68 | 13.62× | 2.83 | 2.43 | 1.16× |
| [Pairings loop](../../applications/pairs/main.gen) | 709.39 | 51.36 | 13.81× | 8.51 | 2.59 | 3.28× |
| [Direct formula](formula.gen) | 53.76 | 51.26 | 1.05× | 2.30 | 2.39 | 0.96× |

The pairing loop reached roughly the same Node process time as the direct formula. Most of the improvement comes from eliminating the loop and the JavaScript range allocation. Native billing and the direct formula took about 2–3 ms in both versions. Startup and host noise are substantial at that scale. The fixed-rate program and control were slightly slower in native mode.

## Cost of checking

Median milliseconds including CLI startup. A 0.5 check validates types and contract syntax. A 0.6 check also runs the mandatory proofs. Native builds include checking and Rust compilation.

| Program | Check 0.5 | Check 0.6 | Native build 0.5 | Native build 0.6 |
|---|---:|---:|---:|---:|
| Fixed rate | 87.73 | 91.95 | 673.90 | 660.74 |
| Tiered rate | 88.36 | 99.49 | 634.59 | 651.11 |
| Pairings loop | 83.67 | 92.25 | 639.05 | 652.31 |
| Direct formula | 87.93 | 96.20 | 620.70 | 629.72 |

Cold checks took 4.23–11.13 ms longer across these programs. Compilation and execution are separate measurements. No new model generation-speed study was conducted for this preview.

## Method and limits

- Node v24.22.3 and rustc 1.88.0 on one cloud machine. [Raw observations](results.json) include source hashes, tool versions and input values.
- Nine cold checks and executions per program, version and runtime. Three fresh native builds per program and version. Compiler order alternates across rounds. Each version has distinct output paths. The runner enables no build cache.
- Eight edge inputs are checked for each runtime and compiler, including malformed text, negative numbers and the maximum safe integer. The three timed inputs repeat three times each. Every output must exactly match an independent Python calculation.
- This is an engineering test of targeted optimizations. The programs are small and selected for the rules under study. These results cannot establish overall superiority to another language. The previous Python and Rust comparisons concern older compilers.
- [Compatibility results](compatibility.txt) list all 99 tests from 0.5, run unchanged against this preview. 37 passed and 62 failed. Failures include unsupported language features, unsafe programs now rejected during compilation, old diagnostic expectations and tests for the retired prover. Run `npm run test:compat` for the detailed output. The preview suite runs separately with `npm test`.

## Reproduction

From the source kit root with Python 3, Node 24 and rustc available on PATH, inspect the saved medians or generate a new report in a temporary directory.

```sh
python3 -B performance/v06/bench.py
work=$(mktemp -d)
tar -xzf performance/v05/final.tgz -C "$work"
python3 -B performance/v06/bench.py "$work" "$work/new-results.json"
```

`python3 -B performance/verify.py` also checks the archived studies, including the frozen 0.5 compiler against its original manifest. The archive is used solely as a benchmark baseline.
