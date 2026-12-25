"""Run a program under CPython on many inputs, for `genesis.py build --check`.

explore.py PROGRAM RECORDS RUNS SECONDS SEED [ARGS…] < samples (pickled list of bytes)

The samples run first. More inputs are then made from them, and from the words in the program itself, by small random
changes. An input that reaches a new line or branch of the program is kept as a start for further changes. Every run is
a fork of this process, in an empty folder, and what it printed is written to RECORDS. Several run at the same time.
SECONDS is the time of all runs together.
"""
import ast
import io
import os
import pickle
import random
import re
import resource
import select
import shutil
import signal
import sys
import tempfile
import time
import traceback
import types
from pathlib import Path

LIMIT = 1.0  # seconds for one run on an input made here
SAMPLE_LIMIT = 10.0
MOST_OUTPUT = 4 << 20
LINE = sys.monitoring.events.LINE
BRANCH = sys.monitoring.events.BRANCH
ODD = ["0", "1", "-1", "2", "7", "10", "99", "100", "1000000", "x", "A", "-", "=", "", "1.5", "+3", "a b"]


def words_of(tree):
    """Words in the texts and names of the program: commands, options and the like."""
    found = {}

    def add(w):
        if w and len(w) <= 30:
            found.setdefault(w)
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and id(n) not in docs:
            if isinstance(n.value, str):
                add(n.value.strip()) if len(n.value.split()) == 1 else None
                for w in re.findall(r"[A-Za-z][\w-]*|\d+|[^\w\s]", n.value):
                    add(w)
            elif isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
                add(str(n.value))
        elif isinstance(n, ast.FunctionDef) and "_" in n.name:
            add(n.name.split("_", 1)[1])
    return list(found)


class Maker:
    """Makes new inputs from earlier ones."""

    def __init__(self, words, samples, rng):
        self.rng, self.words = rng, words
        self.lines = [x for s in samples for x in s.split("\n")]
        self.tokens = list(dict.fromkeys(t for x in self.lines for t in x.split()))[:2000]
        self.starts = list(dict.fromkeys(x.split()[0] for x in self.lines if x.split()))

    def token(self, near=None):
        r, k = self.rng, self.rng.random()
        if near and re.fullmatch(r"-?\d{1,15}", near) and k < 0.4:
            return str(r.choice([int(near) + 1, int(near) - 1, int(near) * 2, int(near) // 2, r.randint(0, 20), -int(near)]))
        if self.tokens and k < 0.65:
            return r.choice(self.tokens)
        if self.words and k < 0.9:
            return r.choice(self.words)
        return r.choice(ODD)

    def line(self):
        r = self.rng
        if self.lines and r.random() < 0.5:
            return r.choice(self.lines)
        first = r.choice(self.starts) if self.starts and r.random() < 0.5 else r.choice(self.words) if self.words else r.choice(ODD)
        rest = [str(r.randint(0, 12)) if r.random() < 0.5 else self.token() for _ in range(r.choice((0, 1, 1, 2, 2, 3, 4)))]
        return " ".join([first, *rest])

    def change(self, text):
        r = self.rng
        lines = text.split("\n")
        for _ in range(r.choice((1, 1, 2, 3, 5))):
            i, k = r.randrange(len(lines)), r.random()
            if k < 0.35:
                # One token of a line, with the spaces around it as they were.
                parts = re.split(r"(\s+)", lines[i])
                spots = [j for j in range(0, len(parts), 2) if parts[j]]
                if spots:
                    j = r.choice(spots)
                    how = r.random()
                    if how < 0.7:
                        parts[j] = self.token(parts[j])
                    elif how < 0.85:
                        parts[j:j + 2] = []
                    else:
                        parts[j] += " " + self.token()
                    lines[i] = "".join(parts)
                    continue
                k = 0.4
            if k < 0.65:
                for _ in range(r.choice((1, 1, 2, 4))):
                    lines.insert(r.randrange(len(lines) + 1), self.line())
            elif k < 0.75:
                del lines[i:i + r.choice((1, 1, 2, 5))]
                lines = lines or [""]
            elif k < 0.85:
                j = r.randrange(len(lines))
                lines[i], lines[j] = lines[j], lines[i]
            elif k < 0.92:
                lines.insert(i, lines[r.randrange(len(lines))])
            elif lines[i]:
                j = r.randrange(len(lines[i]))
                lines[i] = lines[i][:j] + r.choice(["", " ", r.choice("0123456789aZ#:,.()[]*/+-=<>|\"'"), lines[i][j] * 2]) + lines[i][j + 1:]
        return "\n".join(lines)


def file_of(data=b""):
    fd = os.memfd_create("x")
    os.write(fd, data) if data else None
    os.lseek(fd, 0, 0)
    return fd


def content(fd):
    size = os.fstat(fd).st_size
    text = os.pread(fd, min(size, MOST_OUTPUT), 0)
    os.close(fd)
    return text, size > MOST_OUTPUT


class Run:
    """One run that has started."""


class Runner:
    def __init__(self, path, args):
        self.path, self.args, self.count = str(path), args, 0
        source = Path(path).read_bytes()
        self.tree = ast.parse(source)
        self.code = compile(source, self.path, "exec", dont_inherit=True)
        self.seen = set()
        # Modules of Python that the program needs are loaded once, before the forks.
        for n in ast.walk(self.tree):
            for name in ([a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module else []):
                if name.split(".")[0] in sys.stdlib_module_names:
                    try:
                        __import__(name)
                    except ImportError:
                        pass

    def child(self, fds, places, limit, home):
        os.mkdir(home)
        os.chdir(home)
        for to, fd in enumerate(fds):
            os.dup2(fd, to)
        resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (int(limit) + 2, int(limit) + 2))
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        hit, both = set(), {}
        m, numbers = sys.monitoring, {}

        def ours(code):
            if code not in numbers:
                numbers[code] = code.co_filename == self.path and (code.co_firstlineno, code.co_name)
            return numbers[code]

        def line(code, n):
            if ours(code):
                hit.add(n)
            return m.DISABLE

        def branch(code, at, to):
            where = ours(code)
            if not where:
                return m.DISABLE
            ways = both.setdefault((code, at), set())
            ways.add(to)
            hit.add((*where, at, to))
            return m.DISABLE if len(ways) > 1 else None
        m.use_tool_id(m.COVERAGE_ID, "genesis")
        m.register_callback(m.COVERAGE_ID, LINE, line)
        m.register_callback(m.COVERAGE_ID, BRANCH, branch)
        main = types.ModuleType("__main__")
        main.__file__ = self.path
        main.__builtins__ = __builtins__
        sys.modules["__main__"] = main
        sys.argv = [self.path, *self.args]
        sys.stdin = io.TextIOWrapper(io.BufferedReader(io.FileIO(0, closefd=False)), encoding="utf-8", errors="strict")
        sys.stdout = io.TextIOWrapper(io.BufferedWriter(io.FileIO(1, "w", closefd=False)), encoding="utf-8", errors="strict")
        sys.stderr = io.TextIOWrapper(io.FileIO(2, "w", closefd=False), encoding="utf-8", errors="backslashreplace", write_through=True)
        status = 0
        out, err = sys.stdout, sys.stderr
        m.set_events(m.COVERAGE_ID, LINE | BRANCH)
        try:
            exec(self.code, main.__dict__)
        except SystemExit as e:
            if e.code is not None and not isinstance(e.code, int):
                print(e.code, file=err)
            status = 0 if e.code is None else e.code & 255 if isinstance(e.code, int) else 1
        except BaseException as e:
            status = 1
            m.set_events(m.COVERAGE_ID, 0)
            print("".join(traceback.format_exception_only(e)), file=err, end="")
        m.set_events(m.COVERAGE_ID, 0)
        try:
            out.flush()
        except ValueError:
            pass
        os.write(places, pickle.dumps(hit))
        os._exit(status)

    def start(self, data, limit, given):
        run = Run()
        run.data, run.given, run.fds, run.places = data, given, [file_of(data), file_of(), file_of()], file_of()
        self.count += 1
        run.home = f"run{self.count}"
        run.began = time.monotonic()
        run.until = run.began + limit
        run.pid = os.fork()
        if run.pid == 0:
            try:
                self.child(run.fds, run.places, limit, run.home)
            finally:
                os._exit(99)
        run.end = os.pidfd_open(run.pid)
        return run

    def finish(self, run, ready):
        """(status, output, errors, whether it reached something new); the status is None if there is no result to compare."""
        if not ready:
            os.kill(run.pid, signal.SIGKILL)
        status = os.waitstatus_to_exitcode(os.waitpid(run.pid, 0)[1])
        run.took = time.monotonic() - run.began
        os.close(run.end)
        shutil.rmtree(run.home, ignore_errors=True)
        os.close(run.fds[0])
        out, cut = content(run.fds[1])
        err, _ = content(run.fds[2])
        hit, _ = content(run.places)
        new = set()
        if hit and ready:
            new = pickle.loads(hit) - self.seen
            self.seen |= new
        if not ready or status < 0 or cut or not hit or err.startswith((b"RecursionError", b"MemoryError")):
            status = None
        return status, out, err, bool(new)


def main():
    path, records, runs, seconds, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
    samples = pickle.load(sys.stdin.buffer)
    path = os.path.abspath(path)
    records = open(records, "wb")
    stopped = []
    signal.signal(signal.SIGTERM, lambda *_: stopped.append(1))
    rng = random.Random(seed)
    runner = Runner(path, sys.argv[6:])
    together = max(1, min(4, os.cpu_count() or 1) - 1)  # one core is left to the compiler
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as home:
        os.chdir(home)
        kept, done = [], set()

        busy, spent = [], 0.0

        def wait(most):
            """Until no more than this many runs are left."""
            nonlocal spent
            while len(busy) > most:
                ended = select.select([r.end for r in busy], [], [], max(0, min(r.until for r in busy) - time.monotonic()))[0]
                now = time.monotonic()
                for r in [r for r in busy if r.end in ended or r.until <= now]:
                    busy.remove(r)
                    status, out, err, new = runner.finish(r, r.end in ended)
                    spent += r.took
                    pickle.dump((r.data, status, out, err, r.took, r.given), records)
                    records.flush()
                    if (new or r.given) and len(r.data) < 50000 and status is not None:
                        kept.append((r.data.decode("utf-8", "replace"), r.took))

        def one(data, limit, given):
            if data in done:
                return
            done.add(data)
            wait(together - 1)
            busy.append(runner.start(data, limit, given))
        for data in samples:
            one(data, SAMPLE_LIMIT, True)
        wait(0)
        spent = 0.0
        given = [s for s, _ in kept]
        maker = Maker(words_of(runner.tree), given, rng)
        for data in (b"", b"\n"):
            one(data, LIMIT, False)
        wait(0)
        tries = 0
        while len(done) < runs and tries < runs * 3 and spent < seconds and time.monotonic() - start < seconds + SAMPLE_LIMIT and not stopped:
            tries += 1
            if kept:
                # Two of the kept inputs, and of these the faster one: slow inputs would use up the time.
                text = min((rng.choice(kept[-60:] if rng.random() < 0.6 else kept) for _ in range(2)), key=lambda p: p[1])[0]
            else:
                text = ""
            if rng.random() < 0.05:
                text = "\n".join(text.split("\n")[:rng.randint(1, text.count("\n") + 1)])
            one(maker.change(text)[:50000].encode("utf-8", "replace"), LIMIT, False)
        wait(0)
        os.chdir("/")
    total = {n for f in codes(runner.code) for _, _, n in f.co_lines() if n}
    pickle.dump(("reached", len({n for n in runner.seen if isinstance(n, int)} & total), len(total)), records)


def codes(code):
    yield code
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            yield from codes(c)


if __name__ == "__main__":
    main()
