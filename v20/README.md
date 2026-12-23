# Experiment: Genesis for ordinary Python

Opus and Sonnet took about three times as long to write Genesis 1.6 as Python, and further syntax changes did not close the gap. This experiment drops the new syntax. It compiles the Python the models already write to a native program, and proves what it can about it on the way. Genesis 1.6 and its launcher are unchanged.

```sh
sudo apt-get install g++-14 libgmp-dev      # Python 3.13 is also needed to run the compiler
./genesis20 build program.py -o program
./genesis20 run program.py -- arguments
./genesis20 prove program.py                # list what is checked at run time
./genesis20 build --strict program.py       # refuse anything not proved or handled by except
```

## What it guarantees

Types are inferred for the whole program. Each step that could raise an error (an index, a key, a division, `int()`, unpacking and so on) is then proved safe, covered by an `except` in the source, or compiled with a check that stops the program with the file, line and Python's error type.

This is weaker than Genesis 1.6, which refuses anything unproved. Achita approved run-time checks for this experiment only. A loop that is not proved to end is reported by `prove` but still built, so an endless loop is not caught. A program outside the supported subset is refused with the line and the reason.

## Results

| Programs | Build | Runs compared with CPython | Different |
|---|---:|---:|---:|
| 112 written by Opus and Sonnet in earlier trials | 112 | 5,848 | 2 |
| 32 written by new sessions for [new tasks](../study20/fresh/tasks.txt) | 12 | 580 | 0 |

The compiler was developed against the first set, so only the second one shows how it handles unfamiliar programs. It was committed at 65635ea before those sessions started. They were asked for ordinary Python and were not told about Genesis. The 20 refusals all come from missing features: `re` (5), `statistics` (4), `decimal` (4), `match` (4) and `operator` (3). Only the first missing feature in each program is counted.

Runs use the trial inputs and randomly damaged copies, and compare output, exit code and error text. The two differences are the wording of one `TypeError`. In the first set 2,052 steps were proved, 1,134 are checked at run time and 47 loops are not proved to end. None of the 112 would build with `--strict`.

Mean time per task over the four earlier programs for it, with 200,000 input lines and process startup included:

| Task | CPython ms | Native ms | Speedup | Genesis 1.6 ms |
|---|---:|---:|---:|---:|
| cost | 582 | 131 | 4.4x | 176 |
| history | 212 | 71 | 3.0x | 107 |
| paired | 221 | 93 | 2.4x | 104 |
| sessions | 360 | 72 | 5.0x | 126 |
| latency | 242 | 44 | 5.5x | 116 (2 of 4 programs) |
| invoice | 319 | 75 | 4.3x | 96 (2 of 4 programs) |
| standings | 274 | 80 | 3.4x | 90 |
| limiter | 268 | 65 | 4.2x | 74 |
| ledger | 182 | 47 | 3.9x | 48 |
| rooms | 233 | 49 | 4.8x | 271 |
| rank | 318 | 79 | 4.0x | 141 |

Genesis 1.6 programs were written by separate sessions for the same tasks, so their column also reflects different algorithms. The inputs are larger than the tasks specify. Four small [compute programs](../study20/compute), written for this experiment, ran 4 to 22 times as fast as CPython. A build takes about 1.5 to 5.8 seconds, compared with none for Python.

## Limits

- Not supported: `re`, `json`, `decimal`, most other modules, `match`, generator functions, decorators, inheritance, `finally`, `with`, `*args`, files, and case changes on non-ASCII text.
- Sets keep insertion order, so a program that prints an unsorted set can differ from CPython.
- Objects in reference cycles and integers beyond 63 bits are not freed before exit.
- `int()` has no 4,300-digit limit.
- The compiler is written in Python and uses GCC, not the LLVM backend of 1.6.

## Code

| Concern | File |
|---|---|
| Command line and reports | [genesis.py](genesis.py) |
| Name resolution | [scope.py](scope.py) |
| Types | [types_.py](types_.py) |
| Known facts and bounds | [facts.py](facts.py) |
| Inference and proof obligations | [infer.py](infer.py), [calls.py](calls.py) |
| Generated C++ and its runtime | [emit.py](emit.py), [rt.hpp](rt.hpp) |

Run `python3 v20/test.py` for the tests. To repeat the comparisons:

```sh
python3 study20/corpus.py OUT study20/fresh/programs/*/*.py
python3 study20/compare.py OUT
python3 study20/bench.py OUT SUBMISSIONS    # needs the earlier trial submissions built into OUT
```

Set `GENESIS_CXXFLAGS="-DPARANOID -fsanitize=address,undefined"` to keep every check and abort if a proved one fails. 28 of the earlier programs passed 1,462 runs this way.
