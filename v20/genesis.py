#!/usr/bin/env python3
"""Genesis 2 experiment: check and compile ordinary Python programs."""
import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import background  # noqa: E402
import cases  # noqa: E402
import check  # noqa: E402
from clock import Clock  # noqa: E402
from desugar import Desugar  # noqa: E402
from emit import Emit  # noqa: E402
import fast  # noqa: E402, F401
import modules  # noqa: E402
import notes  # noqa: E402
import sandbox  # noqa: E402
import types_  # noqa: E402
from infer import Infer  # noqa: E402
from idioms import Idioms  # noqa: E402
from library import Library, placed  # noqa: E402
from marks import Marks, causes  # noqa: E402
from octets import Octets  # noqa: E402
from usual import Usual  # noqa: E402
from shims import Shims  # noqa: E402
from shadow import unshadow  # noqa: E402
from types_ import Again, Refused  # noqa: E402

CXX = os.environ.get("GENESIS_CXX", "g++-14")
# The parts of -O2 that pay for these programs. The rest of it nearly doubles the time of a build, for 3% of speed.
FLAGS = ["-std=c++20", "-O1", "-finline-small-functions", "-fstrict-aliasing", "-foptimize-sibling-calls", "-fcrossjumping", "-freorder-blocks-and-partition", "-fipa-sra", "-w", "-fno-plt"]


class Report:
    def __init__(self, proved, handled, open_):
        self.proved, self.handled, self.open = proved, handled, open_


def class_names(tree):
    """How Python prints each class of the program: <class '__main__.Shape'>."""
    found = []

    def look(node, path):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, ast.ClassDef):
                enum = any(ast.unparse(b).split(".")[-1] in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag") for b in n.bases)
                found.append((n.name, f"<{'enum' if enum else 'class'} '{'' if enum else getattr(n, 'home_', '__main__') + '.'}{path}{n.name}'>"))
                look(n, f"{path}{n.name}.")
            else:
                look(n, f"{path}{n.name}.<locals>." if isinstance(n, ast.FunctionDef) else path)
    look(tree, "")
    names = [n for n, _ in found]
    tree.class_names = {n: text for n, text in found if names.count(n) == 1}


def analyse(path, start=0, lenient=False):
    sys.setrecursionlimit(20000)
    joined = modules.Joined(path)
    try:
        return found(joined, path, start, lenient)
    except Refused as e:
        if e.file is None:
            e.file, e.line = joined.place(e.line) if e.line else (str(path), 0)
        raise


def found(joined, path, start, lenient):
    """The program with all its types."""
    src = joined.source
    first = None
    # Small functions that are used with several types get a copy for each call, if the program needs that.
    # Named tuples are values unless the program needs their class at run time; then they become objects.
    # Types that keep growing are folded into one type that contains itself, if the program needs that.
    named = (False, True) if "amedtuple" in src or "amedTuple" in src else (False,)
    ways = [(o, g, False) for g in (False, True) for o in named] + [(o, False, True) for o in named]
    endless, hints = start > 0, set()
    for way, (objects, generic, types_.folding) in enumerate(ways):
        if way < start:
            continue
        if types_.folding and not endless:
            break
        try:
            while True:
                tree = joined.tree()
                tree.tuple_objects, tree.hints = objects, hints
                placed.count, tree.path = 0, str(path)
                class_names(tree)
                types_.shown.clear()
                unshadow(tree)
                Usual(tree).run()
                Marks(tree).run()
                Marks(tree).docs()
                causes(tree)
                Shims(tree).run()
                notes.mark(tree)
                Idioms(tree).run()
                Library(tree, generic).modules(early=True)
                Octets(tree).run()
                Clock(tree).run()
                Library(tree, generic).run()
                s = Infer(notes.spread(Desugar(tree).run()), Path(path).name)
                s.lenient, s.doubts, s.joined = lenient, [], joined
                try:
                    s.run()
                    s.code, s.way = Emit(s).program(), way
                    if s.doubts:
                        # Python would hardly fail here. More likely the types are wrong, and then the program must not be built.
                        line, why = min(s.doubts)
                        raise Refused(line, f"this step can never succeed with the types found here: {why}. {types_.MIXED}")
                    return s
                except Again as e:
                    new = getattr(e, "hints", {e.hint}) - hints
                    if not new and e.hint[0] == "keeping an iterator":
                        new = {("send() on any generator", *e.hint[1:])} - hints
                    if not new:
                        raise
                    hints |= new
        except Refused as e:
            if os.environ.get("GENESIS_DEBUG"):
                print(f"objects={objects} generic={generic} folding={types_.folding}: {e.line}: {e.msg}", file=sys.stderr)
            first = first or e
            endless |= "did not settle" in e.msg
    if not lenient and first and ("can never succeed with the types" in first.msg or getattr(first, "always", False)):
        # No way finds every type, so accept statements that stop the program if they are reached.
        try:
            return found(joined, path, start, True)
        except Refused:
            pass
    raise first or Refused(0, "there is no other way to find the types")


def report(s):
    """Split the obligations into proved, covered by a handler, and open."""
    proved, unproved = 0, []
    for ok, exc, text, line, cover, f in s.obs.values():
        if ok:
            proved += 1
        else:
            unproved.append([exc, text, line, cover, f])
    # An uncovered failure in f is still handled if every call that can reach f sits under a handler.
    escapes = {}

    def escaping(f, exc, busy):
        if f is s.main:
            return True
        if (f, exc) in busy:
            return False
        sites = [(g, c) for g, h, c in s.sites if h is f]
        sites += [(g, []) for g in s.r.funs.values() if f in g.calls and not any(a is g for a, _ in sites)]
        return any(not any(s.is_exc(exc, c) for c in cover) and escaping(g, exc, busy | {(f, exc)}) for g, cover in sites)
    open_, handled = [], []
    for exc, text, line, cover, f in unproved:
        if cover or not escapes.setdefault((f, exc), escaping(f, exc, frozenset())):
            handled.append((line, exc, text))
        else:
            open_.append((line, exc, text))
    for ok, line, text in s.loops_open.values():
        if ok:
            proved += 1
        else:
            open_.append((line, "endless loop", text))
    return Report(proved, sorted(set(handled)), sorted(set(open_)))


def compile_(s, out, extra=()):
    code = s.code
    extra = (*extra, *os.environ.get("GENESIS_CXXFLAGS", "").split())
    if not any("sanitize" in x or x == "-O0" for x in extra) and (os.cpu_count() or 1) > 1:
        extra = ("-flto=auto", *extra)  # optimizes parts of the program at the same time
    pch = HERE / "build"
    pch.mkdir(exist_ok=True)
    tag = "".join(c if c.isalnum() else "_" for c in "".join(extra))
    gch = pch / f"rt{tag}" / "rt.hpp.gch"
    if not gch.exists() or gch.stat().st_mtime < max((HERE / f).stat().st_mtime for f in ("rt.hpp", "exact.hpp", "rx.hpp", "lib.hpp", "unicode.inc")):
        gch.parent.mkdir(exist_ok=True)
        tmp = gch.with_suffix(f".{os.getpid()}")
        subprocess.run([CXX, *FLAGS, *extra, "-x", "c++-header", HERE / "rt.hpp", "-o", tmp], check=True)
        tmp.replace(gch)
    with tempfile.TemporaryDirectory() as tmp:
        cpp = Path(tmp) / "program.cpp"
        cpp.write_text(code)
        if os.environ.get("GENESIS_KEEP"):
            Path(os.environ["GENESIS_KEEP"]).write_text(code)
        r = subprocess.run([CXX, *FLAGS, *extra, "-I", gch.parent, "-I", HERE, cpp, "-o", out, *([] if any("sanitize" in x for x in extra) else ["-static-libstdc++", "-static-libgcc"]), "-l:libgmp.a"], capture_output=True, text=True)
        if r.returncode:
            raise Refused(0, "internal error: the generated C++ does not compile\n" + "\n".join(x for x in r.stderr.splitlines() if "error" in x)[:3000])


def build(s, source, out):
    """Compile; if g++ can't take the types that were found, try the other ways to find them."""
    try:
        return compile_(s, out)
    except Refused as e:
        first = e
    while True:
        try:
            s = analyse(source, s.way + 1)
        except Refused:
            raise first
        try:
            return compile_(s, out)
        except Refused:
            pass


def keep_python(source, out):
    """An executable that runs the unchanged source with CPython."""
    paths, text = modules.files(source), Path(source).read_text(encoding="utf-8")
    Path(out).unlink(missing_ok=True)
    if len(paths) > 1:
        with open(out, "wb") as f:
            f.write(b"#!/usr/bin/env python3\n")
            with zipfile.ZipFile(f, "w") as z:
                for d in sorted({d for p in paths for d in p.relative_to(paths[0].parent).parents if d.name}):
                    z.mkdir(str(d))  # Python finds no packages without __init__.py otherwise
                for p in paths:
                    z.write(p, "__main__.py" if p == paths[0] else p.relative_to(paths[0].parent))
        Path(out).chmod(0o755)
        return
    Path(out).write_text(f"#!/usr/bin/env python3\n# Not compiled by Genesis: this runs {Path(source).name} with CPython.\nexec(compile({ascii(text)}, {ascii(str(source))}, 'exec', dont_inherit=True))\n", encoding="utf-8")
    Path(out).chmod(0o755)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["prove", "build", "run", "wait"])
    p.add_argument("source")
    p.add_argument("-o", dest="out")
    p.add_argument("--strict", action="store_true", help="refuse a program unless everything is proved or handled")
    p.add_argument("--fallback", action=argparse.BooleanOptionalAction, help="with build and run: when a program can't be compiled or fails the check, say why and let Python run it. This is the default; --no-fallback refuses it instead, and so do --strict and --same-as")
    p.add_argument("--check", action=argparse.BooleanOptionalAction, help="with build: run the program on many inputs, in Python and as built, and don't hand over a native program if the results differ. This is the default")
    p.add_argument("--sample", action="append", default=[], metavar="FILE", help="for the check: a file, or a folder of files, with typical input for the program; may be repeated")
    p.add_argument("--case", action="append", default=[], metavar="FOLDER", help="for the check: a folder with a typical command line in `args`, input in `stdin` and the files the program starts with in `files/`; may be repeated")
    p.add_argument("--same-as", metavar="ORIGINAL", help="for the check: compare the build with this program instead, of which the source is an edited copy")
    p.add_argument("--background", action="store_true", help="with build: build a copy of the program as it is now, and return at once; wait gives the result")
    p.add_argument("--earlier", action="store_true", help="with wait: only the builds before the newest one")
    p.add_argument("args", nargs="*")
    a = p.parse_args()
    if a.background and a.command != "build" or a.earlier and a.command != "wait":
        p.error("--background goes with build, and --earlier with wait")
    if (a.sample or a.case or a.same_as) and (a.check is False or a.command != "build") or a.check and a.command != "build":
        p.error("--check goes with build, and --sample, --case and --same-as go with the check")
    if a.fallback and (a.strict or a.same_as or a.command not in ("build", "run")):
        p.error("--fallback goes with build or run, and not with --strict or --same-as")
    asked = a.check or bool(a.sample or a.case or a.same_as)
    a.check = a.command == "build" and a.check is not False
    if a.fallback is None:
        # An edited copy that differs from its original is wrong in Python too.
        a.fallback = a.command in ("build", "run") and not a.strict and not a.same_as
    out = a.out or Path(a.source).stem
    if a.command == "wait":
        return background.wait(a.source, out, a.earlier)
    if not Path(a.source).is_file():
        p.error(f"there is no file {a.source}")
    if a.command == "build" and (Path(out).is_dir() or Path(out).exists() and Path(out).samefile(a.source)):
        p.error(f"{out} is {'a folder' if Path(out).is_dir() else 'the source'}: name the program with -o")
    given = cases.read(a.sample, a.case, a.args) if a.check else []
    if a.background:
        options = ["--strict"] * a.strict + ["--check"] * bool(asked) + ["--no-check"] * (not a.check) + ["--fallback" if a.fallback else "--no-fallback"]
        background.start(a.source, out, given, options, a.same_as)
        print(f"{a.source}: building in the background. This version counts as built only when `wait` says so.", file=sys.stderr)
        return 0
    if a.check and not asked and not sandbox.possible():
        # Nobody asked for the runs, so they must not be able to change anything.
        a.check = False
        print(f"{a.source}: not checked against Python, because this system can't keep the runs inside their own folder. --check does it anyway", file=sys.stderr)
    python = None
    try:
        s = analyse(a.source)
        r = report(s)
        if a.command == "prove" or (a.strict and r.open):
            to = sys.stdout if a.command == "prove" else sys.stderr
            for line, exc, text in r.open:
                kind = "not proved to end" if exc == "endless loop" else "checked at run time"
                print(f"{':'.join(map(str, s.joined.place(line)))}: {kind}: {text}" + ("" if exc == "endless loop" else f" ({exc})"), file=to)
            loops = sum(e == "endless loop" for _, e, _ in r.open)
            print(f"{r.proved} proved, {len(r.handled)} handled by except, {len(r.open) - loops} checked at run time, {loops} loops not proved to end", file=to)
        if a.strict and r.open:
            print("refused by --strict", file=sys.stderr)
            return 1
        if a.command == "prove":
            return 0
        if a.command == "build":
            if a.check:
                # Not before the compiler has accepted the program: what it accepts can't start other programs or use the network.
                python = check.Python(a.same_as or a.source, given)
                return checked(a, s, out, python, bool(given))
            build(s, a.source, out)
            print(f"{a.source}: native, not checked against Python", file=sys.stderr)
            return 0
        with tempfile.TemporaryDirectory() as tmp:
            build(s, a.source, f"{tmp}/program")
            return subprocess.run([f"{tmp}/program", *a.args]).returncode
    except SyntaxError as e:
        print(f"{a.source}:{e.lineno}: {e.msg}", file=sys.stderr)
    except Refused as e:
        return refused(a, f"{e.file or a.source}:{e.line}: {modules.HIDDEN.sub('', e.msg)}")
    except Exception as e:
        if not a.fallback:
            raise
        return refused(a, f"{a.source}: internal error: {type(e).__name__}: {e}")
    finally:
        if python:
            python.close()
    return 1


def checked(a, s, out, python, given):
    """Build, and hand the program over only if it does what Python does on every input tried."""
    out = Path(out)
    new = out.with_name(f".{out.name}.{os.getpid()}")
    truth = a.same_as or a.source
    try:
        build(s, a.source, new)
        found, reached = python.results()
        if not found:
            raise Refused(0, "the check could not run the program in Python")
        r = check.compare(found, reached, new, truth)
        if r.differ:
            example = out.with_name(out.name + ".input")
            case = r.example[0]
            cases.save(case, example)
            if not case.args and not case.files:
                shutil.rmtree(example)
                example.write_bytes(case.stdin)
            return refused(a, f"{a.source}: {r.text()}. The input is in {example}")
        new.replace(out)
        print(f"{a.source}: native, {r.text(given)}", file=sys.stderr)
        return 0
    finally:
        new.unlink(missing_ok=True)


def refused(a, why):
    print(why, file=sys.stderr)
    if not a.fallback:
        return 1
    print(f"{a.source}: NOT NATIVE: {'the program runs' if a.command == 'run' else f'{a.out or Path(a.source).stem} runs'} with Python, for the reason above, and is no faster than before", file=sys.stderr)
    if a.command == "build":
        keep_python(a.source, a.out or Path(a.source).stem)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        keep_python(a.source, f"{tmp}/program")
        return subprocess.run([f"{tmp}/program", *a.args]).returncode


if __name__ == "__main__":
    sys.exit(main())
