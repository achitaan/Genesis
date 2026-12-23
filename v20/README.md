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

Two groups of new sessions, 2 Opus and 2 Sonnet each time, wrote ordinary Python for 8 tasks the compiler had not seen. They were not told about Genesis. The compiler was committed before each group started, so the first column is the fair measure of how it handles unfamiliar programs.

| Programs | Build at first attempt | Build now | Runs compared with CPython now | Different |
|---|---:|---:|---:|---:|
| [First group](../study20/fresh/tasks.txt), compiler 65635ea | 12 of 32 | 32 | 1,540 | 0 |
| [Second group](../study20/round2/tasks.txt), compiler c4e6eca | 16 of 32 | 32 | 1,608 | 0 |
| 112 by Opus and Sonnet from earlier trials, used for development | | 112 | 5,848 | 2 |

The programs that built at the first attempt also matched CPython on every run. "Build now" is after adding what each group needed, so it is not evidence about new programs. In the first group the missing features were `re` (5), `statistics` (4), `decimal` (4), `match` (4) and `operator` (3). In the second they were `OrderedDict`, `datetime`, `csv` and `os.path.commonprefix` (4 each). Only the first missing feature in each program is counted. Every refusal in both groups was a missing feature, and nothing suggests that a third group would not find more.

Runs use the trial inputs and randomly damaged copies, and compare output, exit code and error text. The two differences are the wording of one `TypeError`. In the 112 programs 2,048 steps were proved, 1,138 are checked at run time and 47 loops are not proved to end. None of the 112 would build with `--strict`.

The second group exposed a serious bug. When the compiler looked at one operation twice, as in `units[region][row["product"]] += n`, it could prove the second look from the success of the first and drop the check, and a missing key then read invalid memory. All proofs now have to hold on every look, and operands are evaluated in Python's order whenever one may fail. Four of the 2,052 proofs counted earlier for the 112 programs relied on this and are run-time checks again. No earlier comparison run had hit the bug.

Mean time per task over the four earlier programs for it, with 200,000 input lines and process startup included:

| Task | CPython ms | Native ms | Speedup | Genesis 1.6 ms |
|---|---:|---:|---:|---:|
| cost | 634 | 150 | 4.2x | 174 |
| history | 237 | 87 | 2.7x | 146 |
| paired | 275 | 101 | 2.7x | 148 |
| sessions | 390 | 81 | 4.8x | 171 |
| latency | 198 | 40 | 4.9x | 127 (2 of 4 programs) |
| invoice | 313 | 78 | 4.0x | 89 (2 of 4 programs) |
| standings | 266 | 86 | 3.1x | 87 |
| limiter | 292 | 69 | 4.2x | 68 |
| ledger | 224 | 55 | 4.1x | 47 |
| rooms | 277 | 59 | 4.7x | 301 |
| rank | 364 | 81 | 4.5x | 136 |

Genesis 1.6 programs were written by separate sessions for the same tasks, so their column also reflects different algorithms. The inputs are larger than the tasks specify. Four small [compute programs](../study20/compute), written for this experiment, ran 4 to 22 times as fast as CPython. A build takes about 1.5 to 5.8 seconds, compared with none for Python.

## Limits

- Not supported: `json`, `typing` beyond annotations, most other modules, inheritance, most decorators, `with`, `*args`, files, and containers that can hold themselves, such as a trie of nested dicts.
- Supported in part: `re` (patterns must be constant), `datetime` (no time zones), `csv` (reading only), `itertools`, `decimal` (28 digits), and `finally` (not when the `try` block is left by `return` or `break`).
- Sets keep insertion order, so a program that prints an unsorted set can differ from CPython.
- Objects in reference cycles and integers beyond 63 bits are not freed before exit.
- `int()` has no 4,300-digit limit.
- The compiler is written in Python and uses GCC, not the LLVM backend of 1.6.

## Code

| Concern | File |
|---|---|
| Command line and reports | [genesis.py](genesis.py) |
| Rewrites into simpler Python | [desugar.py](desugar.py) |
| Name resolution | [scope.py](scope.py) |
| Types | [types_.py](types_.py) |
| Known facts and bounds | [facts.py](facts.py) |
| Inference and proof obligations | [infer.py](infer.py), [calls.py](calls.py) |
| Generated C++ and its runtime | [emit.py](emit.py), [rt.hpp](rt.hpp) |
| Regular expressions and generators | [regex.py](regex.py), [rx.hpp](rx.hpp) |
| Decimals and fractions | [exact.hpp](exact.hpp) |
| Dates and CSV | [lib.hpp](lib.hpp) |

Run `python3 v20/test.py` for the tests, and `python3 v20/fuzz/fuzz.py SEED` to compare the library functions with CPython on random inputs. To repeat the comparisons:

```sh
python3 study20/corpus.py OUT study20/{fresh,round2}/programs/*/*.py
python3 study20/compare.py OUT
python3 study20/bench.py OUT SUBMISSIONS    # needs the earlier trial submissions built into OUT
```

Set `GENESIS_CXXFLAGS="-DPARANOID -fsanitize=address,undefined"` to keep every check and abort if a proved one fails. 32 programs from the two groups pass this way with no differences.
