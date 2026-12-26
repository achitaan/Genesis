# What the Genesis experiments found

Every experiment up to 26 December 2026, with its result and where its data is. Rounds that failed or gained nothing are listed too.

## In short

1. **A new language costs AI authors more time than it saves.** Opus and Sonnet needed 1.3 to 1.9 times as long for Genesis 1.5 as for Python, and 2.6 to 3.5 times as long for Genesis 1.6 on unseen tasks. Three rounds of better syntax didn't close the gap.
2. **The proofs didn't make programs more correct in these trials.** Python solved every task in the Opus and Sonnet rounds, so there was nothing left to gain.
3. **Compiling ordinary Python works better.** Authors who know that a native build follows had 24 of 24 programs of six new kinds built at the first attempt. All matched Python and ran 3.0 to 16.5 times as fast on large inputs.
4. **What the author knows matters more than compiler features.** On the same tasks, 32 of 32 programs built when the author was told and 14 of 32 when not. After many rounds of features, 26 of 48 programs by authors who weren't told build on new tasks.
5. **Every build should be compared with Python.** Some builds were wrong without any error. Comparing builds with Python on one typical input caught 13 of 13 wrong builds. This check is now on by default, and a program that can't be native runs with Python.

## Genesis as its own language

### Releases 0.4 to 1.5

These studies are older and used GPT models. Most have one to four sessions per model and language, so small differences mean little.

| Release | Result | Data |
|---|---|---|
| 0.4 to 0.6 | 15.5% fewer source tokens than the classic syntax. Python was written fastest. Speed was about that of Rust | [performance](../performance/README.md) |
| 0.7 | Five small programs written in 3.8 s against 8.3 s for Python, with built-ins made for these tasks | [study07](../study07/README.md) |
| 0.8 | Python was written faster in both rounds, and Rust ran faster overall | [study08](../study08/README.md) |
| 0.9 | Written in 10.2 s against 11.5 s. Faster than Rust on 7 of 10 workloads in both passes | [study09](../study09/README.md) |
| 1.0 | Written in 33.6% less time than Python. Less time and memory than Rust in 10 of 10 cases | [study10](../study10/README.md) |
| 1.1 | Third of five languages in writing time. Faster than Rust on 7 of 10 cases | [study11](../study11/README.md) |
| 1.2 | About 71% less memory for paired metrics, still slower than Rust there | [study12](../study12/README.md) |
| 1.3 | Less memory than Rust in all 18 comparisons. Paired metrics took more than twice Rust's time | [study13](../study13/README.md) |
| 1.4 | Faster than Rust in 15 of 18 comparisons. No general advantage in writing time | [study14](../study14/README.md) |
| 1.5 | Faster than Rust in 16 of 18 comparisons. In the last trial 21 of 24 Genesis programs passed, and 24 of 24 in Python | [study15](../study15/README.md) |

### Opus and Sonnet, Genesis 1.5 and 1.6

Eight sessions per round, two for each model and language, with four programs each. The ratio is Genesis time divided by Python time. Python solved every program in every round. The full tables are in [study16](../study16/README.md).

| Round | Ratio, Opus | Ratio, Sonnet | Genesis programs that passed | Data |
|---|---:|---:|---:|---|
| 1.5, original tasks | 1.9 | 1.3 | 16 of 16 | [1.5](trials/1.5) |
| 1.6, same tasks, shorter guide | 1.6 | 1.6 | 14 of 16 | [1.6](trials/1.6) |
| Unseen tasks | 3.5 | 2.8 | 13 of 16 | [1.6-unseen](trials/1.6-unseen) |
| Round 2, looser number limits | 2.9 | 2.6 | 11 of 16 | [1.6-round2](trials/1.6-round2) |
| Round 3, more arithmetic functions | 3.1 | 3.1 | 16 of 16 | [1.6-round3](trials/1.6-round3) |
| Compile and fix, harder tasks | 3.8 | 2.9 | 16 of 16 | [1.6-loop](trials/1.6-loop) |
| Change requests | 4.2 | 3.8 | 15 of 16, see below | [1.6-edit](trials/1.6-edit) |

- **Shorter code wasn't faster to write.** Genesis source was 28 to 42% shorter in rounds 2 and 3 and took about three times as long.
- **The proofs caught no error** in a submitted program. The compiler rejected eight programs in the unseen tasks and round 2, seven of them because a number range or a division couldn't be proved.
- **The one failure in the change requests was the compiler's.** It crashed while building a correct program. That round also exposed checks of up to 49 seconds. Both are fixed.

After this, further syntax rounds were stopped.

## Ordinary Python, compiled (v20)

This experiment keeps Python and changes the compiler. Achita allowed checks at run time where a proof isn't possible. That holds for this experiment only. The long version is [v20/README.md](../v20/README.md), and all programs, inputs and results are in [study20](../study20).

### Adding features, round after round

In every round, new sessions wrote programs for new tasks without being told about the compiler. "First attempt" uses the compiler as it was before the round.

| Round | Programs built at first attempt | What it showed | Data |
|---|---:|---|---|
| Small tools, rounds 1 to 3 | 12, 16 and 29 of 32 | The rise in round 3 is mostly easier tasks: the version before builds 22 of the same 32 | [fresh](../study20/fresh), [round2](../study20/round2), [round3](../study20/round3) |
| Longer programs, sets 1 to 4 | 0, 0, 5 and 1 of 16 | **Failed.** What one set needs does little for the next. Three silent errors found | [longer](../study20/longer), [2](../study20/longer2), [3](../study20/longer3), [4](../study20/longer4) |
| Sets 5 to 7, after practice programs | 8, 11 and 12 of 16 | Practice helped in sets 5 and 6, and not in 7 | [5](../study20/longer5), [6](../study20/longer6), [7](../study20/longer7) |
| Sets 8 to 13 | 10, 12, 9, 11, 12 and 11 of 16 | **Levelled off.** Only set 9 gained over the version before. In set 11 the new version was worse by one program | [8](../study20/longer8), [9](../study20/longer9), [10](../study20/longer10), [11](../study20/longer11), [12](../study20/longer12), [13](../study20/longer13) |
| Set 14, fewer wrong builds | 11 of 16, 7 of them right | **No gain:** exactly the results of the version before | [14](../study20/longer14) |

Over sets 8 to 14, 13 of the 76 first builds were wrong, four of them without an error.

Practice programs, not evidence about new tasks: [5](../study20/practice5), [6](../study20/practice6), [7](../study20/practice7), [8](../study20/practice8), [9](../study20/practice9), [10](../study20/practice10), [11](../study20/practice11), [12](../study20/practice12), [13](../study20/practice13), [14](../study20/practice14).

### Changing the way of working instead

| Experiment | Result | Data |
|---|---|---|
| Builds that check themselves, set 15 | The check refuses 13 of 13 earlier wrong builds and none of 63 right ones. Only 7 of 16 new programs built, but new sessions fixed the other 9 with small edits | [longer15](../study20/longer15) |
| Telling the author, sets 16 and 17 | **32 of 32 built when told, 14 of 32 when not**, with equal correctness | [16](../study20/longer16), [17](../study20/longer17) |
| One change to finished programs | 32 of 32 built in both groups. Building added 55% to the time, 19% after builds were made faster | [edits](../study20/edits), [again](../study20/edits/again) |
| Eight changes in a row | Building each time: 63 of 64 versions. Not told: 47 of 64, and 4 of 8 programs at the end. Building took 53% more time | [series](../study20/series) |
| The same, builds in the background | Waiting fell from 6.1 to 0.8 minutes per session | [background](../study20/series/background) |
| The same, a new author for every change | 32 of 32 versions built, against 14 of 32 | [relay](../study20/series/relay) |
| Programs with options and files | **Weak at first:** 6 of 16 at the first attempt, even when told. After closing the gaps 16 of 16 on new tasks | [files](../study20/files), [files2](../study20/files2) |
| Programs of several files | 15 of 16 built, against 8 of 16 when not told | [several](../study20/several) |
| Eight changes to those | 64 of 64 versions built | [series](../study20/several/series) |
| Speed of text and files | Median over 48 programs rose from 2.7 to 3.7 times Python. The first set of changes alone gained only 1.17 times on programs it wasn't tuned for | [speed](../study20/speed) |
| Clean test, six new kinds of programs | Told: 24 of 24 built, 0 of 960 runs differ, 3.0 to 16.5 times Python. Not told: 12 of 24 built, one of them silently wrong | [mixed](../study20/mixed) |
| One more round of features, authors not told | 26 of 48 built, 18 with the version before. A real but small gain, so features were stopped here | [untold](../study20/untold), [results](../study20/untold/results.json) |
| Check and fallback by default | The same 48 programs all run: 19 native and 29 with Python. 1,913 of 1,920 runs match and the rest stop with an error | [What a build says](../v20/README.md#what-a-build-says) |

### Tried and dropped

- **Cython as the fallback.** It built all 16 programs of set 4, but 12 ran slower than plain Python.
- **Refusing every step that can never succeed** as a way to prevent wrong builds. It catches older cases and made no difference on new tasks (set 14).
- **More features for authors who don't know about the build.** Each new set of tasks needs something that no earlier set used.

## What these numbers can't show

- Most rounds have two to four sessions per group. Differences in time of 10 or 20% are within chance.
- Models were asked for by family name. Their exact versions weren't confirmed.
- All programs use the standard library only. Nothing with third-party packages, networks or windows was tried.
- Every round has different tasks, so a change between rounds may come from the tasks. Where an older compiler was run on the same programs, that comparison is the fair one.
- Most sessions were shown the index of this project's notes at their start, so even authors who weren't told may have known that such a compiler exists. Where the commands were searched afterwards, none opened the notes. Not every round was searched. [v20/README.md](../v20/README.md) says which.

## Raw data

- [trials](trials/README.md): scores, times and program hashes of the 1.5 and 1.6 rounds with Opus and Sonnet. The submitted programs themselves aren't included.
- [session-times](session-times/README.md): when sessions handed in, built and waited in the Python rounds.
- [study20](../study20): tasks, programs, inputs and results of the Python rounds.
- Full transcripts of the sessions aren't in the repository.
