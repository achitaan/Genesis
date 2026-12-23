# Genesis 1.6 Opus and Sonnet trials

Python was faster and at least as accurate for both models. Release 1.6 narrowed the gap for Opus and did not help Sonnet.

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

Both rejected programs assigned `sel` in each branch of an if chain and read it afterward. Python allows this and 1.5 and the initial 1.6 build did not. The shorter reference had also dropped the 1.5 warning about it. The release keeps such a name when every branch that continues assigns it with the same type. The [current reference](trials/briefs/genesis.txt) states the rule. No new sessions have used that reference or compiler.

## Limits

Models were requested by family name at medium effort. Session logs were unavailable, so the exact model versions were not confirmed. Sessions were subagents run four at a time on a shared four-core container, so seconds are not comparable with the GPT trials in [study15](../study15/README.md). Two sessions per cell is too few to separate small differences from noise. The tasks are public and unchanged, and the syntax was designed after reading the 1.5 submissions, so other tasks are needed to show that the changes generalize.

[generation.json](generation.json) holds individual outcomes. To run a round, follow the [trial instructions](../study15/trials/README.md) with study16 paths. The `fresh` option selects the reference used in the initial round.

Native timings were not repeated. The compiler emits identical LLVM IR to 1.5 for all 19 applications.
