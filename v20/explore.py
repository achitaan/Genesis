"""Run a program under CPython on many inputs, for `genesis.py build --check`.

explore.py PROGRAM RECORDS RUNS SECONDS SEED < samples (pickled list of cases)

The folder of RECORDS has an empty folder `runs` for the work.

The samples run first. More cases are then made from them, and from the words in the program itself, by small random
changes of the input, the files and the command line. A case that reaches a new line or branch of the program is kept as
a start for further changes. Every run is a fork of this process, in a folder with only the files of the case, and what
it printed and left there is written to RECORDS. Several run at the same time. SECONDS is the time of all runs together.

Nothing outside these folders can be changed. Where the system can't ensure that, only the input is changed, because a
made command line or file could name a place that the program then writes to or deletes.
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
import time
import traceback
import types
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
sys.path.insert(0, HERE)
import cases  # noqa: E402
import modules  # noqa: E402
import sandbox  # noqa: E402
from cases import Case, Result  # noqa: E402
sys.path.remove(HERE)  # the program must not find the modules of the compiler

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


def outside(word):
    """Whether a word looks like a path that leads out of the folder of the run."""
    return re.search(r"(^|[=:])[/~]|(^|[/=:])\.\.(/|$)", word) is not None


class Maker:
    """Makes new cases from earlier ones."""

    def __init__(self, words, given, rng, safe):
        self.rng, self.words, self.safe = rng, words, safe
        samples = [data.decode("utf-8", "replace") for c in given for data in c.parts() if data.isascii() or b"\0" not in data]
        self.options = [w for w in words if re.fullmatch(r"--?[A-Za-z][\w-]*", w)]
        self.names = list(dict.fromkeys(n.rstrip("/") for c in given for n, _ in c.files))
        self.values = list(dict.fromkeys(a for c in given for a in c.args))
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

    def argument(self, near=None):
        """Never a place outside the folder of the run, unless a sample has it, although the guard would stop the program there."""
        r, k = self.rng, self.rng.random()
        if near is not None and near.startswith("-") and self.options and k < 0.6:
            return r.choice(self.options)
        some = [x for x in (self.options, self.names, self.values) if x]
        new = r.choice(r.choice(some)) if some and k < 0.8 else self.token(near)
        return new if new in self.values or not outside(new) else "x"

    def command(self, args):
        r, args = self.rng, list(args)
        for _ in range(r.choice((1, 1, 2))):
            k, i = r.random(), r.randrange(len(args)) if args else 0
            if args and k < 0.4:
                args[i] = self.argument(args[i])
            elif args and k < 0.6:
                del args[i]
            elif len(args) > 1 and k < 0.7:
                j = r.randrange(len(args))
                args[i], args[j] = args[j], args[i]
            else:
                new = self.argument()
                args[i:i] = [new, self.argument()] if new.startswith("-") and r.random() < 0.5 else [new]
        return tuple(a.replace("\0", "") for a in args)

    def binary(self, data):
        r, data = self.rng, bytearray(data)
        for _ in range(r.choice((1, 1, 2, 4))):
            i, k = r.randrange(len(data) + 1), r.random()
            data[i:i + (k < 0.7)] = b"" if k > 0.85 or k < 0.1 else bytes([r.randrange(256)])
        return bytes(data)

    def case(self, case, shorter=False):
        """A changed case: another command line, or another content of stdin or of a file, or a file less."""
        r = self.rng
        if self.safe and (case.args or case.files) and r.random() < 0.2:
            case = case._replace(args=self.command(case.args))
            if r.random() < 0.7:
                return case
        if self.safe and case.files and r.random() < 0.05:
            i = r.randrange(len(case.files))
            return case._replace(files=case.files[:i] + case.files[i + 1:])
        parts = case.parts()
        spots = [i for i, data in enumerate(parts) if data and (i == 0 or self.safe)] or [0]
        i = r.choice(spots)
        if i and b"\0" in parts[i]:
            return case.with_part(i, self.binary(parts[i]))
        text = parts[i].decode("utf-8", "replace")
        if shorter:
            text = "\n".join(text.split("\n")[:r.randint(1, text.count("\n") + 1)])
        new = self.change(text)[:50000]
        if (case.args or case.files) and {w for w in new.split() if outside(w)} - {w for w in self.tokens if outside(w)}:
            return case  # a place in a file may be one that the program writes to
        return case.with_part(i, new.encode("utf-8", "replace"))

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
    def __init__(self, path):
        self.path, self.count = str(path), 0
        source = Path(path).read_bytes()
        self.tree = ast.parse(source)
        self.code = compile(source, self.path, "exec", dont_inherit=True)
        self.seen = set()
        # The other files of the program are imported by each run.
        others = modules.files(self.path)[1:]
        self.trees, self.codes, self.hidden = [self.tree], [self.code], set()
        self.several = bool(others)
        for p in others:
            try:
                self.trees.append(ast.parse(p.read_bytes()))
                self.codes.append(compile(p.read_bytes(), str(p), "exec", dont_inherit=True))
            except (SyntaxError, ValueError):
                continue
            self.hidden.add(".".join(p.relative_to(Path(self.path).parent).with_suffix("").parts).removesuffix(".__init__"))
        self.files = {c.co_filename: i for i, c in enumerate(self.codes)}
        # Modules of Python that the program needs are loaded once, before the forks.
        for n in [n for t in self.trees for n in ast.walk(t)]:
            for name in ([a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module else []):
                if name.split(".")[0] in sys.stdlib_module_names and name.split(".")[0] not in self.hidden:
                    try:
                        __import__(name)
                    except ImportError:
                        pass

    def child(self, case, fds, places, limit, home):
        os.mkdir(home)
        cases.lay(case, home)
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
            # By id, since Python takes long to hash a code object. The object is kept, so that no other gets its id.
            k = id(code)
            if k not in numbers:
                numbers[k] = code.co_filename in self.files and (self.files[code.co_filename], code.co_firstlineno, code.co_name), code
            return numbers[k][0]

        def line(code, n):
            if where := ours(code):
                hit.add((where[0], n))
            return m.DISABLE

        def branch(code, at, to):
            where = ours(code)
            if not where:
                return m.DISABLE
            ways = both.setdefault((id(code), at), set())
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
        sys.argv = [self.path, *case.args]
        if self.several:
            sys.dont_write_bytecode = True
            sys.path.insert(0, os.path.dirname(self.path))
            for name in self.hidden:  # not those of the same name that this process uses
                sys.modules.pop(name, None)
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

    def start(self, case, limit, given):
        run = Run()
        run.case, run.given, run.fds, run.places = case, given, [file_of(case.stdin), file_of(), file_of()], file_of()
        self.count += 1
        run.home = f"run{self.count}"
        run.began = time.monotonic()
        run.until = run.began + limit
        run.pid = os.fork()
        if run.pid == 0:
            try:
                self.child(case, run.fds, run.places, limit, run.home)
            finally:
                os._exit(99)
        run.end = os.pidfd_open(run.pid)
        return run

    def finish(self, run, ready):
        """The result, and whether the run reached something new."""
        if not ready:
            os.kill(run.pid, signal.SIGKILL)
        status = os.waitstatus_to_exitcode(os.waitpid(run.pid, 0)[1])
        run.took = time.monotonic() - run.began
        os.close(run.end)
        files = cases.content(run.home, cases.MOST_LEFT)
        shutil.rmtree(run.home, ignore_errors=True)
        os.close(run.fds[0])
        out, cut = content(run.fds[1])
        err, _ = content(run.fds[2])
        hit, _ = content(run.places)
        new = set()
        if hit and ready:
            new = pickle.loads(hit) - self.seen
            self.seen |= new
        if not ready or status < 0 or cut or files is None or not hit or err.startswith((b"RecursionError", b"MemoryError")):
            status = None
        return Result(status, out, err, files or {}), bool(new)


def main():
    path, records, runs, seconds, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
    samples = pickle.load(sys.stdin.buffer)
    path = os.path.abspath(path)
    records = open(records, "wb")
    stopped = []
    signal.signal(signal.SIGTERM, lambda *_: stopped.append(1))
    rng = random.Random(seed)
    runner = Runner(path)
    together = max(1, min(4, os.cpu_count() or 1) - 1)  # one core is left to the compiler
    start = time.monotonic()
    home = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), "runs")
    os.chdir(home)
    safe = sandbox.only(home)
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
                result, new = runner.finish(r, r.end in ended)
                spent += r.took
                pickle.dump((r.case, result, r.took, r.given), records)
                records.flush()
                if (new or r.given) and r.case.size() < 50000 and result.status is not None:
                    kept.append((r.case, (bool(r.case.args and result.status), r.took)))

    def one(case, limit, given):
        if case in done:
            return
        done.add(case)
        wait(together - 1)
        busy.append(runner.start(case, limit, given))
    for case in samples:
        one(case, SAMPLE_LIMIT, True)
    wait(0)
    spent = 0.0
    given = [c for c, _ in kept]
    maker = Maker(words_of(ast.Module(runner.trees, [])), given, rng, safe)
    for case in given[:3] or [Case()]:
        for data in (b"", b"\n"):
            one(case._replace(stdin=data), LIMIT, False)
        if safe:
            one(case._replace(args=()), LIMIT, False)
            if case.args or case.files:
                for option in maker.options[:40]:
                    one(case._replace(args=(*case.args, option)), LIMIT, False)
                    one(case._replace(args=(option, maker.argument(), *case.args)), LIMIT, False)
            for i in range(min(8, len(case.files))):
                one(case.with_part(i + 1, b""), LIMIT, False)
                one(case._replace(files=case.files[:i] + case.files[i + 1:]), LIMIT, False)
    wait(0)
    tries = 0
    while len(done) < runs and tries < runs * 3 and spent < seconds and time.monotonic() - start < seconds + SAMPLE_LIMIT and not stopped:
        tries += 1
        if kept:
            # Two of the kept cases, and of these the faster one, because slow ones would use up
            # the time. With a command line first the one that ended well, because most made command lines are refused.
            case = min((rng.choice(kept[-60:] if rng.random() < 0.6 else kept) for _ in range(2)), key=lambda p: p[1])[0]
        else:
            case = Case()
        one(maker.case(case, rng.random() < 0.05), LIMIT, False)
    wait(0)
    os.chdir("/")
    total = {(i, n) for i, code in enumerate(runner.codes) for f in codes(code) for _, _, n in f.co_lines() if n}
    pickle.dump(("reached", len(runner.seen & total), len(total)), records)


def codes(code):
    yield code
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            yield from codes(c)


if __name__ == "__main__":
    main()
