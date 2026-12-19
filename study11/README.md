# Genesis 1.1 measurements

Genesis used less wall time on eight of ten cases by pooled median and less peak resident memory on all ten. The two losses were durable SQLite inserts. In the separate five-language generation test, Genesis finished third. This is a development benchmark on one shared Linux x86-64 host. The workloads informed the optimizations.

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

The first Genesis compiler rejected one nested early return in the selection tool. The verifier was fixed and the frozen source replayed unchanged. The 430 passing checks therefore describe the corrected toolchain. A fresh, locked-compiler study would be needed to estimate first-attempt success. Only aggregate timings are included here. The private replay kit holds task briefs, source hashes, submissions and the adapters to the Evals repository.

## Tuned Rust comparison

Each pass uses 24 timing samples and 12 separate peak RSS samples per language per case. Order alternates within a pair. G is Genesis and R is Rust. The change is pooled median Genesis divided by pooled median Rust, minus one. Negative changes favor Genesis. Each case receives equal weight in the geometric means. Data are in [pass 1](pass1.json) and [pass 2](pass2.json).

| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 2.104 / 2.709 | 2.341 / 2.915 | 2.196 / 2.798 | -21.5% |
| load-250000 | 5.788 / 5.940 | 5.816 / 6.022 | 5.798 / 5.964 | -2.8% |
| invoices-20000 | 3.424 / 4.011 | 3.367 / 4.183 | 3.408 / 4.079 | -16.5% |
| invoices-100000 | 11.314 / 12.617 | 11.241 / 12.510 | 11.251 / 12.617 | -10.8% |
| traffic-20000 | 3.848 / 4.533 | 4.146 / 4.807 | 4.010 / 4.721 | -15.1% |
| traffic-80000 | 10.935 / 11.962 | 11.818 / 12.541 | 11.210 / 12.259 | -8.6% |
| http-get-100 | 0.356 / 0.392 | 0.327 / 0.365 | 0.341 / 0.371 | -8.2% |
| http-get-2500 | 1.033 / 1.209 | 0.884 / 1.146 | 0.977 / 1.169 | -16.4% |
| http-post-100 | 1.364 / 1.280 | 1.235 / 1.227 | 1.265 / 1.252 | +1.1% |
| http-post-2500 | 1.404 / 1.439 | 1.252 / 1.190 | 1.322 / 1.266 | +4.4% |

A lower on 9/10. Geometric mean change -9.6%.

B lower on 8/10. Geometric mean change -10.4%.

Pooled lower on 8/10. Geometric mean change -9.8%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 896 | 660 / 834 | 660 / 896 | -26.3% |
| invoices-100000 | 660 / 770 | 660 / 770 | 660 / 770 | -14.3% |
| traffic-20000 | 1036 / 1176 | 1036 / 1172 | 1036 / 1172 | -11.6% |
| traffic-80000 | 1164 / 1580 | 1164 / 1552 | 1164 / 1560 | -25.4% |
| http-get-100 | 1948 / 1994 | 1948 / 1992 | 1948 / 1994 | -2.3% |
| http-get-2500 | 2076 / 2256 | 2076 / 2310 | 2076 / 2256 | -8.0% |
| http-post-100 | 1932 / 2196 | 1932 / 2214 | 1932 / 2206 | -12.4% |
| http-post-2500 | 1932 / 2198 | 1932 / 2198 | 1932 / 2198 | -12.1% |

A lower on 10/10. Geometric mean change -17.0%.

B lower on 10/10. Geometric mean change -16.5%.

Pooled lower on 10/10. Geometric mean change -16.9%.

CLI timings include process launch and I/O. The queue case uses valid signed numbers. The invoice case includes malformed rows. The traffic CLI checks JSON against an independent percentile and error-budget calculation. The Rust programs use streaming I/O, partial selection, reusable buffers and optimized native compilation. They implement the benchmark input domain. The queue comparator assumes well-formed numeric input. Genesis links eligible CLI programs statically, while Rust uses its normal Linux C library linkage. Startup costs and shared pages contribute to the measurements.

HTTP timings include a local Python client, new TCP connection and response read. Each warm server has a separate SQLite database starting with the indicated number of rows. Both reuse the connection and two prepared statements. Writes precede reads, so tables grow during each series. Both use WAL and full synchronous writes on this host. The harness checks response codes, payloads and persisted data. The memory test starts a fresh process for each run and sends twelve requests of the indicated kind. A small C supervisor measures process high-water RSS with wait4, excluding the client. RSS includes shared pages, excludes filesystem cache outside the process and does not measure total allocated bytes.

The compiler used LLVM 19 with O3 and Rust 1.88 used -O, native CPU targeting, one codegen unit, fat LTO and panic abort. Timings were collected with CPU affinity to two logical CPUs. Other tests ran on the shared machine. CPU quotas, scheduling and filesystem sync latency can easily affect small differences. A later verifier-only change simplified proved nonnegative loop extents. The backend and runtime were unchanged.

## Additional workloads

Six timed and six memory runs per language used unreplicated local files. Each tool's output had to match the Python reference. [Input metadata, hashes and samples](large.json) are included.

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
