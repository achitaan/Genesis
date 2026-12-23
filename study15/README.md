# Genesis 1.5 benchmark report

| Lower median than optimized Rust | Standard | Evals | Total |
|---|---:|---:|---:|
| Execution time | 8/10 | 8/8 | 16/18 |
| Peak resident memory | 10/10 | 8/8 | 18/18 |

The two queue sizes took 28.0% and 28.5% less time than Rust. Across the standard suite the geometric mean of the time ratios was 11.8% lower and the peak RSS ratios averaged 16.4% lower geometrically. Seven speed wins repeated in both passes. The 100-row GET was 4.8% slower on pooled medians and the 2,500-row POST was 1.6% slower. The small POST changed direction across passes.

All eight frozen Evals programs beat their Rust counterparts on time and memory. Against Genesis 1.4 in this run, only three ran faster. Both planners used 116 KiB more, and one planner's advantage over Rust was just 4 KiB. The two history programs also slowed down. The archived five-language submissions passed all 430 checks against the Evals implementation.

## Fresh agent trials

We used GPT-6.2 Sol Medium, GPT-6.1 Sol Medium and GPT-6 Luna Max. Two agents per model and language in each of two trials produced 96 programs from 24 independent sessions. Each session submitted the same four offline tools for reservation pricing, selection and partitioning, paired metrics, and event history. Each agent had one write without compilation feedback, tests or revisions. The task brief and evaluation cases were unchanged. Each program had to pass every applicable case to count as solved. A rejected build received zero checks. Each batch faced 43 cases.

- **Initial** measured a development build with inferred declarations, compact numeric helpers and emit. Genesis passed 20 of 24 programs and 211 of 258 checks. Python passed 22 programs and 244 checks. Python was faster on average for every model.
- **Replay** reran those exact submissions on the release build after the failures were examined. Counter declarations and assignment, plus inference for empty token sequences, brought Genesis to 24 of 24 and 258 of 258. The timestamps are reused. This is a compatibility result with prior exposure to the submissions.
- **Guided** used new agents with the release compiler and an expanded Genesis guide describing the new library. Genesis passed 21 of 24 programs and 239 of 258 checks. Python passed all 24 programs and 258 checks. The 6.1 Sol batches both favored Genesis with all checks passing, averaging 14.8% less elapsed time. The 6.2 Sol mean was 0.5% slower. Luna took 38.1% longer despite improving over its initial trial.

One 6.2 submission tried to reassign an immutable table. The guide's advice to always declare tables with # conflicted with its example of assigning an index directly. A Luna submission used declaration syntax at a call site. Another prioritized duplicates over earlier unknown IDs. The compiler accepted the latter program because the order of application errors was outside its stated contracts.

Time runs from brief output to the last file modification. It includes reasoning, tools and scheduling and excludes compilation and scoring. Some sessions overlapped. Failed programs count in elapsed time. These small samples measure batch latency, with no token billing data. They do not establish a model-independent speed advantage. See [individual outcomes](generation.json). The replay rows duplicate the initial generation times and must be excluded from any aggregate.

## Native methodology and limitations

The [standard suite](../study11/README.md#tuned-rust-comparison) reuses the implementations, stimuli and compiler flags of earlier releases. Both servers cache statements and use durable SQLite WAL writes. Each pass has 24 timing and 12 RSS samples per case per language. G and R denote Genesis and Rust. Change is the ratio of pooled medians minus one. The pilot folder contains pre-release measurements excluded from the release results. An earlier HTTP test aborted on a header parsing bug. After the fix we tested fragmented requests and recovery of committed writes after process termination. A sanitizer run also encountered an inconclusive proof under load. The release allows more solver time and still rejects inconclusive proofs.

The [native Evals samples](evals.json) cover two earlier implementations per task, separate from the fresh generation study. Rust used -O, native CPU targeting, fat LTO, one code generation unit and panic abort. The programs retain agent-written algorithms. We selected each task's largest replay input by byte length, requiring a successful plan. The harness checks every output against the site modules, rotates binary order and measures 12 process launches including I/O and six separate wait4 peak RSS samples after warmup.

The Linux host was shared. Timing jobs used CPUs 3 and 4, with other validation work running concurrently. RSS includes linking and startup. Results use strict median comparisons without significance tests. Several margins are small and the workloads informed optimization. Independent projects remain necessary to test generalization.

## Reproduce

Run the [original generation trials](trials/README.md) with the public briefs and all 43 checks. No Evals site checkout is required.

Use Linux x86-64, Python 3.12, Rust 1.88, GCC 14, LLVM 19, Z3 and SQLite. The report reads archived results. The suite writes two new passes and requires loopback sockets. The separate private kit includes Evals adapters, briefs, frozen submissions and the initial compiler binary.

```sh
make -C v15
python3 -B study15/report.py
python3 -B study15/suite.py new-results
python3 -B study11/report.py new-results
```

## Measurements

| Trial | Model | Language | Seconds per batch | Mean s | Programs passed | Checks passed |
|---|---|---|---|---:|---:|---:|
| initial | 6.2 Sol Medium | genesis | 29.38, 31.06 | 30.22 | 7/8 | 75/86 |
| initial | 6.2 Sol Medium | python | 30.05, 29.54 | 29.79 | 8/8 | 86/86 |
| initial | 6.1 Sol Medium | genesis | 31.62, 33.90 | 32.76 | 8/8 | 86/86 |
| initial | 6.1 Sol Medium | python | 30.42, 33.18 | 31.80 | 8/8 | 86/86 |
| initial | 6 Luna Max | genesis | 94.36, 120.56 | 107.46 | 5/8 | 50/86 |
| initial | 6 Luna Max | python | 61.52, 54.72 | 58.12 | 6/8 | 72/86 |
| replay | 6.2 Sol Medium | genesis | 29.38, 31.06 | 30.22 | 8/8 | 86/86 |
| replay | 6.2 Sol Medium | python | 30.05, 29.54 | 29.79 | 8/8 | 86/86 |
| replay | 6.1 Sol Medium | genesis | 31.62, 33.90 | 32.76 | 8/8 | 86/86 |
| replay | 6.1 Sol Medium | python | 30.42, 33.18 | 31.80 | 8/8 | 86/86 |
| replay | 6 Luna Max | genesis | 94.36, 120.56 | 107.46 | 8/8 | 86/86 |
| replay | 6 Luna Max | python | 61.52, 54.72 | 58.12 | 6/8 | 72/86 |
| guided | 6.2 Sol Medium | genesis | 28.67, 31.87 | 30.27 | 7/8 | 75/86 |
| guided | 6.2 Sol Medium | python | 29.02, 31.22 | 30.12 | 8/8 | 86/86 |
| guided | 6.1 Sol Medium | genesis | 27.89, 28.97 | 28.43 | 8/8 | 86/86 |
| guided | 6.1 Sol Medium | python | 32.36, 34.42 | 33.39 | 8/8 | 86/86 |
| guided | 6 Luna Max | genesis | 67.62, 79.91 | 73.76 | 6/8 | 78/86 |
| guided | 6 Luna Max | python | 48.47, 58.39 | 53.43 | 8/8 | 86/86 |

| Program | 1.4 ms | 1.5 ms | Rust ms | 1.4 KiB | 1.5 KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|---:|
| a/cost | 13.112 | 16.219 | 37.936 | 788 | 784 | 1408 |
| b/cost | 11.755 | 11.313 | 13.030 | 788 | 784 | 1408 |
| a/plan | 1.840 | 1.870 | 2.204 | 912 | 1028 | 1032 |
| b/plan | 1.940 | 1.879 | 2.534 | 784 | 900 | 1024 |
| a/paired | 5.982 | 5.751 | 5.987 | 2820 | 2772 | 3318 |
| b/paired | 6.894 | 7.023 | 8.031 | 2820 | 2772 | 3320 |
| a/history | 13.399 | 14.106 | 19.792 | 1108 | 1108 | 1922 |
| b/history | 13.239 | 14.029 | 17.879 | 1108 | 1108 | 1920 |

Genesis 1.5 lower ms than v14 in 3/8.

Genesis 1.5 lower ms than rust in 8/8.

Genesis 1.5 lower kib than v14 in 4/8.

Genesis 1.5 lower kib than rust in 8/8.

## Standard suite


| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 2.024 / 2.849 | 2.145 / 2.846 | 2.050 / 2.849 | -28.0% |
| load-250000 | 4.123 / 5.759 | 4.125 / 5.802 | 4.124 / 5.770 | -28.5% |
| invoices-20000 | 3.517 / 4.247 | 3.519 / 3.999 | 3.519 / 4.163 | -15.5% |
| invoices-100000 | 11.399 / 12.527 | 11.328 / 12.228 | 11.350 / 12.469 | -9.0% |
| traffic-20000 | 4.117 / 4.555 | 4.185 / 4.655 | 4.130 / 4.567 | -9.6% |
| traffic-80000 | 12.389 / 13.183 | 11.756 / 11.997 | 12.110 / 12.624 | -4.1% |
| http-get-100 | 0.331 / 0.322 | 0.352 / 0.339 | 0.344 / 0.328 | +4.8% |
| http-get-2500 | 1.001 / 1.219 | 0.902 / 1.149 | 0.944 / 1.170 | -19.4% |
| http-post-100 | 0.924 / 0.973 | 1.296 / 1.184 | 1.056 / 1.091 | -3.2% |
| http-post-2500 | 1.150 / 1.131 | 1.228 / 1.206 | 1.198 / 1.180 | +1.6% |

A lower on 8/10. Geometric mean change -12.4%.

B lower on 7/10. Geometric mean change -10.0%.

Pooled lower on 8/10. Geometric mean change -11.8%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 834 | 660 / 796 | 660 / 796 | -17.1% |
| invoices-100000 | 660 / 832 | 660 / 896 | 660 / 896 | -26.3% |
| traffic-20000 | 1032 / 1170 | 1032 / 1168 | 1032 / 1168 | -11.6% |
| traffic-80000 | 1160 / 1552 | 1160 / 1560 | 1160 / 1554 | -25.4% |
| http-get-100 | 1944 / 1988 | 1954 / 2028 | 1948 / 1994 | -2.3% |
| http-get-2500 | 2216 / 2248 | 2216 / 2234 | 2216 / 2242 | -1.2% |
| http-post-100 | 1960 / 2196 | 1960 / 2214 | 1960 / 2212 | -11.4% |
| http-post-2500 | 1960 / 2202 | 1960 / 2210 | 1960 / 2210 | -11.3% |

A lower on 10/10. Geometric mean change -16.1%.

B lower on 10/10. Geometric mean change -16.6%.

Pooled lower on 10/10. Geometric mean change -16.4%.

Lower ms in both passes on 7/10.

Lower kib in both passes on 10/10.
