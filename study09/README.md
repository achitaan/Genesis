# Genesis 0.9 measurements

Genesis submitted three working programs in **10.20 seconds on average**, compared with **11.51 seconds** for Python. It ran faster than Rust on seven of ten workloads in both measurement passes. The two smaller queue and traffic cases consistently favored Rust. A separate multi-module invoice service favored Genesis in both passes.

## Generation

Six fresh GPT-6.3 Astra agents at medium reasoning effort each received one [shared brief](tasks.txt) and a language-specific interface description for [Genesis](genesis.txt) or [Python](python.txt). Each wrote three files in one tool call without tests, repairs or inspection of other submissions. The same three tasks were repeated across A, B and C. They covered a stateful queue, invoice validation, and an HTTP handler with SQLite reads and writes. The harness supplied transport for Python. Genesis used its native HTTP entry point.

| Three-file batch | Genesis | Python |
|---|---:|---:|
| A | 10.019 s | 12.013 s |
| B | 10.993 s | 11.625 s |
| C | 9.591 s | 10.899 s |
| Mean | 10.201 s | 11.512 s |

Genesis took **11.4% less time** by this measure. The clock runs from the [brief reader](start.py) timestamp to the last file modification. It includes model and tool latency. It excludes agent setup, compilation, proofs and test execution. The [frozen observations](events.json) include content hashes. The [validation harness](generation.py) ran ten cases per submission. All 18 submissions passed all [180 checks](generation.json), including database contents. Genesis submissions also passed mandatory compilation checks.

The trials ran on a shared machine and agents could overlap. These are three repetitions of one task set, with some identical answers. Primer lengths, standard libraries and HTTP interfaces differ. This small comparison cannot establish a general generation advantage or equal monetary cost. It does not isolate tokens per second. The study uses different tasks than 0.8, so the change in generation ranking cannot be attributed to inference alone.

## Execution

The table gives medians in **milliseconds**. Each cell represents 12 checked samples per language in each run. The two values are [run one](results.json) and [run two](repeat.json). Each comparison alternated execution order. The harness verifies decoded JSON or exact text, with references computed separately in Python. Short timings are sensitive to scheduling, process startup and filesystem caching.

| Workload | Genesis 1 / 2 | Rust 1 / 2 | Faster in both |
|---|---:|---:|---|
| 20,000 invoices | 4.749 / 4.841 | 4.820 / 5.416 | Genesis |
| 100,000 invoices | 13.460 / 14.501 | 17.609 / 17.125 | Genesis |
| 50,000 queue readings | 3.459 / 3.454 | 3.447 / 3.026 | Rust |
| 250,000 queue readings | 6.722 / 7.002 | 7.589 / 7.874 | Genesis |
| 20,000 traffic rows | 6.898 / 6.464 | 5.913 / 5.883 | Rust |
| 80,000 traffic rows | 17.292 / 16.163 | 18.735 / 18.612 | Genesis |
| SQLite GET, 100 initial tickets | 0.509 / 0.463 | 0.642 / 0.548 | Genesis |
| SQLite POST, 100 initial tickets | 2.412 / 2.888 | 2.497 / 2.985 | Genesis |
| SQLite GET, 2,500 initial tickets | 1.226 / 1.439 | 1.342 / 1.399 | Mixed |
| SQLite POST, 2,500 initial tickets | 2.494 / 2.443 | 2.580 / 2.889 | Genesis |

The [execution harness](bench.py) uses wave A for both filters and the ticket service, and the shipped [traffic application](../applications/traffic/main.gen). The [Rust filters](filters.rs), [traffic comparator](traffic.rs) and [ticket server](tickets.rs) are hand-written baselines. They cover the measured inputs. In particular the Rust traffic tool uses the default budget and printable ASCII fixture domain. These are implementation comparisons. Different data structures and serialization strategies matter.

- The CLI runs start a new process each time and include I/O and formatting. The seeded [traffic fixtures](traffic.py) span 80 routes, malformed lines, latency percentiles and error budgets. Inputs are synthetic. Neither compilation nor fixture generation is timed.
- HTTP tests use single-threaded loopback servers, fresh TCP connections, separate databases and the same SQLite library. Each timed POST adds a ticket. The following GET reads all tickets. Genesis builds JSON in its runtime. Rust uses SQLite JSON functions over a primary-key ordered query. Request times include response transfer and exclude client-side JSON decoding. Correctness and durable database state are checked separately. The Rust server is a bounded fixture driver.
- Earlier [pilot](pilot.json) and [interim](interim.json) measurements are retained. The pilot informed runtime changes, including temporary trimming and JSON encoding. The final runs also use an improved Rust query that avoids an unnecessary sort. These workloads guided optimization and are not a blinded holdout. Wins count median direction, regardless of noise. There is no claim of statistical significance.

## Combined workflow

The [import service](warehouse/main.gen) uses three Genesis modules. It parses each upload, applies a [verified amount calculation](warehouse/amount.gen), computes [four totals](warehouse/report.gen), saves a summary and serves ordered history. The Rust service reuses its filter and SQLite modules. The [driver](workflow.py) submits 30,001 lines per request including invalid and blank rows. It verifies the POST payload and history after every write and checks all records again after restarting both servers. Only the POST is timed, including the upload, processing, SQLite commit and HTTP response.

| 12 uploads per language | Genesis | Rust | Genesis elapsed time |
|---|---:|---:|---:|
| [First pass](workflow.json) | 8.256 ms | 9.200 ms | 10.3% lower |
| [Second pass](workflow-repeat.json) | 5.629 ms | 6.997 ms | 19.6% lower |

Variation between passes is substantial. This is a small integrated service with a healthy database, single writer and precreated schema. It does not measure production concurrency, remote network latency or large repository maintenance.

## Peak memory and version comparison

A separate [paired replay](memory.py) used identical 80,000-row traffic files with 0.8's original [application](baseline/traffic.gen), the current port and Rust. The [small supervisor](measure.c) uses wait4 to collect each process's peak resident set. All six language orders were run twice. Output goes to a file here, unlike the pipe used in the main timing table.

| Median of 12 runs | Elapsed | Peak resident memory |
|---|---:|---:|
| Genesis 0.8 | 61.41 ms | 27,512 KiB |
| Genesis 0.9 | 18.30 ms | 7,774 KiB |
| Rust | 20.67 ms | 4,294 KiB |

[Raw samples](memory.json) show a 3.36× speedup and 71.7% lower peak memory for Genesis relative to 0.8. The Rust tool still uses less memory. The comparison includes a source change to use the checked decimal conversion, compiler changes and native runtime changes.

## Reproduction

Measured on shared Debian 13 x86-64, Intel Xeon Platinum 8573C, LLVM 19.1.7 default O3, GCC 14.2, Z3 4.13.3, SQLite 3.46.1, Rust 1.88.0 edition 2021 with -O and Python 3.12.14. From the project root, run the following with a fresh output directory. Reporting recorded results needs Python only. Fresh tests use the compiler, rustc, local loopback sockets and SQLite with JSON support.

```sh
make -C v09
python3 -B study09/bench.py
python3 -B study09/memory.py
python3 -B study09/workflow.py
out=$(mktemp -d)
python3 -B study09/generation.py "$out/generation.json"
python3 -B study09/bench.py "$out/runs.json"
python3 -B study09/workflow.py "$out/workflow.json"
```

The generation command checks existing submissions against new executions. It does not spawn agents or regenerate timestamps. The optional fresh memory comparison requires the full Git checkout with both compilers built. Run `make -C v08`, then `python3 -B study09/memory.py "$out/memory.json"`. The 0.9 release kit includes the recorded comparison.
