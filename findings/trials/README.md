# Programs, scores and times of the Genesis 1.5 and 1.6 trials

How the programs of 56 Opus and Sonnet sessions scored in seven rounds, and how long they took. The tables and their discussion are in [study16](../../study16/README.md). The [summary of all experiments](../README.md) puts them in context.

| Folder | Round | Tasks and checks |
|---|---|---|
| [1.5](1.5) | Genesis 1.5, original tasks, with its own [report](1.5/results.md) | [study15/trials](../../study15/trials) |
| [1.6](1.6) | First version of 1.6, same tasks | [study16/trials](../../study16/trials) |
| [1.6-unseen](1.6-unseen) | First unseen tasks | [study16/unseen](../../study16/unseen) |
| [1.6-round2](1.6-round2) | Second unseen tasks | [study16/round2](../../study16/round2) |
| [1.6-round3](1.6-round3) | Third unseen tasks | [study16/round3](../../study16/round3) |
| [1.6-loop](1.6-loop) | Compile and fix | [study16/loop](../../study16/loop) |
| [1.6-edit](1.6-edit) | Change requests | [study16/edit](../../study16/edit) |

- `sessions/WHO-LANGUAGE/event.json` has the times and the SHA-256 hash of each program, where the round recorded them. In the last two rounds `tries.jsonl` lists every build and run of the session. Sessions a and b are Opus, c and d Sonnet.
- The same folder holds the four programs of the session as submitted, `.gen` or `.py`. They are unchanged records, including those that were rejected or failed. Don't show them to participants of later trials on the same tasks.
- `scores` holds the output of the scorer.

These files are records. Don't edit or reformat them.
