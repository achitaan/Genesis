# Genesis 1.3 measurements

Genesis had lower median peak RSS in all 18 comparisons. Six standard speed wins repeated in both passes. Pooling the samples gives seven wins and an 8.0% reduction in geometric mean time. Six Evals programs ran faster than their Rust counterparts. The two paired-metric programs took 2.08× and 2.29× Rust time. Those are the largest remaining gaps. Large queue, large traffic and both HTTP POST results were within 1.3% of Rust on pooled medians.

## Generation

Fourteen fresh GPT-6.3 Astra Medium agents worked independently, one per language per wave. Each received a brief and submitted four programs in one write without tests or revisions. Elapsed seconds run from brief delivery to the final file timestamp. They include reasoning and tool overhead and exclude builds and scoring. Sessions overlapped. These are small samples of batch latency. They do not establish token throughput or cost per solution. [Per-wave results](generation.json) record checks as passed and total.

- **fresh** used reservation costs, selection and partitioning, paired metrics and history replay from Evals. Python finished sooner in all three waves. Genesis took 24.7% longer on average. One program used a local named result, which the original compiler rejected. We relaxed that restriction only for functions without postconditions. All unchanged submissions then passed. The replay reflects a compiler change after seeing the submissions.
- **ops** used four smaller CLI tasks covering latency, budgets, queue CSV and provider counts. The pilot accidentally omitted numeric and CSV syntax from the Genesis guide. Several submissions called unsupported parsers. The pilot remains in the results.
- **guided** repeated those tasks with fresh agents for both languages and a corrected Genesis guide including examples. Genesis finished 9.7% sooner on average. Guide content and task choice may explain the difference. We report the trials separately.

## Native comparisons

Two frozen implementations of each of the four Evals tasks were compiled unchanged with Genesis 1.2 and 1.3. Rust used optimization, native CPU targeting, fat LTO, one codegen unit and panic abort. We used the longest replay input by byte count per task, requiring successful selection for plan. Each output was checked against the Evals implementation. The [raw samples](evals.json) cover 12 timed process launches including I/O and six separate wait4 peak RSS measurements per binary, rotating order. The original five-language replay reproduced all 430 check outcomes. Private submissions and adapters are in a separate kit.

The standard suite uses the [1.1 methodology](../study11/README.md#tuned-rust-comparison). G and R denote Genesis and Rust. Each pass has 24 time and 12 peak memory samples per implementation per case. Change uses the ratio of pooled medians minus one. The pilot directory preserves an earlier compiler run excluded from release totals. Shared host load and concurrent validation can affect close results. Optimization used these workloads, so independent holdouts are needed to assess generalization. Peak RSS includes differences in linking and runtime startup.

## Reproduce

Use Linux x86-64 with Python 3.12, Rust 1.88, GCC 14, SQLite, LLVM 19 and Z3. The first Python command reads archived results. The second runs new standard passes using loopback sockets and fresh output paths.

```sh
make -C v13
python3 -B study13/report.py
python3 -B study13/suite.py fresh
python3 -B study11/report.py fresh
```

## Recorded medians and generation batches

| Trial | Language | Batch seconds | Mean (s) | Initial checks | Replay checks |
|---|---|---|---:|---:|---:|
| fresh | genesis | 34.43, 34.29, 33.99 | 34.24 | 118/129 | 129/129 |
| fresh | python | 27.92, 26.42, 28.06 | 27.47 | 129/129 | 129/129 |
| ops | genesis | 14.11, 13.75 | 13.93 | 16/64 | 16/64 |
| ops | python | 12.03, 11.81 | 11.92 | 64/64 | 64/64 |
| guided | genesis | 10.40, 11.32 | 10.86 | 64/64 | 64/64 |
| guided | python | 11.92, 12.15 | 12.03 | 64/64 | 64/64 |

| Program | 1.2 ms | 1.3 ms | Rust ms | 1.2 KiB | 1.3 KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|---:|
| a/cost | 15.190 | 11.929 | 33.923 | 3004 | 660 | 1408 |
| b/cost | 13.976 | 12.544 | 12.695 | 3004 | 788 | 1408 |
| a/plan | 2.012 | 2.186 | 2.322 | 1108 | 980 | 1024 |
| b/plan | 1.911 | 1.804 | 2.192 | 980 | 852 | 1028 |
| a/paired | 17.069 | 14.881 | 7.164 | 4948 | 2832 | 3316 |
| b/paired | 22.585 | 18.127 | 7.921 | 4952 | 2832 | 3312 |
| a/history | 24.527 | 16.361 | 21.377 | 1796 | 1108 | 1924 |
| b/history | 23.925 | 16.856 | 17.979 | 1796 | 1108 | 1922 |

Genesis 1.3 lower ms than v12 in 7/8.

Genesis 1.3 lower ms than rust in 6/8.

Genesis 1.3 lower kib than v12 in 8/8.

Genesis 1.3 lower kib than rust in 8/8.

## Standard suite


| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 2.230 / 2.884 | 2.602 / 3.522 | 2.392 / 3.161 | -24.3% |
| load-250000 | 5.628 / 5.676 | 6.019 / 5.813 | 5.811 / 5.741 | +1.2% |
| invoices-20000 | 3.589 / 4.102 | 3.349 / 4.022 | 3.470 / 4.078 | -14.9% |
| invoices-100000 | 11.464 / 11.913 | 11.367 / 12.017 | 11.409 / 11.955 | -4.6% |
| traffic-20000 | 4.446 / 4.577 | 4.243 / 4.726 | 4.363 / 4.691 | -7.0% |
| traffic-80000 | 12.515 / 12.512 | 12.428 / 12.343 | 12.428 / 12.351 | +0.6% |
| http-get-100 | 0.291 / 0.327 | 0.319 / 0.343 | 0.310 / 0.330 | -5.8% |
| http-get-2500 | 0.957 / 1.186 | 0.946 / 1.237 | 0.947 / 1.201 | -21.2% |
| http-post-100 | 1.001 / 1.056 | 1.145 / 1.001 | 1.041 / 1.043 | -0.3% |
| http-post-2500 | 1.405 / 1.293 | 1.252 / 1.338 | 1.321 / 1.313 | +0.6% |

A lower on 8/10. Geometric mean change -7.4%.

B lower on 7/10. Geometric mean change -8.4%.

Pooled lower on 7/10. Geometric mean change -8.0%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 898 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 896 | 660 / 796 | 660 / 896 | -26.3% |
| invoices-100000 | 660 / 770 | 660 / 834 | 660 / 772 | -14.5% |
| traffic-20000 | 1032 / 1180 | 1032 / 1172 | 1032 / 1178 | -12.4% |
| traffic-80000 | 1160 / 1558 | 1160 / 1558 | 1160 / 1558 | -25.5% |
| http-get-100 | 1952 / 1988 | 1946 / 2024 | 1952 / 1996 | -2.2% |
| http-get-2500 | 2208 / 2250 | 2194 / 2312 | 2204 / 2312 | -4.7% |
| http-post-100 | 1940 / 2226 | 1940 / 2218 | 1940 / 2222 | -12.7% |
| http-post-2500 | 1940 / 2228 | 1940 / 2216 | 1940 / 2222 | -12.7% |

A lower on 10/10. Geometric mean change -16.6%.

B lower on 10/10. Geometric mean change -16.6%.

Pooled lower on 10/10. Geometric mean change -16.8%.

Lower ms in both passes on 6/10.

Lower kib in both passes on 10/10.
