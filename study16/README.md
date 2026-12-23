# Genesis 1.6 Opus and Sonnet trials

Python was faster and at least as accurate for both models. On the original tasks, release 1.6 narrowed the gap for Opus and did not help Sonnet. Three rounds on [unseen tasks](#unseen-tasks) followed, each with a changed compiler. Genesis took 2.6 to 3.5 times as long as Python in all of them. Sonnet had programs rejected in the first two rounds and none in the last, where all 16 Genesis programs passed. On harder tasks where sessions could [compile and fix](#compile-and-fix) their code, both languages passed everything and Genesis took about three to four times as long. When sessions [changed existing programs](#change-requests), Genesis took about twice as long to reach a first run. No round has shown a correctness advantage for either language beyond the rejections above.

## Original tasks

Each session wrote the same four [offline tools](trials/briefs/tasks.txt) in one shell call, without compiling, tests or revisions. Every round has two sessions per model and language, each facing 43 checks.

| Round | Model | Language | Seconds per batch | Mean s | Programs | Checks | Mean source bytes |
|---|---|---|---|---:|---:|---:|---:|
| 1.5 guided | Opus | genesis | 26.04, 29.93 | 27.98 | 8/8 | 86/86 | 2584 |
| 1.5 guided | Opus | python | 15.16, 14.61 | 14.88 | 8/8 | 86/86 | 4397 |
| 1.5 guided | Sonnet | genesis | 19.07, 19.84 | 19.45 | 8/8 | 86/86 | 2736 |
| 1.5 guided | Sonnet | python | 14.99, 14.07 | 14.53 | 8/8 | 86/86 | 4964 |
| 1.6 initial | Opus | genesis | 25.46, 21.82 | 23.64 | 8/8 | 86/86 | 2366 |
| 1.6 initial | Opus | python | 15.48, 15.02 | 15.25 | 8/8 | 86/86 | 4229 |
| 1.6 initial | Sonnet | genesis | 21.35, 24.19 | 22.77 | 6/8 | 46/86 | 2580 |
| 1.6 initial | Sonnet | python | 15.38, 13.69 | 14.54 | 8/8 | 86/86 | 4766 |
| 1.6 replay | Opus | genesis | 25.46, 21.82 | 23.64 | 8/8 | 86/86 | 2366 |
| 1.6 replay | Sonnet | genesis | 21.35, 24.19 | 22.77 | 8/8 | 86/86 | 2580 |

- **1.5 guided** used the 1.5 compiler and its [guided reference](../study15/trials/briefs/genesis.txt).
- **1.6 initial** used new sessions with 1.6 at commit a7ada10 and a [shorter reference](trials/briefs/fresh.txt). Opus averaged 15.5% less time on Genesis than before. Sonnet averaged 17.1% more and both of its plan programs were rejected.
- **1.6 replay** rebuilt the initial submissions after the failures were examined and the compiler was changed. Timestamps are reused. It is a compatibility result, so exclude it from aggregates.

Both rejected programs assigned `sel` in each branch of an if chain and read it afterward. Python allows this and 1.5 and the initial 1.6 build did not. The shorter reference had also dropped the 1.5 warning about it. The release keeps such a name when every branch that continues assigns it with the same type. The [current reference](trials/briefs/genesis.txt) states the rule. The unseen round below is the first to use that compiler and reference.

## Unseen tasks

Four [new tasks](unseen/briefs/tasks.txt) cover an overdraft ledger, booking intervals, layered settings and a leaderboard. The tasks, 40 checks, compiler and guide were committed at 075ba1f before any session started. A separate Genesis solution, written from the guide, passed all 40 checks, so every task was solvable in the language as documented.

| Model | Language | Seconds per batch | Mean s | Programs | Checks | Mean source bytes |
|---|---|---|---:|---:|---:|---:|
| Opus | genesis | 43.28, 48.96 | 46.12 | 8/8 | 80/80 | 2812 |
| Opus | python | 13.03, 13.51 | 13.27 | 8/8 | 80/80 | 3402 |
| Sonnet | genesis | 29.79, 27.29 | 28.54 | 5/8 | 50/80 | 2852 |
| Sonnet | python | 10.25, 10.34 | 10.29 | 8/8 | 80/80 | 3776 |

The three rejected programs share one cause. Each did ordinary arithmetic on a table counter or an uncapped `nat`, whose range the verifier cannot bound. The other sessions avoided this with `satAdd` or by clamping values with `min` and `max`, sometimes on most table reads. Two tasks also needed records sorted by number, which the guide offers no direct way to do, so programs built padded text keys. Both patterns add code and thinking that Python does not need. The original tasks rarely needed either one.

Run a round with [start.py](unseen/start.py), [freeze.py](unseen/freeze.py) and [score.py](unseen/score.py) in the same way as the original kit. [oracle.py](unseen/oracle.py) holds the reference answers and must stay out of participants' reach.

## Rounds 2 and 3

Each round used four new tasks, 40 checks and new sessions. The compiler, guide, tasks and checks were committed first, at 13365a6 and 303609f, and a separate Genesis solution passed every check.

| Round | Model | Language | Seconds per batch | Mean s | Programs | Checks | Mean source bytes |
|---|---|---|---|---:|---:|---:|---:|
| Round 2 | Opus | genesis | 31.80, 31.92 | 31.86 | 8/8 | 80/80 | 2036 |
| Round 2 | Opus | python | 11.05, 11.05 | 11.05 | 8/8 | 80/80 | 3530 |
| Round 2 | Sonnet | genesis | 22.74, 28.73 | 25.73 | 3/8 | 30/80 | 2043 |
| Round 2 | Sonnet | python | 9.86, 10.00 | 9.93 | 8/8 | 80/80 | 3370 |
| Round 3 | Opus | genesis | 43.00, 40.01 | 41.50 | 8/8 | 80/80 | 2875 |
| Round 3 | Opus | python | 13.06, 13.65 | 13.36 | 8/8 | 80/80 | 3995 |
| Round 3 | Sonnet | genesis | 36.49, 39.06 | 37.78 | 8/8 | 80/80 | 3290 |
| Round 3 | Sonnet | python | 12.45, 11.77 | 12.11 | 8/8 | 80/80 | 4573 |

- **[Round 2](round2/briefs/tasks.txt)** covers visit sessions, latency percentiles, job dispatch and invoices. Before it, counters and `nat` gained a provable cap of 10^15, loops gained `by` ordering and `continue`. Of Sonnet's five rejections, two divided by a counter not proved nonzero, two summed `satMul` results past the integer range and one used a table with the same name as a field.
- **[Round 3](round3/briefs/tasks.txt)** covers inventory lots, a league table, path permissions and a rate limiter. Before it, `mul`, `mulDiv` and `mulDivUp` were added with capped results, tables could share a name with a variable and `+=` appended to text. The last was added while solving the round 3 tasks, before they were frozen, so the tasks influenced it.

With the round 3 compiler, all submissions from the original and first unseen rounds pass. In round 2, four Sonnet programs are still rejected for the division and `satMul` cases.

Correctness improved but relative time did not. The ratio to Python in the three unseen rounds was 3.5, 2.9 and 3.1 for Opus and 2.8, 2.6 and 3.1 for Sonnet. Genesis source was 28 to 42% shorter in rounds 2 and 3, so typing does not explain the difference. Time spent reasoning about an unfamiliar language and its proof rules is the likely cause. The trials did not measure it directly.

## Compile and fix

Four [harder tasks](loop/briefs/tasks.txt) cover order matching, a small spreadsheet, seat holds with a waiting list and job scheduling. Sessions saw one sample per task and could build, run and revise as often as they liked. They stopped the clock themselves. Forty hidden checks were scored afterward. The tasks, checks, guide and compiler were committed at 689a694 before any session, and a separate Genesis solution passed every check.

| Model | Language | Seconds to finish | Mean s | Mean s until all samples passed | Programs | Checks | Mean source bytes |
|---|---|---|---:|---:|---:|---:|---:|
| Opus | genesis | 153.38, 84.52 | 118.95 | 76.4 | 8/8 | 80/80 | 6286 |
| Opus | python | 31.12, 30.90 | 31.01 | 29.3 | 8/8 | 80/80 | 6144 |
| Sonnet | genesis | 86.42, 68.18 | 77.30 | 60.5 | 8/8 | 80/80 | 6828 |
| Sonnet | python | 25.95, 27.32 | 26.64 | 22.6 | 8/8 | 80/80 | 7665 |

Genesis showed no advantage. The proofs did not catch a bug in any submitted program. The one rejection was a small syntax probe by a Sonnet session, and that session's other failed attempt was a wrong sample answer. Python had no failed attempt at all, so these tasks could not show whether proofs prevent errors.

Finishing time includes testing that each session chose to do. The slowest Opus session spent half its time comparing its programs with its own Python versions, so the time until all samples passed is the fairer measure of writing speed. Source size was close to Python's here, unlike the earlier rounds.

[setup.py](loop/setup.py) creates an isolated workspace with a copy of the compiler. [score.py](loop/score.py) checks its `work` folder.

## Change requests

Sessions received working versions of the four compile-and-fix programs, the original specification and a [list of changes](edit/briefs/changes.txt) that touch input, state and arithmetic in each one. They could build and run with their own inputs, but had no sample output for the new behavior. Forty hidden checks were scored afterward. Everything was committed at b93d5d5 before any session, and a separate Genesis solution passed every check.

| Model | Language | Seconds to finish | Mean s | Mean s until first run | Programs | Checks | Mean source bytes |
|---|---|---|---:|---:|---:|---:|---:|
| Opus | genesis | 130.97, 153.03 | 142.00 | 61.5 | 7/8 | 70/80 | 7130 |
| Opus | python | 34.62, 33.27 | 33.95 | 30.1 | 8/8 | 80/80 | 8714 |
| Sonnet | genesis | 110.00, 165.44 | 137.72 | 58.2 | 8/8 | 80/80 | 7386 |
| Sonnet | python | 29.07, 43.85 | 36.46 | 27.7 | 8/8 | 80/80 | 8568 |

The missing Opus program is correct. The compiler crashed while building it for scoring, and it passed on a later run. The round exposed two compiler faults and no mistakes in the submitted programs:

- **Slow proofs.** Checking one changed program took 27 to 49 seconds, and every session waited for it at least once. That waiting is a large part of the finishing times, so the time until the first run is the fairer comparison.
- **A rare crash.** Z3's optimizer could crash when its time limit expired. It happened about once in 80 checks of these programs under load.

The verifier now finds bounds with ordinary solver queries over the relevant linear facts. The same four programs check in under a second and 240 repeated checks under load finished without a crash. Every submission accepted before is still accepted, and the same four from round 2 are still rejected. These sessions were not repeated with the faster compiler.

## Limits

Models were requested by family name at medium effort. Session logs were unavailable, so the exact model versions were not confirmed. Sessions were subagents run four at a time on a shared four-core container, so seconds are not comparable with the GPT trials in [study15](../study15/README.md). Two sessions per cell is too few to separate small differences from noise, and each unseen round has different tasks, so changes between rounds may reflect the tasks. The original tasks are public and unchanged, and the syntax was designed after reading the 1.5 submissions, so they say little about other work.

[generation.json](generation.json) holds individual outcomes. To run a round, follow the [trial instructions](../study15/trials/README.md) with study16 paths. The `fresh` option selects the reference used in the initial round.

Native timings were not repeated. The compiler emits identical LLVM IR to 1.5 for all 19 applications.
