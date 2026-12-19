# Genesis 1.0 measurements

Genesis took **33.6% less elapsed time** to generate the three-file batch than Python. Against the original Rust implementations, Genesis had lower median elapsed time and lower median peak resident memory in **10 of 10 cases in both passes**. The four service cases changed substantially when Rust also reused its database connection. The largest project scan favored Genesis on both metrics. The Debian package report used less memory in Rust.

These are measurements of specific implementations on one shared Linux machine. The ten cases come from four programs, and the generation tasks repeat the same specifications. They cannot establish that a language will always be faster, cheaper or more correct.

## Generation and correctness

Six fresh GPT-6.3 Astra agents at medium effort wrote a queue reduction, an invoice validator and a SQLite ticket handler. Each agent received [the same tasks](fresh/tasks.txt) with a [Genesis](fresh/genesis.txt) or [Python](fresh/python.txt) interface guide. The instruction was to read the brief first, then submit all files with one shell call and stop, without tests or repairs. Genesis had a longer, example-rich primer. Python used its standard library with an in-process HTTP adapter. Genesis ran a compiled loopback server.

| Three-file batch | Genesis | Python |
|---|---:|---:|
| A | 7.440 s | 11.421 s |
| B | 8.225 s | 11.490 s |
| C | 7.341 s | 11.737 s |
| Arithmetic mean | 7.669 s | 11.549 s |

All 18 submissions passed ten cases apiece, including persisted ticket contents. The Genesis compiler checked each submission. [Raw times and hashes](fresh/events.json) and [per-program results](fresh/verified.json) are included. The clock starts when [the reader](fresh/start.py) writes the start timestamp after printing the brief and ends at the latest submission mtime. It includes model and tool latency and excludes agent creation, compilation, proofs and testing. Trials could overlap. Some submissions are identical. There are three repetitions per language and no direct token-throughput or monetary-cost estimate. The archived 0.9 experiment on these specifications averaged 10.201 s for Genesis and 11.512 s for Python. The primer and compiler changed together.

## Original ten workloads

Both tables give run one / run two. Each number is a median over 12 samples per implementation. Runs alternate launch order. A reduction percentage is one minus the geometric mean of the ten ratios of medians, giving every case equal weight. Short timings are particularly sensitive to scheduling. All program outputs were checked independently.

### Elapsed time

| Workload | Genesis ms | Rust ms | Lower in both |
|---|---:|---:|---|
| invoices-20000 | 3.446 / 3.971 | 4.559 / 4.950 | Genesis |
| invoices-100000 | 10.682 / 11.401 | 16.018 / 17.123 | Genesis |
| load-50000 | 3.157 / 2.549 | 3.717 / 3.111 | Genesis |
| load-250000 | 6.593 / 5.490 | 7.581 / 7.885 | Genesis |
| traffic-20000 | 5.048 / 4.670 | 6.242 / 5.829 | Genesis |
| traffic-80000 | 12.263 / 11.768 | 17.807 / 17.766 | Genesis |
| http-get-100 | 0.305 / 0.306 | 0.391 / 0.548 | Genesis |
| http-post-100 | 0.952 / 0.866 | 2.172 / 2.543 | Genesis |
| http-get-2500 | 1.106 / 0.957 | 1.255 / 1.195 | Genesis |
| http-post-2500 | 1.160 / 1.004 | 2.141 / 2.374 | Genesis |

The geometric mean reductions were **28.7% and 36.7%**. [First pass](results.json) · [Repeat](repeat.json) · [Timing code](bench.py)

Cold CLI process times include startup, input and output. Service requests include a new loopback HTTP connection to an already running sequential server. GET and POST alternate after warmup. The harness checks JSON, status and final database contents. Build and fixture preparation are outside timed regions. The [invoice and queue filters](a/genesis) use frozen 0.9 wave A source, separate from the generation experiment. The [traffic report](../applications/traffic/main.gen) is the shipping app. Rust uses the original [filters](filters.rs), [traffic report](traffic.rs) and [ticket service](tickets.rs) with rustc 1.88.0 -O. Rust reads the CLI files or stdin into memory. Genesis streams eligible rows and scans numeric tokens in batches. Different algorithms and linked libraries affect both time and memory.

### Peak resident memory

| Workload | Genesis KiB | Rust KiB | Lower in both |
|---|---:|---:|---|
| invoices-20000 | 772 / 772 | 1576 / 1576 | Genesis |
| invoices-100000 | 772 / 772 | 3370 / 3372 | Genesis |
| load-50000 | 900 / 900 | 1196 / 1196 | Genesis |
| load-250000 | 1412 / 1412 | 1832 / 1828 | Genesis |
| traffic-20000 | 1540 / 1540 | 1838 / 1850 | Genesis |
| traffic-80000 | 2564 / 2564 | 4268 / 4286 | Genesis |
| http-get-100 | 1948 / 1948 | 2320 / 2290 | Genesis |
| http-post-100 | 1920 / 1920 | 2320 / 2320 | Genesis |
| http-get-2500 | 2076 / 2076 | 2576 / 2484 | Genesis |
| http-post-2500 | 1920 / 1920 | 2322 / 2320 | Genesis |

The geometric mean reductions were **34.2% and 33.9%**. [First pass](peak.json) · [Repeat](peak-repeat.json) · [Memory harness](peak.py)

A [small C supervisor](peak.c) uses Linux wait4 to collect each child's peak RSS in KiB without inheriting a large Python parent's watermark. These are separate measurements from latency. Each HTTP sample starts a fresh server, runs 12 checked requests of one method and terminates the server. The result is a process high-water mark. It includes resident shared pages and excludes the client, compiler, filesystem cache outside process mappings and other system costs. It cannot measure allocation count or total system memory.

### Matching the SQLite configuration

The original Rust service opens and closes SQLite on every request. Genesis retains a file connection and requests WAL with synchronous FULL. The original database uses rollback journaling. [This control](control.py) gives both programs WAL databases and one reusable connection per server. SQL and JSON encoders remain different. The control ran before the last changes to line scanning and traffic contracts, which do not affect this handler. [Pass one](control.json) · [Pass two](control-repeat.json)

| Workload | Genesis ms | Rust ms | Lower in both |
|---|---:|---:|---|
| http-get-100 | 0.262 / 0.290 | 0.272 / 0.307 | Genesis |
| http-post-100 | 0.792 / 0.900 | 0.961 / 0.988 | Genesis |
| http-get-2500 | 0.904 / 1.141 | 0.958 / 1.034 | Split |
| http-post-2500 | 1.037 / 1.060 | 0.954 / 1.082 | Split |

Genesis led three of four HTTP timings in each pass and all four memory cases. The 2,500-row comparisons changed winner between passes. The geometric mean elapsed-time advantage fell to 5.0% and 1.8%. Much of the original service lead depends on connection management and journaling.

## Larger workloads

Two additional multi-module programs processed real local installations. Both native executables were compared against separate Python calculations. Six alternating runs per language and metric followed an untimed validation. The [harness](large.py) records counts, digests and all samples in [large.json](large.json). Data preparation was excluded. The host files are not redistributed.

| Input | Records or lines | Genesis ms | Rust ms | Genesis KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|
| 1,441 Debian manifests | 207,972 | 29.11 | 36.09 | 2,324 | 1,344 |
| 611 Python standard library files | 298,871 | 29.16 | 38.90 | 776 | 1,068 |
| 18,439 installed Python files | 3,861,164 | 343.19 | 513.33 | 904 | 1,194 |

The [manifest audit](projects/packages/main.gen) counts path patterns by package from a prepared 15.7 MB TSV file. Genesis retains collected values in multiple tables while Rust stores three counters per owner. The [source audit](projects/source/main.gen) opens the original files and counts nonblank lines, comment and import prefixes, wide lines, TODO or FIXME markers and maximum width in bytes. It performs lexical analysis and does not build the audited projects. The largest input contained 138,139,943 bytes. Before reclaiming per-file summaries and streaming the outer file list, the [initial scan](large-before.json) used 4,992 KiB. Earlier ten-case passes before the final reader and traffic changes are in [prior](prior/).

A separate [HTTP invoice import](warehouse/main.gen) validates and stores batches of 30,001 rows. The [test](workflow.py) checks history after each upload and across a restart. Median [POST latency](workflow.json) over 12 uploads was 3.64 ms in Genesis and 6.91 ms in the original Rust configuration.

## Verification evidence

The [validation log](../v10/validation.txt) covers 19 apps, 88 declarations, 2,322 proof obligations, 25 embedded tests and 54 invalid programs. The [instrumented runtime](../v10/sanitizers.txt) also passed the regression and app suites under AddressSanitizer and UndefinedBehaviorSanitizer. The compiler checks unused functions, tests and imports before emission. Verification counts include repeated checks during inference. They measure verifier activity, not distinct correctness properties.

- [Twelve arithmetic rules](contracts.py) each have a control and a deliberately incorrect implementation. Genesis had a result contract over every integer from 0 through 100,000. All controls compiled and all mutants failed at the postcondition without an executable. Python byte compilation, strict TypeScript, Rust and C++20 compiled the corresponding arithmetic with runtime comparisons. Each baseline observed errors in all 12 mutants during exhaustive evaluation. See [the mismatch counts](contracts.json). These are ordinary toolchains without additional proof systems. This tests whether the compiler requires semantic verification by default. It does not compare dedicated verifiers.
- [Fifteen changes to eight applications](mutations.py) exercise pricing, transfers, loops, indexing, list transformations and HTTP status boundaries. Initially the compiler [allowed one change](before-status.json) that excluded status 500. The traffic program lacked a contract for that classification. After adding one, the compiler [blocked all 15](mutations.json). This is a regression suite shaped by a discovered gap. It is not a blind estimate of future bug detection.
- The verifier proves modeled obligations under declared assumptions. Incorrect specifications, unconstrained external behavior, runtime bugs and resource exhaustion remain possible. The program still needs independent tests.

## Reproduce

The measurements used Debian 13 x86-64, Intel Xeon Platinum 8573C, GCC 14, LLVM 19, Rust 1.88.0, Python 3.12, Node 24 and TypeScript 5.9. Use the Linux dependencies in the [quick start](../README.md), rustc on PATH, Node and tsc. The large study requires matching local paths under /usr/lib and /var/lib/dpkg. Results on other installations will vary. The scripts use assertions and require unique output paths.

```sh
make -C v10
python3 -B study10/report.py
python3 -B study10/validate.py
python3 -B study10/contracts.py
python3 -B study10/mutations.py
d=$(mktemp -d)
for pass in 1 2; do
  python3 -B study10/bench.py "$d/time-$pass.json"
  python3 -B study10/peak.py "$d/rss-$pass.json"
  python3 -B study10/control.py "$d/control-$pass.json"
done
python3 -B study10/workflow.py "$d/workflow.json"
python3 -B study10/large.py "$d/large.json"
```

The report checks archived data. Validation replays submitted programs. A fresh generation experiment requires fresh agents, separate empty output folders and the same prompts and clock protocol.
