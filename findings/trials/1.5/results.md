# Opus and Sonnet trial of Genesis 1.5

Run 2026-12-22 (Toronto time) at commit ea99d5e with the guided brief and 43 checks in study15/trials. One write per session, no compiling, tests or revisions.

| Session | Model requested | Language | Seconds | Programs | Checks | Source bytes |
|---|---|---|---:|---:|---:|---:|
| a | Opus | Genesis | 26.04 | 4/4 | 43/43 | 2635 |
| b | Opus | Genesis | 29.93 | 4/4 | 43/43 | 2532 |
| a | Opus | Python | 15.16 | 4/4 | 43/43 | 4645 |
| b | Opus | Python | 14.61 | 4/4 | 43/43 | 4149 |
| c | Sonnet | Genesis | 19.07 | 4/4 | 43/43 | 2694 |
| d | Sonnet | Genesis | 19.84 | 4/4 | 43/43 | 2779 |
| c | Sonnet | Python | 14.99 | 4/4 | 43/43 | 4953 |
| d | Sonnet | Python | 14.07 | 4/4 | 43/43 | 4976 |

Mean seconds: Opus 27.98 Genesis, 14.89 Python (+88%). Sonnet 19.45 Genesis, 14.53 Python (+34%).

## Limits
- Models were requested by family name (Opus, Sonnet) at medium effort. Session logs were not available, so the exact 5.6 version was not independently confirmed.
- Sessions were subagents with their own standing instructions, run four at a time on a shared container. Seconds are not directly comparable with the GPT trials.
- Each session used two tool calls, as the protocol requires. The commands themselves could not be audited. The repository was on the same machine, though the prompt forbade reading it.
- The tasks are public. Two sessions per model and language is a small sample.
