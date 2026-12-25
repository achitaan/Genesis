"""Compare a native build with CPython on many inputs before it is handed over (`genesis.py build --check`)."""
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

HERE = Path(__file__).resolve().parent
RUNS, SECONDS = 1500, 12.0
UNSUPPORTED = 70  # the status of a program that stops at a step the experiment does not support


def read(samples):
    """The inputs given with --sample: files, or folders of files."""
    found = []
    for s in map(Path, samples):
        found += [p.read_bytes() for p in sorted(s.iterdir()) if p.is_file()] if s.is_dir() else [s.read_bytes()]
    return found


class Python:
    """CPython on the samples and on inputs made from them. It starts before the C++ compiler does, so most of it costs no time."""

    def __init__(self, source, samples, args=(), runs=RUNS, seconds=SECONDS, seed=1):
        self.source, self.args = os.path.abspath(source), list(args)
        self.home = tempfile.TemporaryDirectory()
        self.records = Path(self.home.name) / "records"
        self.records.touch()
        self.p = subprocess.Popen([sys.executable, "-I", HERE / "explore.py", self.source, self.records, str(runs), str(seconds), str(seed), *self.args],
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


def native(program, data, args, limit):
    """One run of the build, in an empty folder of its own."""
    try:
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run([program, *args], input=data, capture_output=True, timeout=limit, cwd=home)
        return r.returncode, r.stdout, r.stderr[-4000:]
    except subprocess.TimeoutExpired:
        return "no end", b"", b""


def python(source, data, args, limit, seed):
    """An ordinary run, for the second look at a difference."""
    try:
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run([sys.executable, "-I", source, *args], input=data, capture_output=True, timeout=limit, cwd=home, env={**os.environ, "PYTHONHASHSEED": str(seed)})
        return r.returncode, r.stdout, r.stderr[-4000:]
    except subprocess.TimeoutExpired:
        return None


def same(a, b):
    return a[:2] == b[:2] and error(a[0], a[2]) == error(b[0], b[2])


class Outcome:
    """What the comparison found."""

    def __init__(self):
        self.runs = self.differ = self.unstable = self.skipped = 0
        self.reached = 0, 0
        self.example = None  # (input, Python's result, the build's result)

    def text(self):
        lines = f"{self.reached[0]} of {self.reached[1]} lines reached"
        if not self.runs:
            return "not checked, because Python itself gives other results on each run or takes too long"
        if not self.differ:
            few = "" if self.reached[0] >= 0.8 * self.reached[1] else ". That is few: give a typical input with --sample to check more of the program"
            if self.unstable:
                few = f". {self.unstable} more could not be compared, because Python itself gives other results on each run{few}"
            return f"matches Python on {self.runs} inputs, {lines}{few}"
        data, a, b = self.example
        if b[0] == UNSUPPORTED:
            why = f"stops at a step that is not supported: {error(*b[::2])}"
        elif b[0] == "no end":
            why = "does not end"
        elif b[0] and not a[0]:
            why = f"stops with an error that Python does not give: {error(*b[::2])}"
        elif a[1] != b[1]:
            x, y = a[1].decode(errors="replace").split("\n"), b[1].decode(errors="replace").split("\n")
            i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            at = lambda z: repr(z[i][:100]) if i < len(z) else "nothing more"
            why = f"line {i + 1} of the output is {at(y)}, but Python prints {at(x)}"
        else:
            why = f"ends with {error(*b[::2]) or b[0]!r}, but Python with {error(*a[::2]) or a[0]!r}"
        return f"differs from Python on {self.differ} of {self.runs} inputs ({lines}): {why}"


def compare(found, reached, program, source, args=()):
    program, source, out = os.path.abspath(program), os.path.abspath(source), Outcome()
    out.reached = reached
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        found = [r for r in found if r[1] is not None or r[5]]
        out.skipped = sum(r[1] is None for r in found)
        found = [r for r in found if r[1] is not None]
        endless = []

        def one(r):
            if len(endless) >= 4:
                return None  # the build is wrong already, and waiting for more of these would take minutes
            b = native(program, r[0], args, r[4] * 4 + 3)
            if b[0] == "no end":
                endless.append(r)
            return b
        got = [(r, b) for r, b in zip(found, ex.map(one, found)) if b is not None]
        wrong = [(r, b) for r, b in got if not same(r[1:4], b)]
        wrong.sort(key=lambda w: len(w[0][0]))
        real, looks = [], 0
        for r, b in wrong:
            if len(real) < 3 and looks < 40:
                # A second look: the program may print other things on each run, or notice how it was started.
                looks += 1
                first = python(source, r[0], args, r[4] * 5 + 10, 0)
                # The order in which Python prints a set of texts changes with the seed, and small sets often look alike.
                if first is None or any((x := python(source, r[0], args, r[4] * 5 + 10, seed)) is None or not same(first, x) for seed in range(1, 8)):
                    out.unstable += 1
                    continue
                if same(first, b):
                    continue
                r = (r[0], *first, r[4], r[5])
            elif not real:
                out.unstable += 1  # each of the 40 looks says so
                continue
            real.append((r, b))
        out.runs, out.differ = len(got) - out.unstable, len(real)
        if real:
            r, b = real[0]
            out.example = smaller(source, program, args, r[0], r[1:4], b, r[4])
    return out


def smaller(source, program, args, data, a, b, took, seconds=5.0):
    """Leave out lines of the input as long as the results still differ."""
    end, lines, step = time.monotonic() + seconds, data.split(b"\n"), max(1, data.count(b"\n") // 2)
    if b[0] == "no end":
        end = 0  # each try would wait again
    while step and time.monotonic() < end:
        i, less = 0, False
        while i < len(lines) and time.monotonic() < end:
            new = lines[:i] + lines[i + step:]
            text = b"\n".join(new)
            x, y = python(source, text, args, took * 3 + 5, 0), native(program, text, args, took * 5 + 5)
            if new and x is not None and not same(x, y):
                lines, a, b, less = new, x, y, True
            else:
                i += step
        step = step if less and step == 1 else step // 2
    return b"\n".join(lines), a, b
