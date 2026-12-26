"""Compare a native build with CPython on many cases before it is handed over (`genesis.py build --check`)."""
import os
import pickle
import random
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cases
import modules
import sandbox
from cases import Result

HERE = Path(__file__).resolve().parent
RUNS, SECONDS = 1500, 12.0
UNSUPPORTED = 70  # the status of a program that stops at a step the experiment does not support


class Python:
    """CPython on the samples and on cases made from them. It runs while the compiler works, so most of it costs no time."""

    def __init__(self, source, samples, runs=RUNS, seconds=SECONDS, seed=1):
        self.source = os.path.abspath(source)
        self.home = tempfile.TemporaryDirectory()
        self.records = Path(self.home.name) / "records"
        self.records.touch()
        (Path(self.home.name) / "runs").mkdir()
        self.p = subprocess.Popen([sys.executable, "-I", HERE / "explore.py", self.source, self.records, str(runs), str(seconds), str(seed)],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True,
                                  env={**os.environ, "PYTHONHASHSEED": "0"})
        try:
            self.p.stdin.write(pickle.dumps(samples))
            self.p.stdin.close()
        except BrokenPipeError:
            pass

    def results(self):
        self.p.wait()
        found, reached = [], (0, 0)
        with open(self.records, "rb") as f:
            while True:
                try:
                    r = pickle.load(f)
                except (EOFError, pickle.UnpicklingError):
                    break
                if r[0] == "reached":
                    reached = r[1:]
                else:
                    found.append(r)
        return found, reached

    def close(self):
        if self.p.poll() is None:
            os.killpg(self.p.pid, signal.SIGKILL)
        self.p.wait()
        self.p.stderr.close()
        self.home.cleanup()


def error(status, err):
    """The type and message of the error, without the place."""
    last = err.decode(errors="replace").strip().splitlines()[-1:] if status else []
    return last[0].split(": ", 1)[1] if last and ".py:" in last[0] else last[0] if last else ""


def once(command, case, limit, place, env=None):
    """One run, in a folder of its own below place, with the files of the case."""
    try:
        with tempfile.TemporaryDirectory(dir=place) as home:
            cases.lay(case, home)
            r = subprocess.run([*command, *case.args], input=case.stdin, capture_output=True, timeout=limit, cwd=home, env=env)
            files = cases.content(home, cases.MOST_LEFT)
        return Result(r.returncode, r.stdout, r.stderr[-4000:], files or {})
    except subprocess.TimeoutExpired:
        return Result("no end")


def native(program, case, limit, place):
    return once([program], case, limit, place)


def options(source):
    """Options for Python that keep the settings of the user out, but let the program import its own files."""
    if source not in kinds:
        kinds[source] = ["-E", "-s", "-B"] if len(modules.files(source)) > 1 else ["-I"]
    return kinds[source]


kinds = {}


def python(source, case, limit, seed, place):
    """An ordinary run, for the second look at a difference."""
    r = once([sys.executable, *options(source), source], case, limit, place, {**os.environ, "PYTHONHASHSEED": str(seed)})
    return None if r.status == "no end" else r


def same(a, b):
    return a.status == b.status and a.out == b.out and a.files == b.files and error(a.status, a.err) == error(b.status, b.err)


def difference(a, b, what):
    """The first line in which Python's text a and the build's text b differ."""
    x, y = a.decode(errors="replace").split("\n"), b.decode(errors="replace").split("\n")
    i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))

    def at(z):
        return repr(z[i][:100]) if i < len(z) else "nothing more"
    return f"line {i + 1} of {what} is {at(y)}, but Python {'prints' if what == 'the output' else 'writes'} {at(x)}"


class Outcome:
    """What the comparison found."""

    def __init__(self):
        self.runs = self.differ = self.unstable = self.skipped = 0
        self.reached = 0, 0
        self.example = None  # (case, Python's result, the build's result)

    def text(self, given=True):
        """given: whether the author gave typical input. If not, say that all of it was made up."""
        lines = f"{self.reached[0]} of {self.reached[1]} lines reached"
        if not self.runs:
            return "not checked, because Python itself gives other results on each run or takes too long"
        if not self.differ:
            few = ". No typical input was given, so all inputs were made up and may miss what matters: give some with --sample, or options and files with --case" if not given else "" if self.reached[0] >= 0.8 * self.reached[1] else ". That is few: give a typical input with --sample, or options and files with --case, to check more of the program"
            if self.unstable:
                few = f". {self.unstable} more could not be compared, because Python itself gives other results on each run{few}"
            return f"matches Python on {self.runs} inputs, {lines}{few}"
        _, a, b = self.example
        if b.status == UNSUPPORTED:
            why = f"stops at a step that is not supported: {error(b.status, b.err)}"
        elif b.status == "no end":
            why = "does not end"
        elif b.status and not a.status:
            why = f"stops with an error that Python does not give: {error(b.status, b.err)}"
        elif a.out != b.out:
            why = difference(a.out, b.out, "the output")
        elif a.files != b.files:
            name = next(n for n in sorted({*a.files, *b.files}) if a.files.get(n) != b.files.get(n))
            if name in a.files and name in b.files:
                why = difference(a.files[name], b.files[name], f"the file {name}")
            else:
                why = f"leaves no {name}, but Python does" if name in a.files else f"leaves {name}, but Python does not"
        else:
            why = f"ends with {error(b.status, b.err) or b.status!r}, but Python with {error(a.status, a.err) or a.status!r}"
        return f"differs from Python on {self.differ} of {self.runs} inputs ({lines}): {why}"


def compare(found, reached, program, source):
    """Run the build on the cases that CPython has run. Its runs can change files only in folders made for them."""
    # A thread of its own does the work, because the limit holds for a thread until it ends.
    with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(1) as ex:
        return ex.submit(judge, found, reached, os.path.abspath(program), os.path.abspath(source), home).result()


def judge(found, reached, program, source, home):
    sandbox.only(home)
    out = Outcome()
    out.reached = reached
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        found = [r for r in found if r[1].status is not None or r[3]]
        out.skipped = sum(r[1].status is None for r in found)
        found = [r for r in found if r[1].status is not None]
        endless = []

        def one(r):
            if len(endless) >= 4:
                return None  # the build is wrong already, and waiting for more of these would take minutes
            b = native(program, r[0], r[2] * 4 + 3, home)
            if b.status == "no end":
                endless.append(r)
            return b
        got = [(r, b) for r, b in zip(found, ex.map(one, found)) if b is not None]
        wrong = [(*r, b) for r, b in got if not same(r[1], b)]
        wrong.sort(key=lambda w: w[0].size())
        real, looks = [], 0
        for case, a, took, _, b in wrong:
            if len(real) < 3 and looks < 40:
                # A second look: the program may print other things on each run, or notice how it was started.
                looks += 1
                first = python(source, case, took * 5 + 10, 0, home)
                # The order in which Python prints a set of texts changes with the seed, and small sets often look alike.
                if first is None or any((x := python(source, case, took * 5 + 10, seed, home)) is None or not same(first, x) for seed in range(1, 8)):
                    out.unstable += 1
                    continue
                if same(first, b):
                    continue
                a = first
            elif not real:
                out.unstable += 1  # each of the 40 looks says so
                continue
            real.append((case, a, b, took))
        out.runs, out.differ = len(got) - out.unstable, len(real)
        if real:
            out.example = smaller(source, program, *real[0], home)
    return out


def smaller(source, program, case, a, b, took, home, seconds=5.0):
    """Leave out lines of the input and of the files as long as the results still differ."""
    end = time.monotonic() + (0 if b.status == "no end" else seconds)  # without an end each try would wait again
    for part, data in enumerate(case.parts()):
        lines = data.split(b"\n")
        step = max(1, len(lines) // 2)
        while step and time.monotonic() < end:
            i, less = 0, False
            while i < len(lines) and time.monotonic() < end:
                new = lines[:i] + lines[i + step:]
                less_case = case.with_part(part, b"\n".join(new))
                x, y = python(source, less_case, took * 3 + 5, 0, home), native(program, less_case, took * 5 + 5, home)
                if new and x is not None and not same(x, y):
                    lines, case, a, b, less = new, less_case, x, y, True
                else:
                    i += step
            step = step if less and step == 1 else step // 2
    return case, a, b
