# Genesis 0.5 engineering results

**Writing** took 22.2% less time than Python in this five-task pilot. **Execution** took 3.8% less process time than Rust on the four tasks all Genesis and Rust submissions solved. The fifth task exposed a Rust submission error. A separate follow-up with a corrected Rust baseline and a tuned Genesis compiler found 13.9% lower total process time for Genesis. Rust still built over twice as fast.

These results describe the submitted programs on one Linux machine. The tasks emphasize integer columns, words and a stateful simulation. The implementer designed the tasks and the library. The five tasks are repeated, and several sessions produced similar or identical functions. This evidence cannot establish a general speed advantage, lower billing cost, or better behavior on large repository edits.

## First attempts

Fifteen independent GPT-6.3 Astra Medium sessions, three per language, wrote 75 programs. Each session received a short language brief and the same [tasks](tasks.md). No session ran or repaired its answers. The Linux observer measured the first prompt open through the last source save. This includes reasoning, scheduling and file operations. It excludes agent startup and final replies. Prompt and source lengths use o200k_base as a proxy. Decoder time, hidden tokens and actual cost are unavailable.

| Language | Programs passing | Writing per five | Source tokens | Brief tokens | Cold build per five |
| --- | ---: | ---: | ---: | ---: | ---: |
| Genesis pilot | 15/15 | 8.47 s | 276 | 726 | 4.12 s |
| Python | 15/15 | 10.88 s | 401 | 506 | 0.095 s |
| TypeScript | 14/15 | 14.71 s | 594 | 525 | 3.40 s |
| Rust | 12/15 | 18.44 s | 719 | 515 | 1.76 s |
| C++ | 13/15 | 23.32 s | 818 | 513 | 10.20 s |

Genesis writing times were 7.83, 8.63 and 8.47 seconds. Python took 11.68, 10.88 and 10.75 seconds. Genesis used 31.2% fewer source tokens at the median. The longer guide raised its combined visible token count to 1,002 versus Python's 907. Python still had a shorter combined write and cold-build time. Its build step checks syntax. Genesis native builds include frontend processing and rustc.

Each program had to pass 101 small cases and seven separate large launches, with a five-second limit per invocation. The same 15 Genesis files also passed on Node. On latency, two-element inputs require ranks 0, 1, 0, 1. All three Rust solutions, two C++ solutions and one TypeScript solution used a forward-only histogram traversal that missed the drop back to rank zero. See [a failing example](results/new-latency-a.json). All six failures remain in the results.

### Execution before tuning

Genesis native and Rust used the same Rust 1.88 harness, edition 2021 and `-O`. Process time includes startup, input transfer and output collection. Solve time covers the function calls and collection of answers inside the process. Each wave sums per-task medians from independent, rotating launches. The table reports the median of wave totals.

| Workload | Genesis process | Rust process | Genesis solve | Rust solve |
| --- | ---: | ---: | ---: | ---: |
| Four mutually correct new tasks | 50.68 ms | 52.66 ms | 30.93 ms | 32.35 ms |
| Four previous tasks, unchanged code | 41.51 ms | 45.59 ms | 29.58 ms | 35.11 ms |

The primary five-task runtime comparison is inconclusive because Rust missed the correctness gate. The shared-task comparison is secondary and the gap is small. On the older two-wave replay, the archived 0.4 compiler took 44.81 ms process time and 33.73 ms solve time. The largest gain there was on the scheduling recurrence.

[Protocol](PROTOCOL.md) · [Frozen inputs](freeze.sha256) · [Prompt and source files](submissions/) · [First](a.jsonl), [second](b.jsonl) and [third](c.jsonl) clock traces · [Programs](results/programs.csv) · [Sessions](results/sessions.csv) · [Summary](results/summary.csv) · [Tool versions](results/environment.json)

## Post-pilot tuning

After seeing the pilot results, I optimized short signed decimal reads, reused temporary arrays for prefix sums and differences, fused simple numeric filters into checked sums, and reserved space for word counts. The [replay script](tuning.py) keeps Genesis submissions unchanged and corrects one line of behavior for each Rust latency program when n equals two. This has no effect on large inputs. It leaves the other four Rust programs unchanged. The original submitted files are never overwritten.

All three conditions passed 101 small cases and 12 rotating large launches per program. The medians below cover all five tasks. This comparison is explicitly tuned on the same workloads.

| Implementation | Process | Solve | Cold build |
| --- | ---: | ---: | ---: |
| Frozen Genesis pilot | 62.52 ms | 39.22 ms | 3.75 s |
| Genesis 0.5 final | 51.61 ms | 28.64 ms | 3.90 s |
| Rust with corrected percentile | 59.95 ms | 38.15 ms | 1.71 s |

Final Genesis process totals were 51.61, 52.71 and 50.38 ms against 59.94, 59.95 and 63.22 ms. The biggest solve-time improvements over the pilot came from balance and climb. Rust remained faster on median latency process time. Genesis uses rustc to compile generated code, so this comparison measures different implementations using the same backend. [Per-program data](tuned/summary.csv) · [Final compiler identities](final.sha256)

## Reproduce

Use Python 3.12 for saved results. From the project root, run the following to validate compiler identities, prompts, traces, source digests, generated fixtures, saved grades and timing summaries.

```sh
python3 -B performance/verify.py
```

The saved clocks cannot independently prove when an agent wrote code. Source hashes bind the saved runs to a set of files. Regrade trusted submissions locally for an independent execution check. Use Node 24, npm ci, Rust 1.88 on PATH and g++ with C++20. Choose a new output directory for each run.

```sh
out=$(mktemp -d)
python3 -B performance/v05/measure.py "$out/pilot"
python3 -B performance/v05/report.py "$out/pilot"
python3 -B performance/v05/tuning.py "$out/tuned"
python3 -B performance/regression.py "$out/regression.json"
```

To recompute visible token estimates, install the optional tokenizer in a temporary directory.

```sh
export TOKENIZER_DIR=$(mktemp -d)
npm install --prefix "$TOKENIZER_DIR" --ignore-scripts gpt-tokenizer@3.4.0
node performance/v05/count.mjs --check
```

The archived [0.4 evidence](../README.md) remains separate. Timings vary by machine, scheduling and system load. The next study should use independently selected workloads, unfamiliar codebases and a larger sample.
