# Genesis 1.4 benchmark report

| Target | Standard | Evals | Total |
|---|---:|---:|---:|
| Lower median time than optimized Rust | 7/10 | 8/8 | 15/18 |
| Lower median peak RSS than optimized Rust | 10/10 | 8/8 | 18/18 |

Genesis 1.4 reduced paired-metric time by 60% and 61% versus 1.3 on the two frozen implementations. The shared index and fused scan brought both below Rust. All 430 archived Evals checks across five languages passed again.

For the standard suite, pooled geometric mean time was 5.7% lower and peak RSS was 17.9% lower. Genesis won all ten time comparisons in pass A and seven in pass B. The small traffic lead in pass A was under one microsecond. The 250,000-item queue and the two HTTP POST cases were 0.9%, 6.5% and 5.5% slower on pooled medians. Timing wins count strict inequalities and do not imply statistical significance.

The guided Astra trial met the generation goal in both batches with every check passing. The initial Astra trial and both Luna trials favored Python. This study does not support a general generation-speed advantage.

## Generation on the larger Evals tasks

Sixteen agents independently wrote reservation pricing, selection and partitioning, paired metrics, and event history programs. Each trial had two fresh agents per model and language. Each received a shared specification and a language guide, then submitted four CLI tools in one shell call without build feedback or revisions. The check harness used 43 cases per batch from the Evals modules. The two waves per cell therefore have 86 checks across eight programs. A program passes only when every case passes. Compilation failures count as zero. [Generation records](generation.json) include each task outcome.

Seconds run from printing the brief to the final file modification, including reasoning, shell overhead and scheduling. Sessions overlapped. Two initial Luna commands failed before the timer started because they included trailing punctuation. Both retrieved the brief before generating any code. One guided Luna submission landed one directory above its destination and was moved without edits or retiming.

The **fresh** trial used row iteration, buffer syntax and token membership. The **guided** trial added token slicing, numbered groups, adjacency lists and Boolean conversion. The revised Genesis guide emphasized mutable declarations. Python used the same brief both times. The two trials are reported separately because the second was designed after observing failures in the first. These are tiny samples with language-specific documentation. Elapsed time includes failed submissions and measures neither token throughput nor cost per correct solution.

Astra passed every check in both languages. Genesis took 13.4% longer in the first trial and 7.3% less time in the second. Across the four batches per language, mean Genesis time was 27.59 s against 26.86 s for Python. Luna struggled with binding syntax, type errors and unproved arithmetic. Seven of eight Genesis programs failed to compile in each Luna trial. One first-round Python history program failed three cases. The compiler retained the mandatory checks throughout.

## Native methodology

The [standard suite](../study11/README.md#tuned-rust-comparison) uses the same ten cases, implementations and Rust optimization settings as earlier releases. Both servers use cached SQLite statements and durable WAL writes. Each pass has 24 time and 12 peak RSS samples per implementation per case. G and R denote Genesis and Rust. Percentage change divides the pooled Genesis median by the pooled Rust median and subtracts one. Each pass is shown to expose variation. The pilot folder preserves earlier measurements before a compiler lifetime check was tightened.

The [Evals samples](evals.json) compare unchanged earlier agent submissions built with Genesis 1.3, 1.4 and Rust. These are two implementations of four tasks, separate from the generation trials. Rust uses -O, native CPU targeting, fat LTO, one code generation unit and panic abort. These flags optimize compilation. The source algorithms remain agent-written. We selected the largest replay input by byte length for each task, restricting selection to successful plans. Each measured output was checked against the site modules. Each binary had a warmup, 12 timed process launches including I/O and six separate peak RSS readings via wait4. Binary order rotated.

The host was shared and validation jobs ran concurrently on other CPUs. The workloads informed optimization. Small timing differences may reverse, especially for durable database writes. RSS includes process startup and linking. Neither suite measures every application or proves performance on unseen workloads.

## Reproduce

Use Linux x86-64 with GCC 14, Python 3.12, LLVM 19, Z3, SQLite and Rust 1.88. The report reads archived data. The suite runs two new passes, requires loopback sockets and writes to a fresh directory. The separate private Evals kit contains reference adapters and submissions.

```sh
make -C v14
python3 -B study14/report.py
python3 -B study14/suite.py new-results
python3 -B study11/report.py new-results
```

## Results

| Trial | Model | Language | Seconds per batch | Mean s | Programs passed | Checks passed |
|---|---|---|---|---:|---:|---:|
| fresh | 6.2 Astra Medium | genesis | 28.37, 30.39 | 29.38 | 8/8 | 86/86 |
| fresh | 6.2 Astra Medium | python | 25.92, 25.90 | 25.91 | 8/8 | 86/86 |
| fresh | 6 Luna Max | genesis | 104.99, 116.46 | 110.72 | 1/8 | 7/86 |
| fresh | 6 Luna Max | python | 66.88, 59.56 | 63.22 | 7/8 | 83/86 |
| guided | 6.2 Astra Medium | genesis | 26.04, 25.56 | 25.80 | 8/8 | 86/86 |
| guided | 6.2 Astra Medium | python | 29.20, 26.43 | 27.82 | 8/8 | 86/86 |
| guided | 6 Luna Max | genesis | 132.69, 113.31 | 123.00 | 1/8 | 5/86 |
| guided | 6 Luna Max | python | 54.70, 65.93 | 60.32 | 8/8 | 86/86 |

| Program | 1.3 ms | 1.4 ms | Rust ms | 1.3 KiB | 1.4 KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|---:|
| a/cost | 13.259 | 12.288 | 35.423 | 788 | 788 | 1408 |
| b/cost | 13.597 | 12.570 | 14.457 | 788 | 788 | 1408 |
| a/plan | 2.052 | 1.823 | 2.188 | 980 | 912 | 1032 |
| b/plan | 2.041 | 1.759 | 2.269 | 852 | 784 | 1024 |
| a/paired | 14.743 | 5.929 | 6.793 | 2832 | 2820 | 3316 |
| b/paired | 17.096 | 6.660 | 7.087 | 2832 | 2820 | 3316 |
| a/history | 17.573 | 14.509 | 20.909 | 1108 | 1108 | 1920 |
| b/history | 16.446 | 14.344 | 18.246 | 1108 | 1108 | 1920 |

Genesis 1.4 lower ms than v13 in 8/8.

Genesis 1.4 lower ms than rust in 8/8.

Genesis 1.4 lower kib than v13 in 4/8.

Genesis 1.4 lower kib than rust in 8/8.

## Standard suite


| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 2.210 / 3.209 | 2.543 / 2.732 | 2.450 / 2.957 | -17.1% |
| load-250000 | 6.955 / 7.415 | 6.639 / 6.252 | 6.753 / 6.692 | +0.9% |
| invoices-20000 | 3.694 / 4.253 | 3.373 / 4.277 | 3.611 / 4.262 | -15.3% |
| invoices-100000 | 13.073 / 14.290 | 13.062 / 13.823 | 13.073 / 14.146 | -7.6% |
| traffic-20000 | 4.966 / 4.966 | 4.521 / 5.092 | 4.597 / 5.045 | -8.9% |
| traffic-80000 | 14.461 / 15.087 | 14.327 / 14.560 | 14.398 / 14.606 | -1.4% |
| http-get-100 | 0.319 / 0.350 | 0.330 / 0.360 | 0.325 / 0.353 | -7.8% |
| http-get-2500 | 1.289 / 1.443 | 1.136 / 1.255 | 1.195 / 1.304 | -8.4% |
| http-post-100 | 1.243 / 1.299 | 1.584 / 1.115 | 1.299 / 1.220 | +6.5% |
| http-post-2500 | 1.601 / 1.664 | 1.161 / 1.141 | 1.373 / 1.302 | +5.5% |

A lower on 10/10. Geometric mean change -9.5%.

B lower on 7/10. Geometric mean change -2.5%.

Pooled lower on 7/10. Geometric mean change -5.7%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 834 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-100000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| traffic-20000 | 1032 / 1196 | 1032 / 1204 | 1032 / 1200 | -14.0% |
| traffic-80000 | 1160 / 1572 | 1160 / 1560 | 1160 / 1564 | -25.8% |
| http-get-100 | 1952 / 1988 | 1952 / 1992 | 1952 / 1990 | -1.9% |
| http-get-2500 | 2208 / 2256 | 2208 / 2240 | 2208 / 2252 | -2.0% |
| http-post-100 | 1940 / 2216 | 1940 / 2202 | 1940 / 2210 | -12.2% |
| http-post-2500 | 1940 / 2236 | 1940 / 2198 | 1940 / 2222 | -12.7% |

A lower on 10/10. Geometric mean change -17.4%.

B lower on 10/10. Geometric mean change -17.8%.

Pooled lower on 10/10. Geometric mean change -17.9%.

Lower ms in both passes on 7/10.

Lower kib in both passes on 10/10.
