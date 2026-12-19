# Genesis 1.1 measurements

Genesis had lower median wall time in both passes on seven of ten cases and lower peak resident memory on all ten. Rust won the larger queue scan and larger SQLite insert in both passes. The small GET changed winners. In the separate five-language generation test, Genesis finished third. This is a development benchmark on one shared Linux x86-64 host. The workloads informed the optimizations.

## Generation on four Evals tasks

Ten fresh GPT-6.3 Astra Medium sessions each wrote four independent command-line tools from one brief, without testing or repairing submissions. Each language had two sessions. Genesis received a syntax guide. The timer starts at brief delivery and stops at the last file write. This includes reasoning and tool overhead and excludes agent startup, compilation and testing. Overlapping sessions, small samples and language familiarity limit comparisons. No token cost was measured.

| Language | A seconds | B seconds | Mean seconds | Checks on final toolchain |
|---|---:|---:|---:|---:|
| Python | 27.077 | 27.105 | 27.091 | 86/86 |
| TypeScript | 33.669 | 33.298 | 33.484 | 86/86 |
| Genesis | 35.768 | 35.423 | 35.596 | 86/86 |
| C++ | 38.117 | 37.307 | 37.712 | 86/86 |
| Rust | 37.787 | 38.845 | 38.316 | 86/86 |

The private replay compared 40 programs with the site's actual TypeScript modules. Each batch had seven reservation cases, twenty unit selection and job partition cases, eleven paired metric comparisons and five attempt history audits. Synthetic inputs reached 20,000 cost rows, 10,000 paired units and 50,000 state events. The history task checks allowed edges. The comparison task assumes compatible evaluation settings. These tools cover bounded parts of the application. The work to integrate and test the UI was outside the generation timer.

The first Genesis compiler rejected one nested early return in the selection tool. The verifier was fixed and the frozen source replayed unchanged. The 430 passing checks therefore describe the corrected toolchain. A fresh, locked-compiler study would be needed to estimate first-attempt success. Only summary measurements are included here. The private replay kit holds task briefs, source hashes, submissions and the adapters to the Evals repository.

## Native execution of the generated Evals tools

The standard suite and generated code tell different stories. Against the
unmodified Rust submissions built with the tuned flags, the final Genesis
submissions had lower median time in three of eight comparisons. Rust used
less peak memory in all eight. Both selection differences were small.

Each row uses the longest input by byte count for that task in the replay
corpus, requiring successful selection for the plan task. Each program runs
once for validation, then twelve times for timing and six more for peak RSS.
Language order alternates and every output is checked against the site.
The two batches are different implementations of the same four tasks.

| Task | Wave | Genesis ms | Rust ms | Genesis KiB | Rust KiB | Earlier Genesis KiB |
|---|---|---:|---:|---:|---:|---:|
| Reservation | A | 14.379 | 29.769 | 3,320 | 1,408 | 15,152 |
| Reservation | B | 13.681 | 12.626 | 3,316 | 1,408 | 15,154 |
| Selection | A | 2.233 | 2.306 | 1,428 | 1,028 | 1,428 |
| Selection | B | 2.236 | 2.346 | 1,428 | 1,024 | 1,428 |
| Paired metrics | A | 35.510 | 6.589 | 17,296 | 3,316 | 17,296 |
| Paired metrics | B | 33.554 | 6.234 | 17,294 | 3,314 | 17,288 |
| Attempt history | A | 24.953 | 19.533 | 4,180 | 1,920 | 11,476 |
| Attempt history | B | 27.652 | 18.490 | 4,180 | 1,920 | 11,476 |

The first native replay exposed temporary strings and lists that lived for
the entire process. The compiler now permits more row-local helpers and
copies values saved beyond a streamed row. This cut reservation RSS by 78%
and history RSS by 64% on the same sources. The optimization was developed
using these cases. Paired metrics remain expensive. Both generated programs
materialize the input and keep counts, statuses and values in separate tables.
The next experiment should measure more compact table storage and lifetimes
for nonstreaming loops on fresh tasks.

## Tuned Rust comparison

Each pass uses 24 timing samples and 12 separate peak RSS samples per language per case. Order alternates within a pair. G is Genesis and R is Rust. The change is pooled median Genesis divided by pooled median Rust, minus one. Negative changes favor Genesis. Each case receives equal weight in the geometric means. Data are in [pass 1](pass1.json) and [pass 2](pass2.json).

| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 2.073 / 2.563 | 2.085 / 2.640 | 2.085 / 2.599 | -19.8% |
| load-250000 | 5.615 / 5.539 | 5.708 / 5.642 | 5.620 / 5.581 | +0.7% |
| invoices-20000 | 3.189 / 3.958 | 3.223 / 3.741 | 3.213 / 3.860 | -16.7% |
| invoices-100000 | 11.251 / 11.846 | 10.848 / 11.508 | 11.026 / 11.609 | -5.0% |
| traffic-20000 | 3.720 / 4.428 | 3.783 / 4.439 | 3.744 / 4.434 | -15.6% |
| traffic-80000 | 10.551 / 11.485 | 10.507 / 11.907 | 10.527 / 11.629 | -9.5% |
| http-get-100 | 0.382 / 0.378 | 0.311 / 0.336 | 0.339 / 0.350 | -3.2% |
| http-get-2500 | 0.948 / 1.153 | 0.920 / 1.070 | 0.931 / 1.129 | -17.6% |
| http-post-100 | 1.123 / 1.153 | 1.131 / 1.173 | 1.125 / 1.154 | -2.5% |
| http-post-2500 | 1.251 / 1.229 | 1.180 / 1.166 | 1.207 / 1.218 | -0.9% |

A lower on 7/10. Geometric mean change -8.8%.

B lower on 8/10. Geometric mean change -9.2%.

Pooled lower on 9/10. Geometric mean change -9.3%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-100000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| traffic-20000 | 1036 / 1168 | 1036 / 1172 | 1036 / 1170 | -11.5% |
| traffic-80000 | 1164 / 1586 | 1164 / 1560 | 1164 / 1566 | -25.7% |
| http-get-100 | 1948 / 1980 | 1948 / 1994 | 1948 / 1986 | -1.9% |
| http-get-2500 | 2072 / 2238 | 2076 / 2280 | 2076 / 2244 | -7.5% |
| http-post-100 | 1932 / 2184 | 1932 / 2202 | 1932 / 2184 | -11.5% |
| http-post-2500 | 1932 / 2184 | 1932 / 2210 | 1932 / 2206 | -12.4% |

A lower on 10/10. Geometric mean change -18.1%.

B lower on 10/10. Geometric mean change -18.3%.

Pooled lower on 10/10. Geometric mean change -18.1%.

CLI timings include process launch and I/O. The queue case uses valid signed numbers. The invoice case includes malformed rows. The traffic CLI checks JSON against an independent percentile and error-budget calculation. The Rust programs use streaming I/O, partial selection, reusable buffers and optimized native compilation. They implement the benchmark input domain. The queue comparator assumes well-formed numeric input. Genesis links eligible CLI programs statically, while Rust uses its normal Linux C library linkage. Startup costs and shared pages contribute to the measurements.

HTTP timings include a local Python client, new TCP connection and response read. Each warm server has a separate SQLite database starting with the indicated number of rows. Both reuse the connection and two prepared statements. Writes precede reads, so tables grow during each series. Both use WAL and full synchronous writes on this host. The harness checks response codes, payloads and persisted data. The memory test starts a fresh process for each run and sends twelve requests of the indicated kind. A small C supervisor measures process high-water RSS with wait4, excluding the client. RSS includes shared pages, excludes filesystem cache outside the process and does not measure total allocated bytes.

The compiler used LLVM 19 with O3 and Rust 1.88 used -O, native CPU targeting, one codegen unit, fat LTO and panic abort. Timings were collected with CPU affinity to two logical CPUs. Other tests ran on the shared machine. CPU quotas, scheduling and filesystem sync latency can easily affect small differences. The per-pass medians are the primary comparison. Pooling gives nine wins, including the larger SQLite insert where Genesis lost both passes individually. Different latency distributions can reverse a median comparison on pooling. We count only seven repeat wins. The [earlier two passes](initial/) had eight pooled time wins and ten memory wins before the row lifetime change. Run report.py with study11/initial to inspect them.

## Additional workloads

These additional measurements preceded the final row lifetime optimization. Six timed and six memory runs per language used unreplicated local files. Each tool's output had to match the Python reference. [Input metadata, hashes and samples](large.json) are included.

| Inventory | Lines | Genesis ms | Rust ms | Genesis KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|
| Debian package paths | 207,972 | 28.66 | 36.38 | 1,924 | 1,280 |
| Python standard library | 298,871 | 27.67 | 42.32 | 788 | 896 |
| Installed Python packages | 3,861,164 | 664.74 | 1,055.48 | 916 | 1,088 |

The Debian case still retains four Genesis tables and a report buffer. Rust groups all three counters in one map. A separate [invoice import service](workflow.json) validated 12 batches of 30,001 rows, including persistence across a restart. Genesis took 4.59 ms per POST by median and Rust took 3.80 ms. These additional tasks are outside the ten-case summary.

## Proof checks

The compiler blocked [15 seeded application changes](mutations.json) and [12 incorrect arithmetic translations](contracts.json). The arithmetic controls compiled. Python, TypeScript, C++ and Rust accepted the incorrect formulas in ordinary builds and the harness detected the errors at runtime. Only Genesis was given explicit compile-time postconditions. This experiment demonstrates what those specifications catch. It does not compare external verifiers or establish total correctness of the applications. See [the trust boundary](../README.md#what-is-trusted).

## Reproduction

Use the tools above plus Python 3.12, a C and C++ toolchain, the SQLite shared library and loopback sockets. Run from the Genesis root with assertions enabled. Each fresh run requires a new output path. The large audit needs the Debian directories listed in large.py. The contracts translation test also needs Node and TypeScript under node_modules.

```sh
make -C v11
python3 -B study11/report.py
python3 -B study11/suite.py fresh
python3 -B study11/report.py fresh
python3 -B study11/large.py fresh/large.json
python3 -B study11/workflow.py fresh/workflow.json
python3 -B study11/mutations.py fresh/mutations.json
python3 -B study11/contracts.py fresh/contracts.json
```
