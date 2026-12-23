# Genesis 1.5 Evals generation trials

The [four original tasks](briefs/tasks.txt) share 43 deterministic checks.
Use the [guided reference](briefs/genesis.txt) for the release comparison.
The earlier [fresh reference](briefs/fresh.txt) changes only the Genesis instructions.
Python receives the line `Python 3.12 CLI` in both rounds.

## Run a timed batch

Use Python 3.12. Copy only the launcher and briefs to a new participant workspace.
Keep the scorer, repository, results and previous submissions outside agent access.
Record any previous exposure to these now-public tasks.

```sh
# From the Genesis root
mkdir /tmp/trial
cp -r study15/trials/{start.py,briefs} /tmp/trial/
```

Give each fresh session this prompt, changing the path, wave and language as needed.

> Timed one-shot coding trial. First and only discovery command: `cd /tmp/trial && python3 start.py a genesis`. Read that brief, then write all four requested programs as quickly and correctly as possible in ONE shell tool call using heredocs with absolute paths in the indicated directory. No other reads, tests, revisions, or agents. Finish with 'submitted'.

Use two independent waves per model with separate `genesis` and `python` sessions.
The original waves were a/b for GPT-6.2 Sol Medium, c/d for GPT-6.1 Sol Medium
and e/f for GPT-6 Luna Max. Use a separate workspace per session to prevent leaks.
Append `fresh` to the launcher command for the earlier round.
The launcher sets no generation time, token or dollar cap.

## Freeze and score

Run from the Genesis root on the original filesystem before copying any files.
Freeze records the interval from brief delivery to the last write, plus source
hashes in the batch's event.json. Scoring executes participant code. Use an
isolated environment for untrusted submissions.

```sh
python3 study15/trials/freeze.py /tmp/trial/a/genesis
python3 -B study15/trials/score.py /tmp/trial/a/genesis genesis
```

For Python, replace both occurrences of `genesis` in the score command with
`python`. The scorer also accepts `cpp`, `rust` and `ts` with their respective
toolchains. Genesis uses the [normal build](../../README.md) with mandatory proofs.
Compilation (60 s limit per program) and checks (12 s each) are outside generation time.
Report model, effort, seconds, solved programs and passed checks. The scorer exits
nonzero for any failure and uses zero-based case indices.

| CLI | Checks | Coverage |
|---|---:|---|
| cost | 7 | Bounds, rounding, 20,000 records |
| plan | 20 | Selection order, invalid IDs, wave limits |
| paired | 11 | Both metric directions, duplicates, missing data |
| history | 5 | Transition matrix, interleaved jobs, 50,000 events |

[cases.py](cases.py) regenerates the original synthetic inputs with seed 1181.
[checks.json](checks.json) pins SHA-256 digests of each input and expected output
from the Evals reference at `f6c9d31610cb88439f2492268de6ce9a3980b326`.
The original JSON output array hashed to
`148b892f89211e54a46788a97569203627924386faf4d3ab708c0f57c41186b2`.
The scorer checks input integrity and accepts exact output with one optional
trailing LF. No private site checkout is needed.
