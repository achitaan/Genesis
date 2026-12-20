# Genesis 1.2 measurements

## Evals replay

The largest change was in paired metric comparisons. Peak RSS fell about 71% in both implementations. They still use multiple tables and run slower than Rust. The reservation tools used less memory but took slightly longer than 1.1. Small differences on a shared host are uncertain.

Two earlier agent submissions per task were compiled unchanged with Genesis 1.1 and 1.2. Their Rust counterparts were built with optimization, native CPU targeting, fat LTO, one codegen unit and panic abort. We chose the longest replay input by byte count for each task, requiring successful selection for plan. Inputs include 20,000 reservations, 10,000 paired units and 50,000 history events. Program output must match the actual Evals modules on every run. The tables show median cold process time including I/O across 12 runs and median peak RSS from six separate wait4 samples. Order rotates across the three binaries. The [raw numbers](evals.json) include every sample.

The [source comparison](compact.json) uses mechanical substitutions for simple dictionary forms. Eight original and eight shortened programs passed their respective cases. This measures source bytes only. A fresh agent trial is needed to measure generation latency. No new agent generation was timed. Private fixtures, adapters and submissions stay in the separate Evals kit.

The standard suite below reuses the [1.1 methodology](../study11/README.md#tuned-rust-comparison) and compares only Genesis 1.2 and Rust. G and R denote Genesis and Rust. Change is the pooled Genesis median divided by the Rust median minus one. Each pass contains 24 timing samples and 12 memory samples per case per language. Five timing wins and ten memory wins repeated across both passes. Several close results changed direction. Tests shared CPU capacity with other validation work. These results describe this machine and sample set.

## Reproduce

Run from the project root on Linux with Python 3.12, Rust 1.88, GCC 14, SQLite, LLVM 19 and Z3. The suite needs loopback sockets and a fresh directory.

```sh
make -C v12
python3 -B study12/report.py
python3 -B study12/suite.py fresh
python3 -B study11/report.py fresh
```

## Measurements

10,341 bytes to 9,772 bytes (-5.5%), 172 checks.

| Program | 1.1 ms | 1.2 ms | Rust ms | 1.1 KiB | 1.2 KiB | Rust KiB |
|---|---:|---:|---:|---:|---:|---:|
| a/cost | 16.794 | 17.253 | 41.378 | 3318 | 3006 | 1408 |
| b/cost | 14.524 | 14.846 | 12.748 | 3318 | 3004 | 1414 |
| a/plan | 2.448 | 2.076 | 2.467 | 1428 | 1108 | 1024 |
| b/plan | 2.258 | 1.851 | 2.239 | 1428 | 980 | 1024 |
| a/paired | 39.514 | 17.178 | 6.625 | 17298 | 4948 | 3314 |
| b/paired | 38.165 | 18.792 | 6.851 | 17292 | 4948 | 3316 |
| a/history | 29.983 | 22.966 | 22.575 | 4180 | 1796 | 1920 |
| b/history | 29.746 | 24.543 | 18.252 | 4180 | 1796 | 1920 |

Genesis 1.2 lower ms than v11 in 6/8.

Genesis 1.2 lower ms than rust in 3/8.

Genesis 1.2 lower kib than v11 in 8/8.

Genesis 1.2 lower kib than rust in 3/8.

## Standard suite


| ms | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 1.947 / 2.314 | 2.746 / 3.718 | 2.397 / 3.057 | -21.6% |
| load-250000 | 5.305 / 4.830 | 6.393 / 7.062 | 6.141 / 6.357 | -3.4% |
| invoices-20000 | 2.705 / 3.243 | 4.087 / 5.222 | 3.679 / 4.748 | -22.5% |
| invoices-100000 | 8.174 / 8.418 | 14.353 / 14.764 | 12.545 / 12.218 | +2.7% |
| traffic-20000 | 6.420 / 7.296 | 6.639 / 6.901 | 6.552 / 7.144 | -8.3% |
| traffic-80000 | 19.282 / 18.664 | 21.391 / 19.452 | 19.640 / 19.108 | +2.8% |
| http-get-100 | 0.438 / 0.403 | 0.270 / 0.269 | 0.317 / 0.321 | -1.1% |
| http-get-2500 | 1.331 / 1.575 | 1.272 / 1.608 | 1.289 / 1.581 | -18.5% |
| http-post-100 | 1.301 / 1.213 | 1.236 / 1.279 | 1.274 / 1.224 | +4.1% |
| http-post-2500 | 1.655 / 1.638 | 1.369 / 1.429 | 1.540 / 1.514 | +1.7% |

A lower on 5/10. Geometric mean change -3.8%.

B lower on 8/10. Geometric mean change -8.9%.

Pooled lower on 6/10. Geometric mean change -7.0%.

| kib | Pass A G / R | Pass B G / R | Pooled G / R | Change |
|---|---:|---:|---:|---:|
| load-50000 | 660 / 898 | 660 / 896 | 660 / 896 | -26.3% |
| load-250000 | 660 / 896 | 660 / 896 | 660 / 896 | -26.3% |
| invoices-20000 | 660 / 768 | 660 / 772 | 660 / 770 | -14.3% |
| invoices-100000 | 660 / 834 | 660 / 896 | 660 / 896 | -26.3% |
| traffic-20000 | 1036 / 1170 | 1036 / 1180 | 1036 / 1180 | -12.2% |
| traffic-80000 | 1164 / 1560 | 1164 / 1572 | 1164 / 1564 | -25.6% |
| http-get-100 | 1948 / 1984 | 1948 / 1996 | 1948 / 1990 | -2.1% |
| http-get-2500 | 2076 / 2250 | 2076 / 2284 | 2076 / 2256 | -8.0% |
| http-post-100 | 1932 / 2184 | 1932 / 2212 | 1932 / 2196 | -12.0% |
| http-post-2500 | 1932 / 2196 | 1932 / 2218 | 1932 / 2212 | -12.7% |

A lower on 10/10. Geometric mean change -16.2%.

B lower on 10/10. Geometric mean change -17.3%.

Pooled lower on 10/10. Geometric mean change -17.0%.

Lower ms in both passes on 5/10.

Lower kib in both passes on 10/10.
