# Genesis 0.7 engineering pilot

Three fresh GPT-6.3 Astra Medium agents wrote five programs apiece. Each agent received one language brief and the same [task list](tasks.txt). All 15 submissions passed without agent repairs. The Genesis backend needed a fix to a C++ name collision before the first complete execution trial. The submitted source stayed frozen.

## Writing time

| Language | Seconds for five files | Correct programs |
|---|---:|---:|
| Genesis | 3.754 | 5/5 |
| Python | 8.250 | 5/5 |
| Rust | 14.233 | 5/5 |

Genesis took about 54.5% less time than Python on this batch. Each participant ran start.py to read the brief and start its clock, then wrote five files in one command. [Generation evidence](generation.json) records the starting wall clock and final file modification times and hashes. The elapsed interval includes model response and tool overhead. It excludes model startup, initial instructions, builds, testing and repairs. There was a single agent per language, and Genesis has built-ins directly matching these tasks. The agents worked in separate contexts on a shared machine. This is a small, library-sensitive pilot. There is no estimate of general coding speed or cost per correct solution.

## Native execution

Final confirmation run. Median milliseconds for a new process including reading input, solving and returning text. Rust won two tasks. Genesis won three.

| Task | Genesis | Rust |
|---|---:|---:|
| Sort ascending | 16.67 | 14.65 |
| Sum and count | 11.83 | 8.87 |
| Consecutive differences | 16.43 | 20.81 |
| Cumulative sums | 17.07 | 19.44 |
| Consecutive run lengths | 13.99 | 15.14 |
| **Sum of medians** | **75.98** | **78.92** |

Genesis took 3.7% less aggregate time on the final run. The margin is small and the programs were used during optimization. The measurements do not demonstrate a general performance advantage. In particular the sort implementations use different strategies and the Rust agent could specialize to the input bounds. Compilation time and proof overhead are excluded from execution timing.

| Run | Genesis ms | Rust ms |
|---|---:|---:|
| [Initial parser and formatter](measurements.json) | 89.66 | 75.53 |
| [After numeric I/O tuning](optimized.json) | 72.21 | 75.73 |
| [Native release candidate](release.json) | 72.26 | 76.02 |
| [Final confirmation](confirmation.json) | 75.98 | 78.92 |

## Protocol

The [runner](bench.py) checks the hashes of each agent file. It compares outputs to a Python oracle on nine edge and small cases and a deterministic input containing 250,000 signed integers. Every timed result also has to match exactly. Each program runs 12 times on that large input, alternating which language goes first. Genesis uses GCC 14.2 with C++20 and -O3. Rust uses rustc 1.88 with edition 2021 and -O. The runner invokes each binary from Python on the same Linux machine with pipes. The programs have no network or storage workload. Only the native command line is timed. The generator, solver and build tools are outside that interval.

From the kit root, recompute saved summaries with Python 3 or run a new trial with Rust and g++ on PATH. Use a new output filename.

```sh
python3 study07/report.py
python3 study07/bench.py new-observations.json
```

Timing data use the recorded file timestamps. Extracting the archive changes filesystem metadata, so report.py checks the recorded durations and source hashes. It cannot independently attest the agent identities or wall clock.
