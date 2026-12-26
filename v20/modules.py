"""Programs that are split over several files become one module before anything else looks at them.

Each file of the program that is imported runs once, at the place of its first import, as in Python. So its statements
are put there. Names that would clash get a new one, which never shows: MARK encloses the part that does not belong to
the name. A name imported from a file is the same variable, unless one side changes it later; then it is a copy, as in
Python. Lines get numbers of their own in the order of the joined program, and `Joined.place` leads back to the file.
"""
import ast
import bisect
import pickle
import re
import sys
from pathlib import Path

from shadow import COMPS, SCOPES, bound
from types_ import Refused

MARK = "ǀ"
HIDDEN = re.compile(f"{MARK}[0-9]+{MARK}")
# Python has these loaded before the program starts, so a file of that name is never seen.
LOADED = {*sys.builtin_module_names, "os", "io", "abc", "codecs", "site", "stat", "encodings", "genericpath", "posixpath", "zipimport", "linecache"}
# What an imported file must not do when it is first imported inside a function, since it runs earlier here.
VISIBLE = {"print", "input", "open", "exit", "quit"}


def parse(path):
    """The tree of a file. `posixpath` is the module that `os.path` stands for on Linux."""
    tree = ast.parse(path.read_bytes(), str(path))
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name == "posixpath":
                    a.name, a.asname = "os.path", a.asname or a.name
        elif isinstance(n, ast.ImportFrom) and n.module == "posixpath" and not n.level:
            n.module = "os.path"
    return tree


class File:
    """One file of the program, or a folder without __init__.py."""

    def __init__(self, name, path, package):
        self.name, self.path, self.package = name, path, package
        self.tree = parse(path) if path else ast.Module([], [])
        self.body = []        # its statements without the imports of other files
        self.names = {}       # its global names: OWN, a Link, a File or a Std
        self.state = "new"    # new, running, done
        self.changed = set()  # the global names that functions or other files store
        self.number = 0
        self.doc, self.value = None, None  # value: the variable for the file itself, if the program needs one


class Link:
    """A name imported from another file."""

    def __init__(self, file, name):
        self.file, self.name = file, name


class Std:
    """A name bound by the import of a module of Python."""

    def __init__(self, text):
        self.text = text


class Own:
    pass


OWN = Own()


def find(root, name):
    """The path of the file (or None for a folder without __init__.py) and whether it is a package. None: not here."""
    parts = name.split(".")
    if parts[0] in LOADED:
        return None
    for i in range(1, len(parts)):
        up = root.joinpath(*parts[:i])
        if not up.is_dir() or i == 1 and not (up / "__init__.py").exists() and (parts[0] in sys.stdlib_module_names or up.with_suffix(".py").exists()):
            return None
    at = root.joinpath(*parts)
    if (at / "__init__.py").is_file():
        return at / "__init__.py", True
    if at.with_name(at.name + ".py").is_file():
        return at.with_name(at.name + ".py"), False
    if at.is_dir() and name not in sys.stdlib_module_names and any(at.rglob("*.py")):
        return None, True
    return None


def absolute(s, file):
    """The full name of the module in `from ... import`."""
    if not s.level:
        return s.module
    up = file.name.split(".") if file.name != "__main__" else []
    if not file.package:
        up = up[:-1]
    if not up or s.level > len(up):
        raise Refused(s.lineno, "attempted relative import with no known parent package" if not up else "attempted relative import beyond top-level package")
    return ".".join([*up[:len(up) - s.level + 1], *([s.module] if s.module else [])])


def files(path):
    """The source files of the program that starts at path, that one first. Files that can't be read end the search there."""
    path = Path(path).absolute()
    root, out, todo = path.parent, {path: ("__main__", False)}, [path]
    while todo:
        p = todo.pop()
        name, package = out[p]
        try:
            tree = ast.parse(p.read_bytes())
        except (SyntaxError, ValueError, OSError):
            continue
        at = File.__new__(File)
        at.name, at.package = name, package
        wanted = []
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                wanted += [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                try:
                    m = absolute(n, at)
                except Refused:
                    continue
                wanted += [m, *(f"{m}.{a.name}" for a in n.names)]
        for w in wanted:
            parts = w.split(".")
            for i in range(1, len(parts) + 1):
                got = find(root, ".".join(parts[:i]))
                if got and got[0] and got[0] not in out:
                    out[got[0]] = (".".join(parts[:i]), got[1])
                    todo.append(got[0])
    return [path, *sorted(p for p in out if p != path)]


class Joined:
    """The program as one tree."""

    def __init__(self, path):
        self.path = Path(path)
        self.root = self.path.absolute().parent
        self.files, self.order, self.names = {}, [], {}
        self.starts, self.places = [], []
        self.at, self.later = None, []
        paths = files(path)
        self.several = len(paths) > 1
        self.source = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in paths)
        self.stored = None
        self.main = None
        if self.several:
            self.stored = pickle.dumps(self.join())

    def tree(self):
        """A new copy, since the passes of the compiler change it."""
        if self.several:
            return pickle.loads(self.stored)
        return parse(self.path)

    def each(self):
        return [f for f in self.files.values() if f]

    def shown(self, file):
        return str(self.path.parent / file.path.relative_to(self.root)) if file.path else str(self.path)

    def place(self, line):
        """The file and line of a line of the joined tree."""
        i = bisect.bisect_right(self.starts, line) - 1
        if not self.several or i < 0:
            return str(self.path), line
        file, shift = self.places[i]
        return self.shown(file), line - shift

    # -- which file runs when ------------------------------------------------------------------------------------------

    def join(self):
        try:
            self.main = self.at = File("__main__", self.path.absolute(), False)
            self.files["__main__"] = self.main
            self.run(self.main)
            for f, s in self.later:
                self.at = f
                self.bring(s, f, lazy=True)
            for f in self.each():
                self.survey(f)
            self.settle()
            self.rename()
            return self.build()
        except SyntaxError as e:
            raise Refused(e.lineno or 0, e.msg, str(self.path.parent / Path(e.filename).relative_to(self.root))) from None
        except Refused as e:
            e.file = self.shown(self.at)
            raise

    def local(self, name):
        """The file of that name, if it belongs to the program."""
        if name not in self.files:
            got = find(self.root, name)
            if got and got[0] == self.path.absolute():
                raise Refused(0, f"{name} is the file that the program starts with, so importing it would run it twice, which is not supported")
            self.files[name] = File(name, *got) if got else None
            if self.files[name]:
                self.files[name].number = len(self.files)
        return self.files[name]

    def load(self, name, line, lazy=False):
        """Run the file and the packages around it, unless that has begun already."""
        parts, f = name.split("."), None
        for i in range(1, len(parts) + 1):
            f = self.local(".".join(parts[:i]))
            if f is None:
                raise Refused(line, f"there is no module {'.'.join(parts[:i])} in the folder of the program" + ("" if i > 1 else " and in Python"))
            if f.state == "new":
                here, self.at = self.at, f
                if lazy:
                    self.quiet(f)
                self.run(f)
                self.at = here
        return f

    def quiet(self, f):
        for s in f.tree.body:
            if isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)) or self.is_main(s):
                continue
            if any(isinstance(n, ast.Call) and (isinstance(n.func, ast.Name) and n.func.id in VISIBLE or isinstance(n.func, ast.Attribute) and ast.unparse(n.func.value) in ("sys", "sys.stdout", "sys.stderr")) for n in ast.walk(s)):
                raise Refused(s.lineno, "this file is first imported inside a function, and this statement would run too early. Import the file at the top")

    @staticmethod
    def is_main(s):
        """Whether s is `if __name__ == "__main__"`."""
        return isinstance(s, ast.If) and isinstance(s.test, ast.Compare) and len(s.test.ops) == 1 and isinstance(s.test.ops[0], ast.Eq) and \
            sorted(ast.unparse(x) for x in (s.test.left, *s.test.comparators)) == ["'__main__'", "__name__"]

    def ours(self, s, f):
        """Whether an import statement names files of the program."""
        if isinstance(s, ast.Import):
            here = [bool(self.local(a.name.split(".")[0])) for a in s.names]
            if any(here) and not all(here):
                raise Refused(s.lineno, "import files of the program and modules of Python in separate statements")
            return any(here)
        m = absolute(s, f)
        return bool(s.level or self.local(m.split(".")[0]))

    def imports(self, node, f):
        return [n for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)) and self.ours(n, f)]

    def run(self, f):
        f.state = "running"
        f.doc = ast.get_docstring(f.tree, clean=False)
        if f.doc is not None and f is not self.main:
            del f.tree.body[0]
        self.statements(f.tree.body, f)
        f.state = "done"

    def statements(self, body, f):
        for s in body:
            if isinstance(s, (ast.Import, ast.ImportFrom)):
                if self.ours(s, f):
                    self.bring(s, f)
                else:
                    self.order.append((f, s))
                    self.std(s, f)
                continue
            if self.is_main(s):
                if f is not self.main:
                    self.statements(s.orelse, f)
                    continue
                if self.imports(s, f):
                    self.statements(s.body, f)
                    continue
            if isinstance(s, ast.If) and ast.unparse(s.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING"):
                self.statements(s.orelse, f)
                for n in s.body:
                    if isinstance(n, (ast.Import, ast.ImportFrom)):
                        if self.ours(n, f):
                            self.later.append((f, n))  # nothing runs for it
                        else:
                            self.statements([n], f)
                continue
            if isinstance(s, ast.Try) and self.imports(s, f) and all(isinstance(n, (ast.Import, ast.ImportFrom)) for n in s.body):
                if not all(h.type is not None and ast.unparse(h.type) in ("ImportError", "ModuleNotFoundError") for h in s.handlers) or s.finalbody:
                    raise Refused(s.lineno, "importing a file of the program inside this try is not supported yet")
                works = all(self.there(n, f) for n in s.body)
                self.statements([*s.body, *s.orelse] if works else s.handlers[0].body, f)
                continue
            if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and ast.unparse(s.value.func) in ("sys.path.insert", "sys.path.append"):
                continue  # tells Python where the files are
            if f is not self.main and isinstance(s, (ast.Assign, ast.AugAssign, ast.AnnAssign)) and ast.unparse(s.targets[0] if isinstance(s, ast.Assign) else s.target) == "__all__":
                self.public(s, f)
                continue
            self.order.append((f, s))
            lazy = self.imports(s, f)
            for n in lazy:
                if not self.inside(n, s):
                    raise Refused(n.lineno, "import files of the program at the top level or inside a function; other places are not supported yet")
            for n in lazy:
                self.reach(n, f, lazy=True)

    def there(self, s, f):
        """Whether an import would succeed."""
        if isinstance(s, ast.Import):
            return all(find(self.root, a.name) or a.name.split(".")[0] in sys.stdlib_module_names for a in s.names)
        m = absolute(s, f)
        return bool(find(self.root, m) or not s.level and m.split(".")[0] in sys.stdlib_module_names)

    @staticmethod
    def inside(n, s):
        return any(isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(x is n for x in ast.walk(d)) for d in ast.walk(s))

    def public(self, s, f):
        try:
            names = ast.literal_eval(s.value)
        except ValueError:
            raise Refused(s.lineno, "__all__ must be a list of constant names") from None
        f.all = [*getattr(f, "all", ()), *names] if isinstance(s, ast.AugAssign) else list(names)

    def reach(self, s, f, lazy=False):
        """Run the files that an import names. Gives the names it binds, with what they mean."""
        out = []
        if isinstance(s, ast.Import):
            for a in s.names:
                g = self.load(a.name, s.lineno, lazy)
                out.append((a.asname, g) if a.asname else (a.name.split(".")[0], self.files[a.name.split(".")[0]]))
            return out
        g = self.load(absolute(s, f), s.lineno, lazy)
        for a in s.names:
            if a.name == "*":
                if lazy:
                    raise Refused(s.lineno, "import * is only possible at the top level")
                for n in getattr(g, "all", None) or [n for n in self.globals(g) if not n.startswith("_")]:
                    out.append((n, self.part(g, n, s, lazy)))
            else:
                out.append((a.asname or a.name, self.part(g, a.name, s, lazy)))
        return out

    def part(self, g, name, s, lazy):
        """What `from g import name` gives."""
        under = g.package and self.local(f"{g.name}.{name}")
        if under and g.state == "running" and not lazy and not self.bound_already(g, name):
            return self.load(f"{g.name}.{name}", s.lineno, lazy)  # also in the __init__.py that has just begun
        if name in self.globals(g) and not isinstance(g.names.get(name), File):
            if g.state == "running" and not lazy and not self.bound_already(g, name):
                raise Refused(s.lineno, f"{g.name} imports this file before it has defined {name}, so Python can't import {name} from it here")
            return Link(g, name)
        if isinstance(g.names.get(name), File):
            return g.names[name]
        if under:
            return self.load(f"{g.name}.{name}", s.lineno, lazy)
        raise Refused(s.lineno, f"cannot import name '{name}' from '{g.name}'")

    def bound_already(self, g, name):
        return name in g.names or any(f is g and name in top([s]) for f, s in self.order)

    def globals(self, g):
        """The global names of a file, also while it is still running."""
        if not hasattr(g, "every"):
            every = top(g.tree.body) | {x for n in ast.walk(g.tree) if isinstance(n, ast.Global) for x in n.names}
            for s in g.tree.body:  # those of `if __name__ == "__main__"` are never bound
                if self.is_main(s) and g is not self.main:
                    every -= top(s.body) - top([x for x in g.tree.body if x is not s])
            every.discard("*")
            g.every = every - {"__all__"}
        return {*g.every, *(k for k in g.names)}

    def bring(self, s, f, lazy=False):
        """An import at the top level of f."""
        for name, what in self.reach(s, f, lazy):
            old = f.names.get(name)
            if old is not None and not (isinstance(what, File) and old is what or isinstance(what, Link) and isinstance(old, Link) and (old.file, old.name) == (what.file, what.name)):
                raise Refused(s.lineno, f"{name} is imported twice with different meanings, which is not supported yet")
            f.names[name] = what
            if isinstance(what, Link):
                self.order.append((f, (s, name)))

    def std(self, s, f):
        for a in s.names:
            name = a.asname or a.name.split(".")[0]
            text = f"import {a.name if a.asname else name}" if isinstance(s, ast.Import) else f"from {s.module} import {a.name}"
            if name not in f.names:
                f.names[name] = Std(text)

    # -- what each name means ------------------------------------------------------------------------------------------

    def survey(self, f):
        """The names that f binds itself, and those that change after its statements have run."""
        mine = [s for g, s in self.order if g is f and isinstance(s, ast.AST) and not isinstance(s, (ast.Import, ast.ImportFrom))]
        outer = {x for s in mine for n in ast.walk(s) if isinstance(n, ast.Global) for x in n.names}
        f.changed |= outer
        f.own = (top(mine) | outer) - {None}
        for name in f.own:
            old = f.names.get(name)
            if isinstance(old, File):
                raise Refused(old.tree.body[0].lineno if old.tree.body else 0, f"{name} is both a file of the program and another value in {f.name}, which is not supported yet")
            if not isinstance(old, Link):
                f.names[name] = OWN

    def settle(self):
        """An imported name that either side changes later is a variable of its own."""
        for f in self.each():
            self.at = f
            for s in [s for g, s in self.order if g is f and isinstance(s, ast.AST)]:
                inside = {} if isinstance(s, (ast.Import, ast.ImportFrom)) else {k: v for n in self.imports(s, f) for k, v in self.reach(n, f, True)}
                for n in ast.walk(s):
                    if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load) and (got := self.chain(n, inside, f)) and isinstance(got, tuple) and got[0] == "own":
                        got[1].changed.add(got[2])
        for f in self.each():
            for name, what in list(f.names.items()):
                if isinstance(what, Link):
                    got = self.follow(what.file, what.name)
                    if name in f.own or isinstance(got, tuple) and got[0] == "own" and got[2] in got[1].changed:
                        what.copy = True

    def follow(self, f, name, seen=()):
        """What the global name of f stands for: a File, or (kind, file, name)."""
        what = f.names.get(name)
        if (f, name) in seen:
            return None
        if isinstance(what, Link) and not getattr(what, "copy", False):
            return self.follow(what.file, what.name, (*seen, (f, name)))
        if isinstance(what, File):
            return what
        if isinstance(what, Std):
            return "std", what.text, name
        if what is not None:
            return "own", f, name
        if f.package and self.files.get(f"{f.name}.{name}"):
            return self.files[f"{f.name}.{name}"]
        return None

    def chain(self, n, env, f):
        """What a name or a.b.c means, if it leads through files of the program. None: something else."""
        if isinstance(n, ast.Name):
            if n.id in env:
                got = env[n.id]
                return self.follow(got.file, got.name) if isinstance(got, Link) else got
            return self.follow(f, n.id)
        if isinstance(n, ast.Attribute):
            up = self.chain(n.value, env, f)
            if not isinstance(up, File):
                return None
            got = self.follow(up, n.attr)
            if got is None and n.attr not in ("__name__", "__doc__", "__file__"):
                raise Refused(n.lineno, f"module '{up.name}' has no attribute '{n.attr}'")
            return got if got is not None else ("special", up, n.attr)
        return None

    # -- names ---------------------------------------------------------------------------------------------------------

    def rename(self):
        """Choose the name of every variable of every file in the joined program."""
        uses = {}
        for f in self.each():
            for s in [s for g, s in self.order if g is f]:
                if isinstance(s, tuple):
                    continue
                for n in ast.walk(s):
                    for x in ([n.id] if isinstance(n, ast.Name) else [n.arg] if isinstance(n, ast.arg) else n.names if isinstance(n, (ast.Global, ast.Nonlocal)) else
                              [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name else
                              [a.asname or a.name for a in n.names] if isinstance(n, (ast.Import, ast.ImportFrom)) else ()):
                        uses.setdefault(x, set()).add(f)
        entities = {}
        for f in self.each():
            for name in f.names:
                if isinstance(got := self.follow(f, name), tuple):
                    entities.setdefault(got[2], {}).setdefault(got, set()).add((f, name))
        taken = {}
        rank = lambda e: (e[0] != "std", e[0] == "own" and e[1] is not self.main, 0 if e[0] == "std" else e[1].number)
        for name, those in entities.items():
            for e in sorted(those, key=rank):
                same = {f for f, x in those[e] if x == name}
                # In every other file the name must not mean anything else, a variable of a function or of Python included.
                alone = name not in taken and (e[0] == "std" or uses.get(name, set()) <= same | {e[1]} and not (e[1] is not self.main and hasattr(__import__("builtins"), name)))
                self.names[e] = name if alone else f"{name}{MARK}{e[1].number if e[0] == 'own' else len(taken)}{MARK}"
                taken.setdefault(name, e)

    def new(self, got):
        return self.names.get(got, got[2])

    # -- the joined tree -----------------------------------------------------------------------------------------------

    def build(self):
        first, rest, std = [], [], {}
        for f, s in self.order:
            self.at = f
            if isinstance(s, tuple):
                s, name = s
                what = f.names[name]
                if not getattr(what, "copy", False):
                    continue
                got = self.follow(what.file, what.name)
                if not isinstance(got, tuple):
                    raise Refused(s.lineno, f"{name} is a file of the program and changes later, which is not supported yet")
                s = ast.copy_location(ast.Assign([ast.Name(self.new(("own", f, name)), ast.Store())], ast.Name(self.new(got), ast.Load())), s)
                ast.fix_missing_locations(s)
            elif isinstance(s, (ast.Import, ast.ImportFrom)):
                if isinstance(s, ast.ImportFrom) and s.module == "__future__":
                    if "future" not in std:
                        std["future"] = True
                        first.insert(0, (f, s))
                    continue
                keep = []
                for a in s.names:
                    name = a.asname or a.name.split(".")[0]
                    got = self.follow(f, name)
                    new = self.new(got) if isinstance(got, tuple) else name
                    text = f"{ast.dump(ast.Import([a])) if isinstance(s, ast.Import) else s.module + '.' + a.name} {new}"
                    if text not in std:
                        std[text] = True
                        keep.append(ast.copy_location(ast.alias(a.name, new if new != a.name and (a.asname or new != name) else a.asname if isinstance(s, ast.Import) else None), a))
                if keep:
                    s.names = keep
                    first.append((f, s))
                continue
            else:
                s = Rename(self, f).visit(s, {})
            rest.append((f, s))
        self.add_values(rest)
        if rest and rest[0][0] is self.main and isinstance(rest[0][1], ast.Expr) and isinstance(rest[0][1].value, ast.Constant):
            first.insert(0, rest.pop(0))
        line, body = 1, []
        for f, s in [*first, *rest]:
            low = min([n.lineno for n in ast.walk(s) if hasattr(n, "lineno")])
            high = max([n.end_lineno or n.lineno for n in ast.walk(s) if hasattr(n, "lineno")])
            shift = line - low
            for n in {id(n): n for n in ast.walk(s) if hasattr(n, "lineno")}.values():
                n.lineno += shift
                n.end_lineno = (n.end_lineno or n.lineno - shift) + shift
            self.starts.append(line)
            self.places.append((f, shift))
            line += high - low + 1
            for c in ast.walk(s):
                if isinstance(c, ast.ClassDef):
                    c.home_ = f.name
                if hasattr(c, "file_"):
                    del c.file_
            body.append(s)
        return ast.Module(body, [])

    def as_value(self, g, n):
        """A file that is used as a value becomes an object whose methods and properties lead to its variables."""
        if g is self.main or not isinstance(n.ctx, ast.Load):
            raise Refused(n.lineno, "this use of a file is not supported yet")
        g.value = f"file{MARK}{g.number}{MARK}"
        new = ast.copy_location(ast.Name(g.value, ast.Load()), n)
        new.file_ = g  # until the tree is stored
        return new

    def add_values(self, rest):
        wanted = {n.attr for _, s in rest for n in ast.walk(s) if isinstance(n, ast.Attribute)}
        for g in [g for g in self.each() if g.value]:
            made = {s.name: s for f, s in rest if f is g and isinstance(s, ast.FunctionDef)}
            kind, parts = f"module{MARK}{g.number}{MARK}", []
            for name in sorted(wanted & g.names.keys()):
                got = self.follow(g, name)
                if not isinstance(got, tuple) or got[0] == "std":
                    continue
                new = self.new(got)
                if new in made:
                    a = pickle.loads(pickle.dumps(made[new].args))
                    for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
                        if x:
                            x.annotation = None
                    if not all(isinstance(d, ast.Constant) for d in [*a.defaults, *a.kw_defaults] if d):
                        raise Refused(0, f"the file {g.name} is used as a value, and {name} in it has a default that is not a constant, which is not supported yet")
                    given = [*(x.arg for x in [*a.posonlyargs, *a.args]), *([f"*{a.vararg.arg}"] if a.vararg else []), *(f"{x.arg}={x.arg}" for x in a.kwonlyargs), *([f"**{a.kwarg.arg}"] if a.kwarg else [])]
                    (a.posonlyargs or a.args).insert(0, ast.arg(f"self{MARK}0{MARK}"))
                    parts.append(f"    def {name}({ast.unparse(a)}): return {new}({', '.join(given)})")
                elif not any(isinstance(s, ast.ClassDef) and s.name == new for _, s in rest):
                    parts.append(f"    @property\n    def {name}(self): return {new}")
            text = "\n".join([f"class {kind}:", *(parts or ["    pass"])]) + f"\n{g.value} = {kind}()\n"
            at = max((i + 1 for i, (f, _) in enumerate(rest) if f is g), default=0)
            rest[at:at] = [(g, s) for s in ast.parse(text).body]


def top(body):
    """The names that statements bind at the top level of a file."""
    f = ast.parse("def f(): pass").body[0]
    f.body = body
    return bound(f)


class Rename:
    """Gives the names in one statement of file f those of the joined program."""

    def __init__(self, whole, f):
        self.w, self.f = whole, f
        self.globals = []  # for each function around the node, the variables of other files that it stores

    def visit(self, n, env):
        m = getattr(self, "v_" + type(n).__name__, None)
        return m(n, env) if m else self.each(n, env)

    def each(self, n, env, skip=()):
        for field, value in ast.iter_fields(n):
            if field in skip:
                continue
            if isinstance(value, ast.AST):
                setattr(n, field, self.visit(value, env))
            elif isinstance(value, list):
                value[:] = [self.visit(x, env) if isinstance(x, ast.AST) else x for x in value]
        return n

    def name(self, x, env):
        """The new name of x where it is bound or declared."""
        if x in env or x not in self.f.names:
            return x
        got = self.w.follow(self.f, x)
        return self.w.new(got) if isinstance(got, tuple) else x

    def made(self, got, n, env):
        """A reference to a variable of a file."""
        new = self.w.new(got)
        if env.get(new, 0) is None:
            raise Refused(n.lineno, f"{new} is also the name of a local variable here, which hides that of the other file")
        if not isinstance(n.ctx, ast.Load) and isinstance(n, ast.Attribute) and self.globals:
            self.globals[-1].add(new)
        return ast.copy_location(ast.Name(new, n.ctx), n)

    def v_Name(self, n, env):
        if n.id in env and env[n.id] is None:
            return n
        got = self.w.chain(n, env, self.f)
        if isinstance(got, File):
            return self.w.as_value(got, n)
        if got is None:
            if n.id == "__name__" and self.f is not self.w.main:
                return ast.copy_location(ast.Constant(self.f.name), n)
            if n.id == "__doc__" and self.f is not self.w.main:
                return ast.copy_location(ast.Constant(self.f.doc), n)
            if n.id == "globals" and self.f is not self.w.main:
                raise Refused(n.lineno, "globals() in an imported file is not supported yet")
            return n
        return self.made(got, n, env)

    def v_Attribute(self, n, env):
        root = n
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name) and not (root.id in env and env[root.id] is None):
            got = self.w.chain(n, env, self.f)
            if isinstance(got, File):
                return self.w.as_value(got, n)
            if isinstance(got, tuple):
                if got[0] == "special":
                    if n.attr == "__file__":
                        raise Refused(n.lineno, "__file__ is not supported yet")
                    return ast.copy_location(ast.Constant(got[1].name if n.attr == "__name__" else got[1].doc), n)
                return self.made(got, n, env)
        n.value = self.visit(n.value, env)
        return n

    def v_For(self, n, env):
        """A loop over files of the program is written out: `for m in (add, show): m.register(commands)`."""
        x = n.iter
        if isinstance(x, ast.Name) and x.id not in env:
            got = self.w.follow(self.f, x.id)
            made = [s for f, s in self.w.order if isinstance(got, tuple) and got[0] == "own" and f is got[1] and isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id == got[2]]
            x, home = (made[0].value, got[1]) if len(made) == 1 and got[2] not in got[1].changed else (x, None)
        else:
            home = self.f
        if home and isinstance(n.target, ast.Name) and isinstance(x, (ast.Tuple, ast.List)) and x.elts and not n.orelse and not any(isinstance(b, (ast.Break, ast.Continue)) for s in n.body for b in ast.walk(s)):
            those = [getattr(e, "file_", None) or self.w.chain(e, env if home is self.f else {}, home) if isinstance(e, (ast.Name, ast.Attribute)) else None for e in x.elts]
            if all(isinstance(g, File) for g in those):
                body = [self.visit(s, env | {n.target.id: g}) for g in those for s in pickle.loads(pickle.dumps(n.body))]
                return ast.copy_location(ast.If(ast.copy_location(ast.Constant(True), n), body, []), n)
        return self.each(n, env)

    def v_ExceptHandler(self, n, env):
        if n.name:
            n.name = self.name(n.name, env)
        return self.each(n, env)

    v_MatchAs = v_MatchStar = v_ExceptHandler

    def v_MatchMapping(self, n, env):
        if n.rest:
            n.rest = self.name(n.rest, env)
        return self.each(n, env)

    def v_Global(self, n, env):
        n.names = [self.name(x, {}) for x in n.names]
        return n

    def v_Import(self, n, env):
        """Inside a function: files of the program have run already."""
        return ast.copy_location(ast.Pass(), n) if self.w.ours(n, self.f) else n

    v_ImportFrom = v_Import

    def note(self, x, env):
        """An annotation, also one written as text."""
        if x is None:
            return None
        for n in ast.walk(x):
            for field, value in ast.iter_fields(n):
                for i, y in enumerate(value if isinstance(value, list) else [value]):
                    if isinstance(y, ast.Constant) and isinstance(y.value, str) and not (isinstance(n, ast.Subscript) and ast.unparse(n.value).endswith("Literal")):
                        self.text(y)
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            self.text(x)
        return self.visit(x, env) if not isinstance(x, ast.Constant) else x

    def text(self, y):
        try:
            t = ast.parse(y.value, mode="eval").body
        except SyntaxError:
            return
        for n in ast.walk(t):
            if hasattr(n, "lineno"):
                ast.copy_location(n, y)
        try:
            y.value = ast.unparse(Rename(self.w, self.f).visit(t, {}))
        except Refused:
            pass

    def v_AnnAssign(self, n, env):
        n.annotation = self.note(n.annotation, env)
        return self.each(n, env, ("annotation",))

    def v_ClassDef(self, n, env):
        n.name = self.name(n.name, env)
        for part in (n.decorator_list, n.bases, n.keywords):
            part[:] = [self.visit(x, env) for x in part]
        own = {x for x in top(n.body)}
        inner = env | dict.fromkeys(own)
        for i, s in enumerate(n.body):
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # A method sees the names around the class; its decorators and defaults also those in it.
                n.body[i] = self.function(s, env, inner, s.name)
            elif isinstance(s, ast.ClassDef):
                name = s.name
                n.body[i] = self.v_ClassDef(s, env | {name: None})
            else:
                n.body[i] = self.visit(s, inner)
        return n

    def v_FunctionDef(self, n, env):
        return self.function(n, env, env, self.name(n.name, env))

    v_AsyncFunctionDef = v_FunctionDef

    def function(self, n, env, around, name):
        n.name = name
        n.decorator_list[:] = [self.visit(d, around) for d in n.decorator_list]
        self.defaults(n.args, around)
        n.returns = self.note(n.returns, around)
        inner = self.scope(n, env)
        self.globals.append(set())
        n.body[:] = [self.visit(s, inner) for s in n.body]
        if new := self.globals.pop():
            at = int(isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant))
            old = {x for s in ast.walk(n) if isinstance(s, ast.Global) for x in s.names}
            if new - old:
                n.body.insert(at, ast.copy_location(ast.Global(sorted(new - old)), n.body[0]))
        return n

    def scope(self, n, env):
        """The names inside a function: local ones, and files imported there."""
        declared = {x for s in walk(n) if isinstance(s, ast.Global) for x in s.names}
        inner = {k: v for k, v in env.items() if k not in declared} | dict.fromkeys(bound(n))
        found = {}
        for s in walk(n):
            if isinstance(s, (ast.Import, ast.ImportFrom)) and self.w.ours(s, self.f):
                for name, what in self.w.reach(s, self.f, True):
                    found.setdefault(name, []).append(what)
        others = {x for s in walk(n) if isinstance(s, ast.Name) and not isinstance(s.ctx, ast.Load) for x in [s.id]} | {a.arg for a in ast.walk(n.args) if isinstance(a, ast.arg)}
        for name, those in found.items():
            if name in others or len({(w.file, w.name) if isinstance(w, Link) else w for w in those}) > 1:
                raise Refused(n.lineno, f"{name} is imported in this function and has another meaning there too, which is not supported yet")
            inner[name] = those[0]
        return inner

    def defaults(self, a, env):
        a.defaults[:] = [self.visit(d, env) for d in a.defaults]
        a.kw_defaults[:] = [d and self.visit(d, env) for d in a.kw_defaults]
        for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
            if x is not None:
                x.annotation = self.note(x.annotation, env)

    def v_Lambda(self, n, env):
        self.defaults(n.args, env)
        n.body = self.visit(n.body, env | dict.fromkeys(bound(n)))
        return n

    def v_ListComp(self, n, env):
        inner = env | dict.fromkeys(bound(n))
        for i, g in enumerate(n.generators):
            g.iter = self.visit(g.iter, env if i == 0 else inner)
            g.target = self.visit(g.target, inner)
            g.ifs[:] = [self.visit(c, inner) for c in g.ifs]
        for f in ("elt", "key", "value"):
            if getattr(n, f, None) is not None:
                setattr(n, f, self.visit(getattr(n, f), inner))
        return n

    v_SetComp = v_DictComp = v_GeneratorExp = v_ListComp


def walk(f):
    """The nodes of a function without those of functions inside it."""
    todo = list(f.body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (*(s for s in SCOPES if s not in COMPS), ast.ClassDef)):
            todo += ast.iter_child_nodes(n)
