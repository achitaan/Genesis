# Experiment: Genesis for ordinary Python

Opus and Sonnet took about three times as long to write Genesis 1.6 as Python, and further syntax changes did not close the gap. This experiment drops the new syntax. It compiles the Python the models already write to a native program, and proves what it can about it on the way. Genesis 1.6 and its launcher are unchanged.

```sh
sudo apt-get install g++-14 libgmp-dev      # Python 3.13 is also needed to run the compiler
./genesis20 build program.py -o program                                  # native if it does what Python does, otherwise it runs with Python and the build says why
./genesis20 build --sample input.txt program.py                          # the same, with typical input for the check. Give some if you can
./genesis20 build --case FOLDER program.py                               # the same for a program with options and files, see below
./genesis20 build --no-fallback --sample input.txt program.py            # refuse the program instead of letting Python run it
./genesis20 build --no-check program.py                                  # don't compare the build with Python
./genesis20 build --strict program.py                                    # refuse anything not proved or handled by except
./genesis20 build --sample input.txt --same-as original.py edited.py     # for an edited copy: refuse it unless it does what the original does
./genesis20 build --background --sample input.txt program.py             # return at once and build in the background
./genesis20 run program.py -- arguments                                  # not checked
./genesis20 prove program.py                                             # list what is checked at run time
./genesis20 wait program.py                                              # wait for it; succeeds only if the program as it is now is built
```

A program may be split over several files. Name the main one, and the compiler follows the imports to the other files and packages of the program.

A program is much more likely to build if its author knows that a build follows. This was enough in two tests: "The compiler does not support everything in Python. The usual cure is plainer code for that step."

## What it guarantees

Types are inferred for the whole program. Each step that could raise an error (an index, a key, a division, `int()`, unpacking and so on) is then proved safe, covered by an `except` in the source, or compiled with a check that stops the program with the file, line and Python's error type.

This is weaker than Genesis 1.6, which refuses anything unproved. Achita approved run-time checks for this experiment only. A loop that is not proved to end is reported by `prove` but still built, so an endless loop is not caught. A program outside the supported subset is refused with the line and the reason.

## What a build says

Every build is compared with Python, and a program that can't be native runs with Python. Both are on without an option, so a build always tells which of the two it is:

| Last line of the build | Meaning |
|---|---|
| `native, matches Python on 657 inputs, 298 of 326 lines reached` | A native program. The check compared it with Python on your input and on inputs made from it |
| the same, with `No typical input was given` | Also native, but every input was made up. Such a check found only 6 of 13 wrong builds, against 13 of 13 with one typical input |
| `native, not checked against Python` | Built with `--no-check`, or on a system that can't keep the runs inside their own folder |
| `NOT NATIVE: program runs with Python, for the reason above` | The compiler refused the program, or the build differed from Python. The file runs the unchanged source with the installed Python: it behaves as before, nothing about it is proved, and it is no faster |

- A program is native or runs with Python as a whole. No part of a native program is handed to Python while it runs. A native program that reaches an unsupported step on an input the check did not try stops with status 70 and says so.
- A build that ends with `NOT NATIVE` has status 0. Scripts that need a native program use `--no-fallback`, which gives status 1 and leaves no new program. `--strict` and `--same-as` do that by themselves. A program with a syntax error is refused in any case.
- The check runs the program many times. It starts only after the compiler has accepted the program, which rules out programs that start others or use the network, and it runs each input in an empty folder outside of which nothing can be changed. Where the system can't ensure the latter, the check is left out unless `--check` asks for it, and the build says so.
- `wait` also reports earlier builds in the background that are not native.

On the 48 programs of the [last round](#one-more-round-for-authors-who-dont-know-about-the-build), whose authors did not know that a build follows, on 40 cases each:

| | Native | With Python | Runs that match Python |
|---|---:|---:|---:|
| With three typical cases for the check | 19 | 29 | 1,913 of 1,920 |
| Without any | 22 | 26 | 1,898 of 1,920 |

All runs that don't match stop with status 70 and the reason. All 22 native builds without cases said that no typical input was given. In three programs that were timed, the check adds 2 to 4 seconds to builds of 11 to 33 seconds.

The sections below were written while both were options, `--check` and `--fallback`. These still exist.

## Results

Three groups of new sessions, 2 Opus and 2 Sonnet each time, wrote ordinary Python for 8 tasks the compiler had not seen. They were not told about Genesis. The compiler was committed before each group started, so the first column is the fair measure of how it handles unfamiliar programs.

| Programs | Build at first attempt | Build now | Runs compared with CPython now | Different |
|---|---:|---:|---:|---:|
| [First group](../study20/fresh/tasks.txt), compiler 65635ea | 12 of 32 | 32 | 1,540 | 0 |
| [Second group](../study20/round2/tasks.txt), compiler c4e6eca | 16 of 32 | 32 | 1,608 | 0 |
| [Third group](../study20/round3/tasks.txt), compiler d7cfe01 | 29 of 32 | 32 | 1,592 | 0 to 4 |
| [Longer programs](../study20/longer/tasks.txt), compiler 1066fc6 | 0 of 16 | 16 | 1,332 | 0 |
| [Second set of longer programs](../study20/longer2/tasks.txt), compiler 04add5c | 0 of 16 | 16 | 1,124 | 0 |
| [Third set of longer programs](../study20/longer3/tasks.txt), compiler be1f38f | 5 of 16, 4 of them correct | 16 | 1,088 | 0 |
| [Fourth set of longer programs](../study20/longer4/tasks.txt), compiler 7d53e89 | 1 of 16 | 16 | 1,088 | 0 |
| [Fifth set of longer programs](../study20/longer5/tasks.txt), compiler b32da97 | 8 of 16 | 16 | 1,072 | 0 |
| [Sixth set of longer programs](../study20/longer6/tasks.txt), compiler 745ae80 | 11 of 16 | 16 | 1,072 | 0 |
| [Seventh set of longer programs](../study20/longer7/tasks.txt), compiler 46a16fa | 12 of 16 | 16 | 1,072 | 0 |
| [Eighth set of longer programs](../study20/longer8/tasks.txt), compiler da6ea77 | 10 of 16, 9 of them correct | 16 | 1,072 | 0 |
| [Ninth set of longer programs](../study20/longer9/tasks.txt), compiler 7fdd7ca | 12 of 16, 8 of them correct | 16 | 1,072 | 0 |
| [Tenth set of longer programs](../study20/longer10/tasks.txt), compiler 5a4a234 | 9 of 16 | 16 | 1,072 | 0 |
| [Eleventh set of longer programs](../study20/longer11/tasks.txt), compiler e318ab8 | 11 of 16, 10 of them correct | 16 | 1,072 | 0 |
| [Twelfth set of longer programs](../study20/longer12/tasks.txt), compiler 4439017 | 12 of 16, 11 of them correct | 16 | 1,744 | 0 |
| [Thirteenth set of longer programs](../study20/longer13/tasks.txt), compiler 36447db | 11 of 16, 9 of them correct | 16 | 1,072 | 0 |
| [Fourteenth set of longer programs](../study20/longer14/tasks.txt), compiler 0fd4b97 | 11 of 16, 7 of them correct | 11 | 737 | 0 |
| [Fifteenth set of longer programs](../study20/longer15/tasks.txt), compiler 69cc3d4 | 7 of 16, all correct; 16 after small edits by new sessions, see below | 7 | 469 | 0 |
| [Sixteenth set of longer programs](../study20/longer16/tasks.txt), compiler 5bce4f1, authors who knew that a build comes next | 16 of 16, all correct | 16 | 1,072 | 0 |
| The same tasks, authors who did not know | 8 of 16, all correct | 8 | 536 | 0 |
| [Seventeenth set of longer programs](../study20/longer17/tasks.txt), compiler 0d8cc94, authors who knew | 16 of 16, all correct | 16 | 1,072 | 0 |
| The same tasks, authors who did not know | 6 of 16, all correct | 6 | 402 | 0 |
| [Changes to the 32 told programs](../study20/edits), compiler 0d8cc94, made by sessions that had to build them | 32 of 32 | 32 | 800 | 0 |
| The same changes, by sessions that knew nothing of a build | 32 of 32 | 32 | 800 | 0 |
| [Eight changes in a row to two programs](../study20/series), compiler 6c7570c, by sessions that built each version | 63 of 64 | 64 | 1,024 | 0 |
| The same changes, by sessions that knew nothing of a build | 47 of 64 | 47 | 752 | 0 |
| [Programs of several files](../study20/several/tasks), compiler 83571b9, authors who knew | 15 of 16 | 16 | 640 | 0 |
| The same tasks, authors who did not know | 8 of 16 | 13 | 520 | 0 |
| [Eight changes in a row to two programs of several files](../study20/several/series), compiler 66ed7ec, by sessions that built each version | 64 of 64 | 64 | 1,024 | 0 |
| The same changes, by sessions that knew nothing of a build | 58 of 64 | 64 | 1,024 | 0 |
| 112 by Opus and Sonnet from earlier trials, used for development | | 112 | 5,848 | 0 |

A separate session invented the third set of tasks from a short brief that named earlier topics to avoid and did not mention the compiler. The version of the compiler from before this round (b5a73f7) builds 22 of the same 32 programs. So the new features account for 7 more programs, and the rest of the rise from 16 comes from tasks that suit the compiler better.

The longer programs are the first test beyond small tools: a scripting language, a version control system, a harbor simulation and a typesetter, 334 to 915 lines each and 7,833 in all. None built at the first attempt. The features that small tools use were not the ones that structured programs use. These rely on dispatch by class or by method name, tables of functions that take different arguments, one attribute on several classes, exception classes that share code, `match` over a syntax tree, and classes passed as arguments. Each program needed several of these, so counting only the first refusal understates the gap. All 16 build now, but they were used to develop these features, so only new longer programs can show how much of the gap is closed.

They also exposed three bugs that gave wrong output without an error, all in the versions before this one:

- Assigning to an item of a dictionary returned by a call, as in `scope.find(name)[name] = value`, changed a copy when finding the item could fail.
- `type(x)` in a static method was taken for the type of the class, as if `x` were `self`.
- A module constant used as a field default could be read as zero when the object was made inside a function.

The earlier comparisons had not hit them. [item_of_call.py](programs/item_of_call.py) and [defaults.py](programs/defaults.py) now guard them. The four sessions' programs give identical output on all 165 inputs in [inputs.py](../study20/longer/inputs.py), so the inputs also check the programs against each other.

The second set of longer programs, a spreadsheet, a stock exchange, a chess referee and a firewall simulator, 383 to 831 lines each and 9,571 in all, asks how much of that gap was closed. Again none of the 16 built at the first attempt, so programs of this size still need features the compiler has not met before: classes that extend a named tuple, bound methods and `print` passed as values, tables of methods with optional arguments, generators returned from functions, and several more in each program. All 16 build now. That again says nothing about new programs. The four sessions' programs agree on all 113 inputs in [inputs.py](../study20/longer2/inputs.py) except for one firewall program on 2 of them, which reads the task differently.

The third set is a table store with a query language, a logic circuit simulator, a telephone switchboard and a chemistry calculator, 335 to 697 lines each and 7,120 in all. Before it, the compiler was broadened with common Python in general, not only with what earlier programs had needed. Five of the 16 built at the first attempt. Four of those match CPython on every run. The fifth, a switchboard, stopped with a false `TypeError` in 61 of 68 runs, because a method with `*members` in a table lost its extra arguments. The version from before that work (97f17aa) builds 3 of the same 16, and 2 are correct. So broad work moved the rate from 2 to 4 of 16, and most new programs of this size still need a feature the compiler lacks. The four sessions' programs agree on all 104 inputs in [inputs.py](../study20/longer3/inputs.py).

What the other 11 needed is now supported in general form: counters with any numbers, more library modules, classes based on `dict` and `list`, `yield` in an exception handler, builtins as values, and unpacking tuples of different shapes. Two fallbacks are new. If the types of a small function don't fit all its calls, each call gets its own copy. If types keep growing, they are folded into one type that contains itself.

The fourth set is a memory manager, a family register, a tool for regular languages and a program for sound changes in words, 330 to 808 lines each and 7,291 in all. Only one of the 16 built at the first attempt, and it matches CPython. The version from before the third set (be1f38f) builds none. Ten of the 15 refusals had one cause: a regular expression passed to a function, which was not supported. So the first-attempt rate over the four longer sets is 0, 0, 5 and 1 of 16. **It is not climbing steadily.** Each new subject still brings a common feature that the compiler lacks, and adding what one set needs does little for the next. The four sessions' programs agree on all 104 inputs in [inputs.py](../study20/longer4/inputs.py).

With `--fallback` added to the compiler that was frozen for this set, all 16 programs run and match CPython in 1,088 runs. Only one of them is native, so this makes the tool usable on any program but says nothing about the compiler. The table counts native builds only. [Cython](https://cython.org) 3.3.2 was tried as a faster fallback. It builds all 16 unchanged with no differences, but without type declarations 12 of the 16 run slower than CPython (0.35 to 1.6 times its speed, median 0.5), so it is not used.

For the fifth set the method changed. New sessions first wrote a practice set of 48 varied programs ([practice5](../study20/practice5), 14,917 lines). The compiler built 18 of them unchanged and 16 were correct. After the missing features were added in general form, 40 of the 48 build and match CPython on their sample inputs. The other 8 need features left out for now, such as `ipaddress`, `cmd.Cmd`, `inspect.signature` and using the value of `yield`.

Then came the unseen test: a repeating calendar, polynomial algebra, ranked-choice elections and a word-tile game, 265 to 486 lines each and 5,393 in all. They are shorter than the earlier sets, so the comparison over time is not exact. **Eight of the 16 built at the first attempt and all 8 match CPython.** The version from before the practice set (014ab73) builds 5 of the same 16, all correct, so the practice set accounts for 3 more and the rest of the rise from 1 comes from the tasks. The other 8 needed `datetime.time` and `datetime.combine`, a method of the program named `day` next to dates, keyword arguments from a dictionary for a class method, and `pow()` on values of several types. The four sessions' programs agree on all 100 inputs in [inputs.py](../study20/longer5/inputs.py).

The sixth set repeats that method. A second practice set of 48 new programs ([practice6](../study20/practice6), 16,761 lines) came first. The compiler built 15 of them unchanged, and 42 build and match CPython after general fixes. The other 6 need time zones (2), `ipaddress`, the `ast` module, iterators stored in objects, and `complex`.

The unseen test is a calculator for physical units, insurance claims, rovers on a grid and split screen panes, 345 to 504 lines each and 6,528 in all. **Eleven of the 16 built at the first attempt and all 11 match CPython in 737 runs.** The version from before the practice set (d7c3138) builds 8 of the same 16, and 7 of those are correct. So the practice set accounts for 3 or 4 more, as in the round before. The first-attempt rate over the six longer sets is 0, 0, 5, 1, 8 and 11 of 16. The other 5 needed only two things: a type such as `str` or `object` as a default value (3 programs), and `min` or `max` held in a variable and called with `key=` (2). The four sessions' programs agree on all 100 inputs in [inputs.py](../study20/longer6/inputs.py), except one claims program that prints `duplicate ID` literally where the others put the actual ID.

The seventh set follows a third practice set of 48 new programs ([practice7](../study20/practice7), 16,038 lines). The compiler built 20 of them unchanged, and 45 build and match CPython after general fixes. The 140 or so small probes written along the way brought in several base classes, IP addresses, time zones, URLs, `random`, `struct`, `hasattr` and `__getattr__`, `NotImplemented`, hooks for `json`, and `yield` inside `try` with `finally`.

The unseen test is a knitting pattern simulator, a theatre lighting desk, sequence charts in text and an escape room solver, 361 to 487 lines each and 6,747 in all. **Twelve of the 16 built at the first attempt and all 12 match CPython in 804 runs. The version from before this round (d9ef2e4) builds the same 12, so this round's work did not help on these tasks.** The rate over the seven longer sets is 0, 0, 5, 1, 8, 11 and 12 of 16, but the last step says nothing about progress. The other 4 are all by one Opus session and needed only two things: `reconfigure` called on `sys.stdin` and `sys.stdout` in a loop, and a module constant as the default of a dataclass field when the fields come from a dictionary. The four sessions' programs agree on all 100 inputs in [inputs.py](../study20/longer7/inputs.py), except one knitting program that differs on 2 of them.

### The eighth to thirteenth sets

Six more rounds followed the same method, with four new tasks in each unseen test and 28 new practice programs (24 in the first) before most of them. Every compiler was committed before the sessions started, and the control is an earlier version on the same 16 programs.

| Set | Tasks | Lines | Built / correct at first attempt | Control built / correct |
|---|---|---:|---:|---:|
| Eighth | melodies, railway, mosaics, museum | 6,390 | 10 / 9 | 10 / 9 |
| Ninth | type inference, binary messages, terrain, card tricks | 9,446 | 12 / 8 | 9 / 6 |
| Tenth | twisty puzzle, land survey, text editor, hotel | 10,661 | 9 / 9 | 9 / 9 |
| Eleventh | knitting, dice, beams, arena | 9,540 | 11 / 10 | 12 / 11 |
| Twelfth | juggling, paper folding, coats of arms, card patience | 8,785 | 12 / 11 | 12 / 11 |
| Thirteenth | braids, falling blocks, mobiles, braille | 9,234 | 11 / 9 | 11 / 9 |

**The first-attempt rate has levelled off.** Over the thirteen sets it is 0, 0, 5, 1, 8, 11, 12, 10, 12, 9, 11, 12 and 11 of 16. In five of the last seven rounds the control builds as many programs as the new version, and in the eleventh one more, because a change of that round refused `key=len`. Only in the ninth did a round clearly help on the tasks that followed it. The practice sets, which are shorter and use more of the library, did improve: 11 of 24, then 14, 19, 18, 18, 23 and 25 of 28 built unchanged. The refusals that remain have little in common. Each program tends to need one thing that no program before it used.

Of the 65 programs in these six sets that built at the first attempt, 56 are correct. Seven of the other nine stop with an error that Python does not give. **Two printed wrong output without an error**: a mosaic solver in the eighth set on 21 of 67 inputs, and a knitting program in the eleventh on 63 of 67. All 16 programs of each set match CPython after the fixes, and all 208 longer programs were rebuilt with the version before the last speed fix and compared again without a difference. After that fix, the 96 programs that it can affect were rebuilt and compared once more, also without a difference. The 112 oldest programs were last compared at e318ab8.

New in these rounds: reading and writing files, `argparse`, `pathlib`, `array`, `io.BytesIO`, `blake2`, `send` to generators, `itertools.tee`, flags and aliases in enums, `__exit__` with its arguments, conditional fields, defaults computed when a function is defined, and functions with keyword arguments as values in more places.

New in general form after the fourth set: regular expressions chosen or put together at run time, `getattr` and `setattr` with field names, `cached_property` on dataclasses, methods taken from their class such as `frozenset.union`, and `index` and `count` on a value that may be a tuple or text.

### The fourteenth set: fewer wrong builds, not more features

The fourteenth round added no features. Its aim was that a program which builds is also right, because 9 of the 65 first builds in the six sets before it were not. **It did not work: on the new tasks the results are exactly those of the version before.**

The tasks are an assembler and debugger for a small computer, lifts in a building, picture puzzles and bookkeeping (12,246 lines, longer than any set before). The compiler was committed as 0fd4b97 first, and the control is the version before the round, 3bf2b5e.

| | Built | Correct | Stop with a false error | Wrong output without an error |
|---|---:|---:|---:|---:|
| This round | 11 of 16 | 7 | 2 | 2 |
| Control | 11 of 16 | 7 | 2 | 2 |

What the round did:

- Most of the earlier false errors have one sign in common: a step for which the compiler found that it can never succeed. Such a program is now refused with the line and the reason. With this check added to the older compilers, the five earlier programs of this kind are refused. None of the 208 longer programs that work has such a step.
- [fuzz/variants.py](fuzz/variants.py) rewrites existing programs in equivalent ways and compares the result with CPython. In the first batch 7 of 150 rewritten programs went wrong. After the fixes none of 200 in the third batch did, with fewer rewrites in each. It found that two decorators on one function ran in the wrong order, in every earlier version.

The four wrong programs of the new set have three other causes. `copy.deepcopy` also copied the members of an `Enum`, so `is` was false afterwards, and a lift simulation gave wrong times on 25 of 67 inputs. `if` on an empty dictionary view was true, which printed an extra empty line on 5 of 67. And `getattr(Class, name)` with a computed name left out the object, a false `TypeError` in two programs. The false error of that kind is not one the new check looks for. All three causes are fixed, and the 11 programs that build match CPython in 737 runs. The other five are still refused. Two need slice objects as values, and one each `pickle`, a dictionary view that is kept, and an object filled through `__dict__`.

Over sets eight to fourteen, 76 programs built at the first attempt and 63 of them are correct. Nine stop with a false error and four printed wrong output silently. A program that builds is therefore right about five times out of six, and comparing it with CPython on real inputs is still needed.

### The fifteenth set: a build that checks itself, and refusals that are quick to fix

`genesis.py build --check --sample FILE program.py` hands a build over only if it does what Python does. While the compiler works, [explore.py](explore.py) runs the program in CPython on the sample and on inputs made from it by small random changes, and keeps those that reach new lines or branches. [check.py](check.py) then runs the build on the same inputs and compares output, exit status and error. If one differs, the build is thrown away, and the shortest input that shows the difference is saved. The programs really run, each time in an empty folder, so the check is not for programs that act on other things. The check adds about a second to a build.

**It finds the wrong builds.** Of the 76 first builds in sets eight to fourteen, 13 are wrong. With one sample each, the example from the task text, the check refuses all 13 and none of the 63 right ones, on a median of about 650 inputs. Without a sample it finds only 6 of the 13, because made-up inputs reach about a third of the lines, and it says so.

The unseen test is a rewriting system for terms, a water supply, crate-pushing puzzles and records of a workshop (12,303 lines). **Only 7 of the 16 programs built at the first attempt.** All 7 are right, on the inputs of the check and in 469 separate runs, so on new programs the check has not yet had a wrong build to find. The loss is now in the refusals.

So the direction changed. Instead of supporting ever more of Python, make a refusal quick to fix: with `--same-as ORIGINAL` an edited copy is compared with the program as it was written, so an edit that changes what the program does is refused too. Three new sessions, one Opus and two Sonnet, got the nine refused programs, the reasons and the build command, but no guide and no access to the compiler.

| | |
|---|---:|
| Refused programs that build after the edits | 9 of 9 |
| Builds needed for each | 2 to 5 |
| Lines written, in programs of 602 to 890 | 2 to 6 in five programs, 16, 19, 39 and 46 in four |
| Time for a session to fix its three programs | 3 to 5 minutes |
| Separate runs against the original programs | 603, no difference |

**With that, all 16 programs of an unseen set are native and match Python without any change to the compiler, for the first time.** The sessions were told that a refusal does not always name the real cause, and that was so for four programs. In three of them `+= on a list attribute` stood for a number whose type had been mixed up with a list far away.

### The sixteenth set: authors who know that a build comes next

In every set before, the authors were not told about the compiler. This time four new sessions got the whole job: write four programs in ordinary Python, test them, then build each with `--check` and change what is refused. They were told in one paragraph that the compiler does not support everything and that plainer code is the usual cure. They got no list of what is supported. Four other sessions wrote the same tasks and were told nothing. The tasks are text templates, a job scheduler, ciphers and a lending library.

| | Told | Not told |
|---|---:|---:|
| Build at the first attempt | **16 of 16** | 8 of 16 |
| Match CPython in separate runs | all, 1,072 runs | all 8, 536 runs |
| Answers that differ from the reference programs | 3 of 400 | 4 of 400 |
| Lines | 15,313 | 14,589 |
| Time per session, for all four programs | 8 to 15 minutes, average 10.2 | 7 to 11 minutes, average 8.9 |

**The authors, not the compiler, made the difference.** The version from three rounds ago (3bf2b5e) builds the same 16. The told sessions wrote no `getattr` with computed names, no `f(*values)` and no generators, which sets eight to fifteen use 3 to 18 times in 1,000 lines, and their programs are as correct as the others. Building all four took a session 1 to 2 minutes, and 5 minutes in one case where a single build took 4. That was a search in the type inference that repeated itself. It is fixed, and the same analysis now takes 36 seconds instead of 174. Those 16 programs run 2.6 to 6.9 times as fast as in CPython, and none is slower.

### The seventeenth set: the same test again

New tasks (facts and rules, factory belts, exact matrices, school grades), eight new sessions, the same brief, and no change to the compiler. The result holds. The two sets together:

| | Told | Not told |
|---|---:|---:|
| Build at the first attempt | **32 of 32** | 14 of 32 |
| Match CPython in separate runs | all, 2,144 runs | all 14, 938 runs |
| Answers that differ from the reference programs | 9 of 800 | 9 of 800 |
| Lines | 29,974 | 29,822 |
| Average time per session, for all four programs | 10.1 minutes | 11.5 minutes |

The times say only that being told does not slow the writing much. They depend mostly on how long a session tests, and the untold group tested longer in the seventeenth set (14.0 minutes against 10.1) and shorter in the sixteenth (8.9 against 10.2). The builds themselves took the told sessions about 1.5 minutes for four programs, with a median of 21 seconds each, check included. All 32 programs run faster than in CPython: 1.7 to 11.8 times, with a median of 4.7.

What still separates this from plain Python:

- **The author has to know.** Of the programs written without that knowledge, 18 of 32 are refused. A session can fix those, see the fifteenth set, but it is a step that Python does not need.
- **Each change needs a build** of 15 to 30 seconds, and of minutes for a few programs with complicated types. Python starts at once. (Later halved, see "Shorter builds".)
- **The check is as good as its sample.** It reached a median of 96% of the lines, and at least 89%. What happens on other lines or only with much larger input is not checked.
- **Only one kind of program was tried**: new, written by Opus or Sonnet at medium effort, up to 1,500 lines, from standard input to standard output. Third-party packages, networks and windows are not supported. Later changes to finished programs are in the next section.

### Changing finished programs

Most real work is on programs that exist already. A separate session wrote [a change request](../study20/edits/changes) for each of the eight tasks of the sixteenth and seventeenth sets, such as shared locks for the job scheduler or `undo` for the matrices, with a reference solution and 200 inputs. Eight new sessions then each changed eight finished programs that another session had written. Four of them had to build each changed program natively. The other four worked only in Python and were not told about a compiler. Both groups started from the same 32 programs, which all built, because their authors had been told.

| | Native builds | Plain Python |
|---|---:|---:|
| Answers that differ from the reference programs | 4 of 800 | 4 of 800 |
| Changed programs that build at the first attempt | **32 of 32** | **32 of 32**, built afterwards |
| Builds that differ from CPython in separate runs | 0 of 800 | 0 of 800 |
| Lines added or changed per program | 113 | 115 |
| Average time per session, for all eight changes | **9.4 minutes** | **6.0 minutes** |
| Of that, building | 3.4 minutes | none |

- **Correctness is the same.** The 4 answers are the same in both groups, two each in the same two starting programs for `rules`: they report another error than the reference for a line with two mistakes.
- **Nothing was refused**, also where the author did not know about the compiler. A change seems to follow the style of the program around it. This was only seen for programs that built before.
- **The builds cost 55% more time.** They took 15 to 68 seconds each, with a median of 22, check included, on four cores that eight sessions shared. They explain the whole difference. Two of the 34 were unnecessary: a session built two programs before its change was in.
- **The changed programs run 2.1 to 12.2 times as fast as in CPython**, with a median of 4.4, on the large inputs of the earlier sets. At that speed a build of 22 seconds pays for itself once the program would have run for about 28 seconds in Python.

Four sessions per group are few, so the times are rough. The requests were precise, and each program was changed once. A long series of changes, or changes to a program whose author never knew about the compiler, was not tested.

### Shorter builds

The 32 changed programs again, before (0d8cc94) and after, on a machine with four cores. The check is included, and the inputs and the results of the builds are the same kind as before.

| | Before | After |
|---|---:|---:|
| One build at a time, median | 18.9 s | **9.9 s** |
| Fastest and slowest | 14.6 and 57.7 s | 7.5 and 40.8 s |
| All 32, one after the other | 646 s | 368 s |
| Processor time for all 32 | 1,042 s | 935 s |
| Eight builds, four at a time | 52 s | 38 s |

- **The C++ step was 80% of a build.** The runtime now produces less code for sorting, joining text and letting go of values, and g++ runs a selection of its optimizations instead of all of `-O2`. That halves its work. It also optimizes parts of the program at the same time (`-flto=auto`).
- **The analysis takes about a third less.** Some early passes searched the whole program again for each call or class. The generated code is the same for all 186 programs compared, up to names and an order that differ from run to run anyway.
- **The self-check no longer holds a build up.** It starts together with the analysis and tries up to three inputs at the same time, for the same 12 seconds of runs in total, which now pass in about 4. On the 76 first builds of sets eight to fourteen it again refuses the 13 wrong ones and none of the others.

The programs got faster as well: 1.2 times on average over the 32, with the slowest change a loss of 5%. They now run 1.7 to 13.3 times as fast as in CPython, with a median of 5.4. All 32 build at the first attempt and match CPython in 800 separate runs, 48 programs of sets eight, eleven and thirteen match in 3,216 runs, and the test suite passes.

Four of the 32 still take more than 13 seconds. The slowest, at 41 seconds, needs half of that for the analysis, because its types are worked out in three ways. The gain is largest when a build has the machine to itself, since the processor time fell by only 10%.

**The edit test again, with the faster builds** (compiler 6c7570c). The same change requests and starting programs, eight new sessions, all at the same time as before:

| | Native builds | Plain Python |
|---|---:|---:|
| Average time per session, for all eight changes | 8.2 minutes (was 9.4) | 6.9 minutes (was 6.0) |
| Of that, building | 2.0 minutes (was 3.4) | none |
| Changed programs that build at the first attempt | 32 of 32 | 32 of 32, built afterwards |
| Builds that differ from CPython in separate runs | 0 of 800 | 0 of 800 |
| Answers that differ from the reference programs | 5 of 800 | 4 of 800 |

**The extra time went from 55% to 19%, but part of that is chance.** One session in plain Python tested much longer than the others (10.2 minutes against 5.5 to 6.0). The build times are the steadier measure: 3.4 minutes became 2.0, with a median of 12 seconds a build instead of 22. Set against the average of all eight sessions in plain Python, 6.5 minutes, that is about 31% more. The four builds beyond the first of a program were repeats by choice, not refusals. The one new wrong answer is a session that does not accept `digits 007`, which the request leaves open.

### A long series of changes

A separate session wrote two series of eight [change requests](../study20/series/changes), one for the lending library and one for the facts and rules, each building on the ones before. Some take back or widen what an earlier request brought in, such as numbers that become exact fractions, or `undo` that later stops at a day. Eight new sessions took both programs through all of them. They saw the next request only after handing in the last. Four built after every change, and four worked only in Python and were not told about a compiler. Compiler 6c7570c, about 84 lines changed or added per request.

| | Native builds | Plain Python |
|---|---:|---:|
| Versions that build at the first attempt | **63 of 64** | 47 of 64, built afterwards |
| Changes one to four / five to eight | 31 of 32 / 32 of 32 | 28 of 32 / 19 of 32 |
| Programs that build after the last change | **8 of 8** | 4 of 8 |
| Builds that pass the check and differ from CPython in separate runs | 0 of 64 | 0 of 47 |
| Answers that differ from the reference programs | 4 of 1,024 | 24 of 1,024 |
| Average time per session, for all sixteen changes | **14.0 minutes** | **9.1 minutes** |
| Of that, building | 6.1 minutes | none |
| Changes one to four of both programs / five to eight | 6.7 / 6.9 minutes | 4.2 / 4.7 minutes |

- **First-try builds hold when the author builds each time.** The only refusal, a dictionary view kept in a variable, took one more build.
- **They do not hold when the author does not know.** All 8 programs still build after the first change, and only 4 after the eighth. A refused construct, such as `__new__`, stays in the program and blocks every later version. One edit was not enough to show this in the test above.
- **Correctness holds.** 4 wrong answers are the same in both groups and come from two of the starting programs. The other 20 in plain Python come from two sessions that handed in a version before their edit was in, and corrected it in the next one. Steps six to eight have no wrong answer in either group.
- **The extra time does not grow, but it is larger here: 53%.** It is 59% in the first half and 47% in the second. A change took a session in plain Python only about 34 seconds, so a build of 19 seconds weighs more. The builds are longer than in the edit test because the programs grow to 1,223 to 1,674 lines, and because every example so far is a sample for the check. One build at a time, the median goes from 9.7 seconds after the first change to 13.5 after the eighth.
- **Speed holds.** After the first change the programs run 2.7 to 6.8 times as fast as in CPython (median 3.9), after the last 4.0 to 11.1 times (median 4.7). The eighth program is not in that last number: its way to undo made it take over 20 seconds in Python, against 2.4 as a build.

The limits are as before: four sessions per group, two programs, and precise requests. One session kept both programs from start to end, so a new author for each change was not tested.

### Builds in the background

`build --background` copies the program and its samples, starts the build and returns in about 0.1 seconds. `wait` waits for the result. [background.py](background.py) keeps two promises:

- **A result counts only for the version it was built from.** The build works on its own copy, and its result carries a hash of that copy. If the program has changed since, `wait` says so and exits with status 3. The old executable is removed when a build starts, and an older build that ends late can't put its program there.
- **A failure is not lost.** `wait` prints every result that has not been shown yet, and a build that was killed counts as failed. `wait --earlier` asks only about the versions before the newest one.

The test in [test.py](test.py) covers a program edited during its build, one edited while `wait` is waiting, a refusal followed by a good version, two builds that end in the wrong order, and a killed build. The second case was wrong at first, and a review after the test below found it: `wait` could accept a program that was edited during the wait. The test below could not run into it, because no session edited during a wait.

Eight new sessions made the same two series of changes as above. In the native group, handing in a change started its build and gave out the next request at once ([next.py](../study20/series/background/next.py)), so a session was at most one change ahead of its last known result. No new request came while a build had failed, and the work counted as handed over only when the last version had passed.

| | Background builds | Plain Python | Builds that wait, earlier test |
|---|---:|---:|---:|
| Average time per session, for all sixteen changes | **8.2 minutes** | 10.9 minutes, 9.1 in the earlier test | 14.0 minutes |
| Fastest and slowest session | 8.0 and 8.4 | 8.0 and 16.7 | |
| Of that, waiting for builds | **0.8 minutes** | none | 6.1 minutes |
| Versions that build | 63 of 64 | 38 of 64, built afterwards | 63 of 64 at the first attempt |
| Programs that build after the last change | 8 of 8 | 1 of 8 | 8 of 8 |
| Builds that differ from CPython in separate runs | 0 of 63 | | 0 of 64 |
| Answers that differ from the reference programs | 4 of 1,024 | 24 of 1,024 | 4 of 1,024 |

- **The extra time is about a tenth.** The waiting is 50 seconds of a session, or 11% on top of the other 7.4 minutes. 40 of the 50 are the two waits at the end of each series.
- **This does not show that native builds are faster than Python.** One plain session took 16.7 minutes, as one did in the earlier test. Both Sonnet pairs took the same time in the two groups (8.0 and 8.2 minutes against 8.0 and 8.3), and the two Opus sessions with builds were faster than the two without. With four sessions per group, that is within chance.
- **The price is a refusal that comes one change late.** One version was refused, for a dictionary view kept in a variable. Its session learned this with the next change, which had the same fault, so two hand-ins were refused for one cause. It corrected the newer version in 14 seconds. The refused version itself was never built.
- **Correctness is as before.** 20 of the 24 wrong answers in plain Python come from two sessions that handed in a version before their edit was in. No native session did so this time, but nothing in the build would stop it.

The sessions did not start builds or wait by themselves, the hand-in command did. All eight sessions ran at the same time on four cores together with the builds, which may have slowed both groups.

### A different author for every change

In the tests above one session kept both programs from start to end. Here every change came from a new session that had never seen the programs. It got the programs as the last author handed them in, the specification, and all change requests so far. The [change requests](../study20/series/changes), inputs and reference programs are the same as before. There are two chains per group, and Opus and Sonnet take turns within each, so 32 sessions made 64 versions. [hand.py](../study20/series/relay/hand.py) starts the build of each program in the background, and the work is finished only when both builds have passed. The two instructions are [brief-native.txt](../study20/series/relay/brief-native.txt) and [brief-plain.txt](../study20/series/relay/brief-plain.txt).

| | Native builds | Plain Python |
|---|---:|---:|
| Versions that build at the first attempt | **32 of 32** | 14 of 32, built afterwards |
| Programs that build after the last change | **4 of 4** | 0 of 4 |
| Builds that differ from CPython in separate runs | 0 of 32 (512 runs) | |
| Answers that differ from the reference programs | 0 of 512 | 1 of 512 |
| Median time per session, for one change to each program | 98 seconds | 97 seconds |
| Average time | 127 seconds | 147 seconds |
| Of that, waiting for builds | 13 seconds | none |

- **Builds hold across authors.** No session had to change anything for a build, though each took over code from up to seven others.
- **Correctness holds in both groups.** The one wrong answer comes from a session that handed in its program before it had fixed the last line of the example. The authors after it kept the fault, and one of them saw it and left it alone.
- **Without a build, each author can add something that blocks it.** In all four plain programs a refused construct came in at the second, fourth or eighth change, and nobody took it out again.
- **Waiting is a tenth of a session**, as with one author. Per change it is twice as long (6 seconds against 3), because every session waits for its own last builds.
- **The averages say little.** A few sessions in each group took four minutes or more (two with builds, two without). In the two with builds, waiting was 11 and 13 seconds of that. The medians are the same.

**The plain group saw that builds exist.** Its hand-in script mentions them, so 14 of 32 is not the rate of authors who know nothing, see below.

This is a small test: two chains per group, and the same two programs and requests as before.

**What the sessions knew.** A new session in this project is shown the short index of the project's notes, so all 32 could see that an experimental compiler for ordinary Python is being tested. A probe session confirmed this. The index names no construct that is refused. The notes behind it do name some, so the recorded steps of all 32 sessions were searched afterwards: none of their 384 commands opened the notes, the compiler or an earlier test. Commands stayed in the session's own folder, apart from the brief and the hand-in script. Many sessions printed that script, in the plain group too, and it shows that the other group builds. So the plain group was not fully unaware of a compiler. The native group learned nothing from the notes that its instructions had not already said, so they don't explain the 32 of 32. The sixteenth and seventeenth sets, on which the main conclusion rests, were searched in the same way later.

**The sixteenth and seventeenth sets, searched.** The recorded steps of all 16 sessions, 195 commands, show that none opened the project's notes, the compiler or an earlier test. All stayed in their own folders, except that two told sessions of the sixteenth set also listed the folder that holds their group, and two untold sessions reopened the saved output of their own commands, and one told session put a scratch file directly in `/tmp`. The two groups worked in separate folders, and nothing the untold sessions opened or wrote mentions this compiler or a build. The record leaves out what a session is shown at its start. That includes the index of the notes, so the untold sessions may have known that such a compiler is being tested, but not that their programs would be built. If that had any effect, it made their programs plainer and the gap between the groups smaller. The result of 32 of 32 against 14 of 32 stands.

### Programs with options and files

Every program so far read its input and printed. This test is about small tools that take options and change files. First the check had to learn that. `--check --case FOLDER` takes a typical command line (`args`), input (`stdin`) and the files that the program starts with (`files/`), as described in [cases.py](cases.py). The check then changes all three, and compares the output, the exit status, the error and every file afterwards. A program that is only being tried out could write or delete anywhere, so [sandbox.py](sandbox.py) keeps these runs inside folders made for them, with Landlock, a feature of Linux. Where the system lacks it, only the input is changed. Made command lines and files also never name a place outside. For the four reference programs, compared with themselves, 1,061 to 1,334 runs each gave no false alarm.

A separate session wrote four [tasks](../study20/files/tasks), with reference programs and 40 cases each: a file sorter with a journal and undo, a CSV summary, a stock book with a JSON store, and a tool that updates code samples in Markdown files. Eight new sessions wrote all four programs. The instructions told them not to read project notes, and the hand-in commands of the two groups showed nothing about each other. The next test, below, was searched, this one was not.

| | Native builds | Plain Python |
|---|---:|---:|
| Programs that build at the first attempt | **6 of 16** | 0 of 16, built afterwards |
| Programs that build at the end | **16 of 16** | |
| Results that differ from the reference programs | 0 of 640 | 0 of 640 |
| Builds that differ from CPython on the cases | 0 of 640 | |
| Average time per session for the four programs | 7.8 minutes | 6.0 minutes |
| Of that, waiting for builds | 1.0 minute | none |
| One run of a program on a case, on average | 1.6 to 2.0 ms | 18 to 34 ms |

- **The compiler is weak at file functions.** The told authors of the last sets built 32 of 32 at the first attempt, here 6 of 16. Refused were most of `shutil`, `open` with `errors=` or some values of `newline=`, two uses of `json.loads`, `os.path.islink`, `os.path.realpath` and `sys.stdout.buffer`. All 16 plain programs hit one of these or another gap at once. Two of them stopped on a fault of the compiler itself: a crash in the handling of `argparse`, and a syntax error reported for a correct program.
- **Authors get around it, at a price.** Every refused program was handed in again until it built, after up to three refusals. Three sessions wrote their own reader for the JSON store or replaced `shutil` with their own copying. Some results are a little poorer than the first version: linked folders are followed, and copies lose their permissions. The tasks don't ask for either.
- **Some messages don't help.** "shutil is not defined" and "os.path is not supported yet" don't say which function is missing.
- **Correctness holds.** All 32 programs give the reference result in all 160 cases.
- **Extra time is 29%**, more than the tenth in the tests with changes, mostly because of the refusals.
- **Small tools start much faster**, about 10 to 17 times, because they don't have to start Python first.

### The same test after closing the gaps

The compiler then got what the last test lacked: both faults are fixed, and most of `shutil`, `os`, `os.path`, `pathlib`, `open`, `tempfile` and `glob` works, as do the bytes of the standard streams. [files.txt](programs/files.txt) holds 107 small programs with common file steps, and all match CPython; the version before built 23 of the first 68. The 16 programs written for the last test now all build in their first version, but they guided the work, so that says little.

The fair measure is a new test: four new [tasks](../study20/files2/tasks) by a separate session (configuration files from templates, release notes, alerts from log files, translation files), again with 40 cases each, and eight new sessions with the compiler as committed before (723c5f5).

| | Native builds | Plain Python |
|---|---:|---:|
| Programs that build at the first attempt | **16 of 16** | 4 of 16, built afterwards |
| The same programs with the compiler of the last test | 8 of 16 | 0 of 16 |
| Results that differ from the reference programs | 0 of 640 | 0 of 640 |
| Builds that differ from CPython on the cases | 0 of 640 | |
| Average time per session for the four programs | 6.0 minutes | 5.9 minutes |
| Of that, waiting for builds | 10 to 20 seconds | none |
| One run of a program on a case, on average | 1.8 to 3.9 ms | 19 to 56 ms |

- **The gaps were the cause.** The first-attempt rate went from 6 of 16 to 16 of 16. The tasks differ, so the second row is the better comparison: the same programs, half of which the earlier compiler refuses.
- **Knowing still matters more.** Authors who don't know that a build follows get 4 of 16. What stops them is a long tail again: `SimpleNamespace`, `csv.field_size_limit`, `posixpath`, `setattr` with a computed name, and variables that hold values of several types.
- **The price is small here.** Time is about the same with four sessions in each group, which can't show a small difference. The native programs are longer: 10,348 lines against 8,868 for 16.
- **One program was handed in twice**, for a correction of its author. Its first version built too, and gave the right results.
- **What the sessions knew.** The hand-in commands of the groups showed nothing about each other, and the instructions told both not to read notes. A search of all 110 commands found that none opened the notes, the compiler or an earlier test.

The regression check for this version was lighter than a full run of `test.py`: of 887 earlier test programs, 231 that use files, options, regular expressions or JSON were run. For all 887 the generated code was compared with that of the version before. It changed for 65, and all of those were run. One failed, and is fixed.

### Programs of several files

Until here a program had to be one file. Now the compiler follows the imports between the files of a program, puts them into one, and keeps the names of different files apart, so two files may each have a class `Entry`. It runs the top level of each file at its first import, as Python does. Packages, relative imports, `import x as y`, `from x import *`, imports inside functions, circular imports, `TYPE_CHECKING` and loops over modules work. Errors name the file and the line. `--check`, `--background`, `--same-as` and `--fallback` cover all files of a program.

[several.txt](programs/several.txt) holds small programs for this. As a larger check, a script split earlier test programs into 3 to 5 files each. All 151 splits build and match CPython.

The fair measure is again a new test: four [tasks](../study20/several/tasks) by a separate session (a recipe book, database migrations, an issue tracker, a spreadsheet), each to be written as a package or several modules, with 40 cases each, and eight new sessions with compiler 83571b9.

| | Native builds | Plain Python |
|---|---:|---:|
| Programs that build at the first attempt | **15 of 16** | 8 of 16, built afterwards |
| Programs that build in the end | 16 of 16 | |
| Builds that differ from CPython on the cases | 0 of 640 | 0 of 320 |
| Results that differ from the reference programs, first versions | 22 of 640 | 27 of 640 |
| Average time per session for the four programs | 9.5 minutes | 9.2 minutes |
| Of that, waiting for builds | 12 to 21 seconds | none |
| Files in a program | 12 to 22 | 16 to 27 |
| One run of a program on a case, on average | 2.7 to 4.5 ms | 35 to 66 ms |

- **The one refusal was a fault of the compiler.** The program had a method of its own named `open`, and the compiler took the built-in `open` for unsupported.
- **The results that differ come mostly from the tasks.** Every session differs in kitchen case 06, and seven of eight in the same five spreadsheet cases, where the task does not settle which side row numbers are set to. They differ in the same way under CPython, so they say nothing about the compiler.
- **Runs are short.** The times per run are mostly startup, which is where Python loses most. The next section has times for large inputs.
- **The compiler was adapted to one property of these tasks before the test.** All four reference programs were refused at first, because their commands register their own options with `argparse`. Support for that was added with new small programs. Only the messages of the refusals were read, not the reference programs. The sessions did not depend on it: the version before (32705bb) builds the same 15 of the 16 native programs.
- **What the sessions knew.** The instructions told both groups not to read notes. Unlike in the last two tests, their commands were not searched to confirm it.
- **One program was handed in twice**, for a change to a comment. Its first version built too.

The refused programs showed five gaps, which are closed now: a method named like a built-in function, `from . import x` in the `__init__.py` of the same package, exception classes that pass several values on to `super().__init__`, methods such as `Fraction.__floor__` called by name, and `dict(x, a=1, **y)`. With that all 16 native programs and 13 of the 16 plain ones build. The other three are refused for `getattr` with a computed name on a tuple, a computed default, and `+=` on a variable that holds values of different types.

`test.py` ran in full on 32705bb: 1,068 of 1,069 tests passed, and the one that failed, `--fallback` for programs with folders, is fixed. The changes after that had a lighter check. For the five fixes the generated code of 1,077 earlier programs was compared. It changed for 504, and those were run again, the programs of the last two tests on a third of their cases. None behaves differently from before the fixes.

### Programs of several files on large inputs

The times above are mostly Python's startup. So the 16 native programs also ran on [inputs](../study20/several/large/gen.py) large enough that startup, 35 to 66 ms, hardly matters: a book of 10,000 recipes, two database schemas of 4,000 tables, a store of 9,999 issues, and a sheet of 999 rows with six formulas each. Best of three runs, from [time_large.py](../study20/several/large/time_large.py). All outputs are the same.

| Program | CPython, seconds | Native, seconds | Speedup of the four programs | Median |
|---|---:|---:|---|---:|
| sheet | 0.80 to 1.50 | 0.08 to 0.18 | 8.4x, 9.0x, 9.9x, 12.1x | 9.5x |
| kitchen | 1.23 to 1.73 | 0.20 to 0.34 | 4.4x, 6.1x, 6.6x, 6.9x | 6.4x |
| migrate | 0.76 to 64.37 | 0.25 to 13.61 | 2.3x, 2.5x, 3.0x, 4.7x | 2.8x |
| tracker | 0.61 to 0.91 | 0.24 to 0.44 | 1.8x, 2.6x, 2.6x, 2.7x | 2.6x |

**The fair figure for longer runs is 1.8 to 12.1 times, median 4.6**, not the 13 to 15 times of the short runs. The [round after the next](#programs-that-mostly-handle-text-and-files) made the trackers and migrations faster. Programs that calculate gain most. The tracker opens and reads 9,999 small files, and the operating system takes the same time for that in both. A profile of one migrate program shows it joining texts and putting them into sets, which CPython also does in compiled code. The algorithm matters more than the compiler here: one session's migrate takes 64 seconds in Python and another's 0.8, for the same result.

### A series of changes to programs of several files

The next test repeats the series of changes from above with programs of several files. A separate session wrote eight [requests](../study20/several/series/changes) in a row for the issue tracker and eight for the database migrations, such as fields of a project's own, a second kind of key, or schemas that include other files. Several change or take back what an earlier request brought in. Eight new sessions made all sixteen changes. Each started from native programs of the last test, mostly by other authors, and the two groups had the same starting programs. Builds ran in the background after every change ([next.py](../study20/several/series/next.py)), with compiler 66ed7ec.

| | Native builds | Plain Python |
|---|---:|---:|
| Versions that build at the first attempt | **64 of 64** | 58 of 64, built afterwards |
| Programs that build after the last change | **8 of 8** | 6 of 8 |
| Builds that differ from CPython on the cases | 0 of 1,024 | 0 of 928 |
| Results that differ from the reference programs | 4 of 1,024 | 1 of 1,024 |
| Average time per session, for all sixteen changes | 12.8 minutes | 11.4 minutes |
| Of that, waiting for builds | 0.9 minutes | none |
| Lines of a program after the last change | 1,885 to 2,574 | 1,821 to 2,455 |
| Files of a program after the last change | 20 to 33 | 18 to 40 |

- **No session with native builds had to change anything for the compiler**, in 64 versions.
- **The plain group lost less than before.** In the first series 47 of 64 versions built, and 4 of 8 programs in the end. The compiler supports more now, but the starting programs also differ: here they came from authors who knew that a build follows. So this is no measure of what authors who don't know write from nothing. That was 8 of 16 in the last test.
- **One gap stopped all six refused versions:** the module `posixpath`, which two sessions used from the sixth change on. It is supported now, and all six build and match CPython.
- **The five results that differ are errors of the authors**, or a reading of the request that the reference does not share. They are the same under CPython.
- **The extra time is about an eighth**, but one plain session lost two minutes to a command that waited for input. Without that it is about a sixth. With four sessions per group either is only a rough figure.
- **What the sessions knew.** All their 409 recorded commands were searched. None opened the project's notes, the compiler or an earlier test.

After the support for `posixpath` the tests did not run in full again. That change only touches programs that import this module: the syntax trees of all other programs in `study20` and `programs` are the same as before.

### Programs that mostly handle text and files

Trackers and migrations gained least on large inputs, so this round went to the speed of texts and files. Two [profiles](../study20/speed) came first, of the issue tracker and of the migration tool. There was room:

- **Every opening of a file looked at all files opened before.** With 9,999 small files that took about half of the work of the trackers. Now only files with something left to write are looked at.
- **Reading, splitting, joining and slicing texts** made more copies than needed. A text file is now read straight into the text, and its lines are parts of it.
- **A search loop over a list** counted references for every item. It no longer does when nothing in the loop can change a collection.

The gain was then measured on programs that the round had not looked at: the recipe books and spreadsheets, and the 32 programs with options and files from the two tests above, on [large inputs](../study20/speed/gen.py) for each. That first measurement ([first.json](../study20/speed/first.json)) showed a median gain of only 1.17 times for the 32, and that a few were no faster than CPython, before or after. The profiles of nine of them showed one cause: they open files as bytes, and `encode` and `decode` went byte by byte through a list. Both now handle a whole text at once, and so do writing bytes, `find`, `split` and `replace`. The table has the final version ([final.json](../study20/speed/final.json), from [time_speed.py](../study20/speed/time_speed.py)). Best of five runs, or three for CPython, startup included. Each cell is the median of its programs. Output, exit code and all files written are the same as CPython's in all 48.

| Programs | Number | Speedup before | Speedup now | Now against before | Range now |
|---|---:|---:|---:|---:|---:|
| Issue tracker, tuned for | 4 | 2.7x | **4.3x** | 1.66x | 3.9x to 4.8x |
| Migration tool, tuned for | 4 | 2.9x | **3.8x** | 1.28x | 2.8x to 4.8x |
| Options and files, the 9 profiled after the first measurement | 9 | 1.2x | **3.3x** | 2.34x | 1.7x to 5.6x |
| Options and files, the 23 never profiled | 23 | 2.3x | **3.2x** | 1.48x | 1.9x to 7.5x |
| Recipe book and spreadsheet, never profiled | 8 | 8.5x | 8.7x | 1.06x | 6.1x to 12.0x |

- **The gain carries over to other programs with files, but not to all programs.** The recipe books and spreadsheets are hardly faster, and 1.06 is within the noise.
- **No program is slower than CPython now.** Before, four of the 48 were. Over all 48 the median rose from 2.7 to 3.7 times.
- **The 23 are not a clean test of the second change.** I had not profiled them, but they were in the group whose times led to it, and they do the same eight tasks. The clean figure is the 1.17 times of the first measurement, for the first set of changes.
- **Times on this machine vary**, by up to a fifth between runs of the same build. Small differences mean nothing.
- **The operating system sets a limit for programs with many small files.** In one file sorter and one release-notes program it now takes two thirds of the time, and the same in CPython. In the trackers it is a fifth, and in the migrations next to nothing, so there the program's own work still dominates.
- Building a program takes as long as before.

New test programs found two older faults, both fixed. `[lambda: t for t in ts]` gave every function its own value instead of the last one, and at the top level of a program garbage or a crash. And `open(path, newline=x)` with an `x` that is `None` at run time stopped with a false `TypeError`.

Checks of the final version: 608 programs of the test suite, chosen because they use files, have several files, or their generated code changed or copies a dictionary, and 56 programs of earlier trials on their 2,048 cases. All match. 20 test programs and 11 trial programs also ran under the address checker, and 57 more test programs did before the change to bytes. The full `test.py` was not run again. Of eight files of random programs two stop where CPython goes on, with a message that says so. The compiler from before this round stops at the same places.

### A clean test on everything together

After the work on speed the compiler was frozen at 3ee75e8, with all 1,103 tests of `test.py` passing. Two separate sessions wrote six [tasks](../study20/mixed/tasks) of kinds no earlier test had used, each with 40 cases and a large input. Two programs are one file (scores of a sailing regatta, sound changes between languages), two are several files (a circuit simulator, a firewall checker), and two have options and files (a bakery's time clock, orienteering results). Eight new sessions, 4 Opus and 4 Sonnet, wrote all six. Half were told that a native build comes next, half were not. Nothing in the compiler changed between the tasks and the results.

| | Native builds | Plain Python |
|---|---:|---:|
| Programs that build at the first attempt | **24 of 24** | 12 of 24, built afterwards |
| Builds that differ from CPython on the cases | **0 of 960** | 22 of 480, all in one program |
| Results that differ from the reference programs | 1 of 960 | 4 of 960 |
| Average time per session for the six programs | 11.2 minutes | 9.9 minutes |
| Large inputs, build against the same program in CPython | **3.0 to 16.5 times, median 6.9** | |

| Large input | Native program in CPython, seconds | Its build, seconds | Speedup of the four | Plain programs in CPython, seconds |
|---|---:|---:|---|---:|
| regatta | 1.82 | 0.44 | 3.0x, 4.1x, 4.4x, 5.4x | 1.90 |
| soundlaw | 1.31 | 0.20 | 5.3x, 5.3x, 6.8x, 7.4x | 1.89 |
| gates | 4.21 | 0.35 | 7.7x, 9.0x, 15.3x, 16.5x | 0.58 |
| fence | 1.37 | 0.19 | 4.4x, 7.0x, 7.8x, 9.4x | 2.49 |
| timeclock | 3.10 | 0.42 | 6.9x, 7.4x, 7.7x, 8.8x | 2.40 |
| orient | 2.39 | 0.53 | 3.0x, 3.2x, 5.2x, 8.1x | 2.14 |

Seconds are medians of four programs, best of three runs each ([time_large.py](../study20/mixed/time_large.py)).

- **For authors who know that a build comes next, the bar is met on this test:** every program built the first time, matched CPython and ran faster. One of the 24 was handed in twice because its author edited it afterwards.
- **For Python written without that knowledge it is not met.** Half of the programs are refused. Four stop at `this statement can never succeed` in the main file, three use `os.fsencode`, two `exec`, one `sys.getfilesystemencoding`, one an attribute of a tuple that the compiler does not find, and one makes the compiler crash.
- **One plain program builds and is wrong.** It compares with a constant tuple, `item is EDGE`. Where such a tuple is put into a list of tuples of other types, `is` is false. The build gave a wrong word without an error, or stopped with a false one, on 22 of 40 cases. `--check` refuses this build, but a build without `--check` does not. None of the native programs has it. It was fixed afterwards, see the next section.
- **The circuit simulator shows a limit of the speedup.** Its plain programs turn the circuit into Python code or functions first and need 0.58 seconds, so the native builds are only 1.7 times as fast as what a plain author wrote. In the other five tasks they are 4 to 13 times as fast.
- **Writing took 13% longer**, and the wait for the last build was 9 to 14 seconds. With four sessions per group this is a rough figure.
- **The commands of these sessions were searched afterwards:** 150 of 152 tool calls were found, and none opened notes, the compiler or another session's folder.

### One more round for authors who don't know about the build

The weakest point above was Python written without knowing that a build follows. This round fixed the causes found there and then measured the gain on new tasks, with the compiler from before the round as the control.

**What changed.**

- **Two causes of wrong output without an error are gone.** `x is NAME`, where NAME is a constant tuple, was false once the tuple had been put among tuples of other types. The same fault hit functions with a constant tuple as a default value. The second was older: `re.findall("|".join(WORDS), text)` used the first contents of `WORDS` even when the program had changed the list since. One approximation remains: two equal tuples that were made separately count as the same object, where CPython says they are not.
- **Refusals.** Of the 12 refused plain programs of the last test 6 are now accepted. Three of the others use `exec`, and three need larger changes. New are `os.fsencode` and `os.fsdecode`, `sys.getfilesystemencoding` and similar, more methods of bytes, `getattr(x, name).append(y)`, `f(*NAME)` with constants, patterns put together from constant texts, and `"%s %s" % (a, *b)`. The 18 plain programs of the last test that now build match CPython in all 720 runs, including the one that was wrong.

All 1,111 tests of `test.py` pass, and none of 1,077 earlier test programs is newly refused.

**The test.** The compiler was frozen first. Two sessions then wrote six new [tasks](../study20/untold/tasks): train connections, chemical reactions, a campsite's bookings, DNS zone files, words in context and film subtitles. Eight new sessions, 4 Opus and 4 Sonnet, [wrote](../study20/untold/plain) all six without hearing about a build. None of the 162 tool calls that were found opened notes, the compiler or another session's folder.

| 48 plain programs, author not told | Compiler before the round | After the round |
|---|---:|---:|
| Build | 18 (38%) | **26 (54%)** |
| Build and match CPython on all 40 cases | 13 (27%) | **18 (38%)** |
| Build, but stop with `not supported` in some cases | 5 | 8 |
| Build and give a wrong result without an error | 0 | 0 |

- **The round helped:** 8 more programs build, and none that built before is refused now.
- **It did not solve the problem.** In the last test 12 of 24 untold programs built with the older compiler. The same compiler builds 18 of 48 here. Each new set of tasks brings constructs that no earlier set had, so fixing the last set's causes raises the rate only a little on the next one.
- **One missing feature stops 11 of the 22 refused programs:** reading stdin as Latin-1. With those lines replaced by hand, 7 of the 11 build and 4 stop at another cause. Of the 7, 6 match CPython in all cases, so this fix would give 24 of 48. This is an estimate made after seeing the results, not a test. It has not been added.
- **Checks matter here.** `--check` with only the three example cases refuses 7 of the 8 builds that stop in some cases.
- **With `--check --fallback`** every one of the 48 programs gives something that runs: 19 are native and 29 run with CPython. They match CPython in 1,913 of 1,920 runs. The other 7 runs belong to one native program and stop with an error.
- The programs themselves differ from the reference in 30 of 1,920 results, 28 of them in one program that indents its lines differently.

**Decision:** no more Python features for untold authors. Telling the author that a build follows gave 24 of 24 in the last test and 32 of 32 in two earlier ones, far more than any round of features. The compiler should be used that way, with `--check` and `--fallback` for programs from elsewhere.

### Wrong output without an error

This is the worst kind of fault, because nothing shows that it happened. After the first set of longer programs exposed three, a search with the new programs, hand-written probes and random programs found twelve more kinds. All were in the earlier versions, and all are fixed:

- `stack.pop().count += 1` and any other `+=` on an attribute of a computed object computed the object twice, here popping two items.
- Arguments could run in the wrong order: keyword arguments in the order of the parameters instead of as written, and the parts of some library calls, slices, formatted text, items and `del`.
- `(a or b) and c` and `(a and b) or c` could give `True` or `False` instead of one of the values.
- `(x != y) is FLAG` was always false.
- Comparing two ranges was always false.
- `True in range(3)` and `1.0 in range(3)` were false.
- A part of an `and` or `or` condition that always fails was skipped instead of failing.
- A comprehension or generator whose item always fails gave an empty result.
- `sum([], start)` could lose its start.
- A variable holding a function or `None` could always become `None`.
- `type(self).__name__` in an inherited method named the parent class.
- Too many values for a dataclass were dropped. This is now refused.

Later random programs, and the third longer set, found more:

- `max` or `min` kept in a table and given one list could return the list itself.
- A named tuple printed through a variable that may also hold a plain tuple lost its name.
- `==` between an object and a value of another type inside a collection could be false when the class says otherwise.
- The operands of an operator defined by a class could be computed in the wrong order, or twice.

The fourth longer set led to one more: `\B` matched in an empty text, which Python 3.13 does not do.

The practice set and a search after the fifth set found the most yet, again all in earlier versions:

- **A parameter with the same name as a function of the program could make a call run that function instead.** For example `def t(f, *a): f(*a)` always called the global `f`. Local names that hide a function, class or import now get a name of their own first.
- `==` between objects of two different classes, `Counter` comparisons, `IntEnum` numbers in some operations, some repeats in regular expressions, and printing an object whose `__repr__` prints or fails.
- `<` between two dictionaries gave an answer instead of a `TypeError`, a short list was accepted as a dictionary key, and fields of a frozen dataclass could be changed.
- Formatting a `float` with an integer format such as `:d` printed zeros.
- Unpacking a list failed when the variable could also hold other types.
- A step that the experiment does not support could be caught by the program's own `except` as if it were an error of the program. It now always stops the program.
- The text of many errors differed from Python's, which matters when a program prints it. [errors.txt](programs/errors.txt) and [wrong_types.txt](programs/wrong_types.txt) hold 228 cases that now match, and [snippets.txt](programs/snippets.txt) holds short programs for library calls. The names of set items in an unsorted set, the arguments inside `repr()` of a Unicode error and the text of a few rare type errors still differ.

The second practice set and a search after it found these, also in earlier versions:

- An annotated class attribute with a value was copied for each subclass instead of shared.
- Default values of a lambda in a table of functions were dropped, which gave a false `TypeError`.
- `getattr` with a name known only at run time could offer the fields of another class.
- The `backslashreplace` and `xmlcharrefreplace` ways to handle encoding errors were ignored.
- `math.sumprod` and `math.dist` could differ in the last digit.
- Upper and lower case of some letters outside Latin, Greek and Cyrillic were wrong.

The third practice set and the probes after it found these, again in earlier versions:

- `==` between an object and one of a derived class that defines its own `__eq__` asked the wrong side first.
- `isinstance` could be wrong for a class with several bases, for a `Protocol`, and for a member of an `IntEnum` in a variable that also holds other types.
- Making an object of an abstract class worked instead of failing.
- `hasattr` and `getattr` did not see attributes of the class.
- The arguments of `table[key](…)` could run before the function was looked up.
- A comparison method that does not return a `bool` was turned into one. This is now refused.
- An operator that returned `NotImplemented` raised a `TypeError` instead of asking the other operand.

The eighth to thirteenth sets, their practice sets and the random programs found these, again in earlier versions:

- `isinstance(x, set)` was true for a `frozenset`.
- A method of the program named `items`, `keys` or `values` could be called at another moment than written, and one named `update` could get the wrong arguments.
- A lambda that keeps a function defined inside another function could call the wrong one.
- `math.floor` on a variable that holds both floats and exact numbers could be wrong.
- Fields of a dataclass that are declared again in a derived class were in the wrong order.
- `__name__` of a decorated function, and `<` on a named tuple with its own `__lt__`.
- `(-1).to_bytes(0, signed=True)` gave an empty result instead of an `OverflowError`.
- Two decorators on one function ran in the wrong order.
- `sys.exit` with a variable that holds a number, a text or `None` printed the number and ended with status 1.
- `copy.deepcopy` copied the members of an `Enum`, and an empty dictionary view or range counted as true.

None of the earlier comparisons had hit them. Programs in [programs](programs) guard them, and [fuzz/programs.py](fuzz/programs.py) writes random typed programs, compares them with CPython, and also checks the order in which steps run. Its last batches had no differences. More faults of this kind may remain, in combinations that neither the programs nor the random tests reach.

The round on text and files found one more, in all earlier versions: functions made in a comprehension that keep its variable, as in `[lambda: t for t in ts]`, each kept their own value instead of the last one, and at the top level of a program they gave garbage or crashed.

### Other details

"Build now" is after adding what each group needed, so it is not evidence about new programs. Every refusal in the three groups was a missing feature, counting only the first one in each program:

- First group: `re` (5), `statistics` (4), `decimal` (4), `match` (4) and `operator` (3).
- Second group: `OrderedDict`, `datetime`, `csv` and `os.path.commonprefix` (4 each).
- Third group: `divmod` of fractions (2) and the `utf-8-sig` encoding (1).

Runs use the trial inputs and randomly damaged copies, and compare output, exit code and error text. In the first two groups, the programs that built at the first attempt also matched CPython on every run. In the third, 12 of 1,441 runs of those 29 programs differed, all on damaged input that makes both versions stop with the same type of error. In 10 the wording differed, which is fixed. In 2, and in the few that remain, the program loops over a set and meets a different missing key first. In the 112 programs 2,048 steps were proved, 1,134 are checked at run time and 47 loops are not proved to end. None of the 112 would build with `--strict`.

The second group exposed a serious bug. When the compiler looked at one operation twice, as in `units[region][row["product"]] += n`, it could prove the second look from the success of the first and drop the check, and a missing key then read invalid memory. All proofs now have to hold on every look, and operands are evaluated in Python's order whenever one may fail. Four of the 2,052 proofs counted earlier for the 112 programs relied on this and are run-time checks again. No earlier comparison run had hit the bug.

The longer programs run 1.6 to 7.5 times as fast as CPython. Median over the four programs for each task, from [bench.py](../study20/longer/bench.py): harbor 5.2x, vault 3.0x, wick 2.0x, folio 1.7x. The scripting language gains little because its values can be of any type, so most steps still test the type at run time. The second set runs 2.1 to 5.0 times as fast, from [its bench.py](../study20/longer2/bench.py): chess 3.7x, firewall 3.5x, exchange 2.6x, sheet 2.6x. The third set runs 1.4 to 5.8 times as fast, from [its bench.py](../study20/longer3/bench.py): reagent 5.5x, gates 3.6x (short runs, mostly startup), dialer 2.8x, siphon 2.3x. The fourth set, from [its bench.py](../study20/longer4/bench.py): automata 3.1x, soundlaw 3.0x, heap 2.2x, kinship 1.5x. The fifth set, from [its bench.py](../study20/longer5/bench.py): poly 4.9x, ballot 4.2x, almanac 2.5x and tiles 6.6x. Two of the tile programs were slower than CPython in the round before, because unwinding a C++ exception for each refused move took most of the time; that cost is now gone and all four are at least 5x. The sixth set, from [its bench.py](../study20/longer6/bench.py), runs 1.5 to 4.7 times as fast: units 3.9x, rovers 2.5x, claims 2.3x, panes 2.2x. No program in it is slower than CPython. One of the kinship programs is slower than CPython, at 0.7x. About 80% of the lines in that input are errors, and raising and catching an exception costs more in the native build than in CPython. That program also passes numbers, text and objects through the same variables, so most of its steps test the type.

Mean time per task over the four earlier programs for it, with 200,000 input lines and process startup included:

| Task | CPython ms | Native ms | Speedup | Genesis 1.6 ms |
|---|---:|---:|---:|---:|
| cost | 765 | 164 | 4.7x | 170 |
| history | 237 | 91 | 2.6x | 141 |
| paired | 306 | 94 | 3.2x | 126 |
| sessions | 409 | 83 | 4.9x | 137 |
| latency | 238 | 45 | 5.3x | 126 (2 of 4 programs) |
| invoice | 460 | 90 | 5.1x | 109 (2 of 4 programs) |
| standings | 301 | 90 | 3.3x | 100 |
| limiter | 380 | 77 | 5.0x | 80 |
| ledger | 273 | 61 | 4.4x | 60 |
| rooms | 304 | 65 | 4.7x | 323 |
| rank | 364 | 103 | 3.5x | 183 |

Genesis 1.6 programs were written by separate sessions for the same tasks, so their column also reflects different algorithms. The inputs are larger than the tasks specify. Four small [compute programs](../study20/compute), written for this experiment, ran 4 to 22 times as fast as CPython. A build takes about 2 to 5 seconds for a small program and about 9 for one of 450 lines with four running at once, compared with none for Python.

Speed of the seventh to seventeenth sets, as the median over the four programs for each task, from `bench.py` in each folder:

| Set | Speed compared with CPython |
|---|---|
| Seventh | knitting 4.7x, lighting 2.9x, escape room 2.5x, sequence charts 1.1x |
| Eighth | melodies 9.9x, railway 8.2x, mosaics 4.7x, museum 3.8x |
| Ninth | type inference 3.8x, card tricks 3.8x, terrain 3.3x, binary messages 1.5x |
| Tenth | hotel 5.2x, land survey 4.8x, twisty puzzle 1.3x, text editor 1.2x |
| Eleventh | arena 3.5x, beams 3.3x, knitting 3.0x, dice 2.5x |
| Twelfth | juggling 4.2x, paper folding 3.4x, coats of arms 3.3x, card patience 2.5x |
| Thirteenth | mobiles 10.1x, falling blocks 3.8x, braille 2.5x, braids 1.1x |
| Fourteenth, the 11 programs that build | lifts 6.6x, small computer 2.6x, picture puzzles 2.5x, bookkeeping 2.5x |
| Fifteenth, after the edits | workshop 4.0x, crates 3.5x, terms 2.0x, water supply 1.9x; one water supply program is slower than Python (0.8x) |
| Sixteenth, told | ciphers 6.4x, jobs 4.4x, templates 3.2x, library 2.8x |
| Seventeenth, told | grades 10.7x, matrices 7.7x, belts 5.6x, rules 3.3x |

In the sets up to the thirteenth, 23 of the 28 tasks run at least 2.5 times as fast, and five between 1.1 and 1.5 times. Four of the 112 programs are slower than CPython: one knitting program (0.6x), and one each for coats of arms, braids and the twisty puzzle (0.9x to 0.95x). The binary messages first ran at 0.2x, because a regular expression that starts at a given position counted its way there from the start of the text, and long whole numbers were turned into bytes one byte at a time. Both are fixed.

## Limits

- In programs of several files, a module can't be used as a value in every way Python allows, and `__file__` and `python -m` were not tested. A file that is imported only inside a function and prints at its top level is refused.
- The common file functions work, as listed in [files.txt](programs/files.txt). `configparser`, `types.SimpleNamespace` and `csv.field_size_limit` are refused.
- Not supported: `complex`, `cmath`, `logging`, `pprint`, `ast`, `shlex.shlex`, most modules not named here, metaclasses, descriptors, `yield` of a generator expression, and decorators that are not known or defined in the program. A generator that is left early inside `try` with `finally` stops the program with a message.
- Supported in part: `re` (a pattern put together at run time can't look back or have a number of groups that no pattern in the program has), `bytes`, `bytearray`, `hashlib` (MD5, SHA and BLAKE2), `base64` and `zlib` checksums (written in Python over lists of numbers, so slow), `csv` (default quoting), `json` (no unpaired surrogates), `textwrap` (functions only), `itertools`, `decimal` (28 digits), files, `argparse` and `pathlib` (the common parts), and `array`.
- Printing a `defaultdict` stops the program with an error.
- Functions passed around with keyword arguments, and dictionaries built from tuples of unknown length, are often refused.
- Sets keep insertion order, so a program that prints an unsorted set can differ from CPython.
- Objects in reference cycles and integers beyond 63 bits are not freed before exit.
- `getattr` and `setattr` need a name that can be matched to the fields or methods of the program's classes.
- Threads only work when they are started and joined to run one function.
- `max` on objects of the program uses `<` where CPython uses `>`.
- A regular expression that is told to start at a position beyond 2^63 starts at the end instead of failing.
- `is` between two equal strings can answer differently from CPython, which does not specify it.
- The compiler is written in Python and uses GCC, not the LLVM backend of 1.6.

## Code

| Concern | File |
|---|---|
| Command line and reports | [genesis.py](genesis.py), [errors.py](errors.py) |
| Comparing a build with CPython | [check.py](check.py), [explore.py](explore.py), [cases.py](cases.py), [sandbox.py](sandbox.py) |
| Builds in the background | [background.py](background.py) |
| Programs of several files | [modules.py](modules.py) |
| Rewrites into simpler Python | [desugar.py](desugar.py), [extras.py](extras.py), [methods.py](methods.py) |
| Rewrites for classes and for `with`, setters and keyword arguments | [classes.py](classes.py), [rewrites.py](rewrites.py) |
| Library functions and classes written in Python, classes based on collections, copies of functions | [templates.py](templates.py), [library.py](library.py) |
| Table dispatch, partial functions and other idioms | [idioms.py](idioms.py) |
| Library classes and functions written in Python, tables looked up by function name | [shims.py](shims.py) |
| Annotations used to give a table of functions its types | [notes.py](notes.py) |
| Upper and lower case and classes of all letters, `unicodedata` | [unicode.inc](unicode.inc), [unorm.hpp](unorm.hpp), both tables written by [unicode.py](unicode.py) |
| Bytes, hashes and `datetime.time`, written in Python | [octets.py](octets.py), [clock.py](clock.py) |
| IP addresses, URLs and random numbers, written in Python | [addresses.py](addresses.py), [urls.py](urls.py), [chance.py](chance.py) |
| Files, command line options, paths and arrays | [files.py](files.py), [files.hpp](files.hpp), [arguments.py](arguments.py), [consoles.py](consoles.py), [arrays.py](arrays.py) |
| Names that hide a function of the program | [shadow.py](shadow.py) |
| Faster search of the syntax tree | [fast.py](fast.py) |
| Name resolution | [scope.py](scope.py) |
| Types | [types_.py](types_.py) |
| Known facts and bounds | [facts.py](facts.py) |
| Inference and proof obligations | [infer.py](infer.py), [calls.py](calls.py) |
| Generated C++ and its runtime | [emit.py](emit.py), [rt.hpp](rt.hpp) |
| Regular expressions and generators | [regex.py](regex.py), [rx.hpp](rx.hpp) |
| Decimals and fractions | [exact.hpp](exact.hpp) |
| Dates, CSV, JSON and text helpers | [lib.hpp](lib.hpp) |

Run `python3 v20/test.py` for the tests, and `python3 v20/fuzz/fuzz.py SEED` to compare the library functions with CPython on random inputs. `python3 v20/fuzz/programs.py SEED COUNT` compares random programs, `python3 v20/fuzz/names.py SEED COUNT` does so for values of mixed types and named arguments, and `python3 v20/fuzz/live.py SEED COUNT` compares random regular expressions that are only known at run time. `python3 v20/fuzz/snippets.py v20/programs/errors.txt v20/programs/wrong_types.txt` compares the text of errors. To repeat the comparisons:

```sh
python3 study20/corpus.py OUT study20/{fresh,round2,round3,longer,longer2,longer3,longer4,longer5,longer6,longer7,longer8,longer9,longer10,longer11,longer12,longer13}/programs/*/*.py
python3 study20/compare.py OUT
python3 study20/bench.py OUT SUBMISSIONS    # needs the earlier trial submissions built into OUT
```

Set `GENESIS_CXXFLAGS="-DPARANOID -fsanitize=address,undefined"` to keep every check and abort if a proved one fails. The 16 programs of the third longer set passed this way with no differences, and so do the 16 of the fourth. The fifth and later sets have not been run this way. 32 programs from the first two groups, all 32 of the third group and the first 32 longer programs passed in earlier rounds, apart from the set order described above.
