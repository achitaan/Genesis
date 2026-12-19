# Genesis 0.8 performance study

**Python won both code-generation rounds. Rust won overall execution in both runs.** Genesis had a small aggregate lead on wide integers. The complete traffic-report application exposed a larger gap in text processing.

## Code generation

Two waves of three GPT-6.3 Astra agents at medium reasoning effort worked from the [same task brief](tasks.txt). Each agent produced four solutions in one language, across inventory movements, outage streaks, cash drawdown and tiered metering. The [Genesis primer](genesis.txt) explains the syntax and induction rules. Python and Rust received short signature instructions. No user training or model retraining was involved.

| Four-file batch, seconds | Genesis | Python | Rust |
|---|---:|---:|---:|
| A | 12.390 | 11.100 | 13.823 |
| B | 13.778 | 11.086 | 13.006 |
| Mean | 13.084 | 11.093 | 13.415 |

Genesis took about 18% longer than Python on average. Time starts when the local [brief reader](start.py) writes the start timestamp and ends at the last submission's modification time. It includes model reasoning, output and tool overhead. It excludes agent setup, subsequent compilation and tests. The agents were instructed to submit once without testing or repair. This measures end-to-end submission time. It cannot isolate decoding throughput, equalize token spend or support a claim about all frontier models.

All 24 submissions passed all 13 cases each, totaling 312 correctness checks per benchmark pass. These include edge cases, seeded random inputs and both large inputs. The harness implements separate reference calculations. The Genesis compiler also discharged its mandatory obligations. Those proofs do not cover every business rule in the task descriptions. The frozen submissions are under [A](a/) and [B](b/). The [captured events](events.json) contain timing data and SHA-256 hashes. Fresh agent generation may yield other programs and times.

## Native execution

For each of eight paired solutions, the [harness](bench.py) ran 12 fresh processes per language per input distribution, alternating language order. It checked every output against the oracle. Timing includes startup, pipe I/O, parsing, computation, formatting and process exit. Compilation is excluded. Each row sums the eight per-program medians for 250,000 readings each. Combined totals sum all 16 medians. Negative differences favor Genesis.

| Experiment | Genesis ms | Rust ms | Genesis time relative to Rust |
|---|---:|---:|---:|
| [First streaming run](results.json), ordinary values | 82.512 | 69.556 | +18.6% |
| First streaming run, wide values | 102.234 | 107.593 | −5.0% |
| **First streaming run, combined** | **184.746** | **177.149** | **+4.3%** |
| [Release repeat](repeat.json), ordinary values | 80.426 | 72.841 | +10.4% |
| Release repeat, wide values | 98.183 | 102.714 | −4.4% |
| **Release repeat, combined** | **178.609** | **175.555** | **+1.7%** |

Ordinary inputs use task-specific ranges from the harness. Wide inputs are uniform over ±100,000,000. On the release repeat Genesis won 5 of 16 individual comparisons. A few larger wins on the wide inputs account for its aggregate lead there. Small differences are sensitive to scheduling on this shared machine.

The [initial LLVM run](initial.json) took 243.549 ms against Rust's 188.947 ms. With buffer growth and decimal parsing changes, the [next run](buffered.json) took 213.964 ms against 172.791 ms. The streaming backend then avoided the intermediate vector for eligible loops, restoring accumulators if parsing fails. The release repeat followed additional string-runtime changes. The submissions and fixtures stayed fixed. These sequential runs informed optimization, so they are not a fresh holdout or an isolated measurement of any one change.

## Whole application

The [shipped traffic CLI](../applications/traffic/main.gen) reads a TSV file, rejects malformed rows, groups requests by route, calculates mean and p95 latency and error budgets, sorts routes by breach count and name, and produces JSON. A separate [Rust baseline](traffic.rs) processes the same printable ASCII data with default budgets. It covers the benchmark inputs and omits the broader CLI interface. This comparison used hand-written application code outside the generation study.

| Synthetic log | Genesis median | Rust median | Genesis / Rust |
|---|---:|---:|---:|
| 20,000 rows | 20.98 ms | 7.07 ms | 2.97× |
| 80,000 rows | 66.08 ms | 20.38 ms | 3.24× |

The [fixture generator](traffic.py) builds an independent expected report for 80 routes, including blanks and malformed lines. The full decoded JSON had to match on all 48 measured runs. Timings use 12 fresh processes per language and size with alternating order. Files were on the same local filesystem without cache eviction. The [initial run](traffic-initial.json) measured 153.75 ms for Genesis at 80,000 rows. Reusing immutable string storage, avoiding redundant trimming and reserving split buffers reduced that to [66.08 ms](traffic.json). Further work should profile temporary collections, copies and dictionary access before drawing conclusions about compiler code quality.

## Reproduce

The host exposed five logical CPUs on an Intel Xeon Platinum 8573C, Debian 13 x86-64, LLVM 19.1.7, Z3 4.13.3, GCC 14.2, Rust 1.88.0 and Python 3.12.14. Genesis used LLVM default O3 and its prebuilt native runtime. Rust used edition 2021 and rustc -O. Build durations in the JSON are single observations, separate from generation and execution.

From the project root, the first benchmark command checks hashes and displays recorded results. The next two run fresh comparisons and require rustc on PATH. Choose new output paths each time.

```sh
make -C v08
python3 -B study08/bench.py
python3 -B study08/bench.py /tmp/analytics-new.json
python3 -B study08/traffic.py /tmp/traffic-new.json
```

Two agent batches per language and a single machine are too few for a general speed claim. The aggregate weights tasks by elapsed time. The server and browser tests measure behavior only. No throughput, production latency or statistically significant speed advantage is claimed.
