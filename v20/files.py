"""Text files, os and pathlib, written in Python over a few native functions."""
import ast
import copy

from library import placed
from types_ import Refused

FILE = '''
class TextFile_:
    def __init__(self, name, mode, keep):
        self.name, self.mode, self.closed, self.loaded_ = name, mode, False, False
        self.lines_ = []
        self.at_ = 0
        self.keep_ = keep
        self.id_ = native_fopen(name, mode)
    def __repr__(self): return f"<_io.TextIOWrapper name={self.name!r} mode={self.mode!r} encoding='UTF-8'>"
    def load_(self):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if not self.loaded_:
            if "r" not in self.mode and "+" not in self.mode: raise OSError("not readable")
            self.lines_ = native_flines(self.id_, self.keep_)
            self.loaded_ = True
    def read(self, size=-1):
        self.load_()
        text = "".join(self.lines_[self.at_:])
        self.at_ = len(self.lines_)
        if size is None or size < 0 or size >= len(text): return text
        self.lines_ = text[size:].splitlines(True)
        self.at_ = 0
        return text[:size]
    def readline(self):
        self.load_()
        if self.at_ >= len(self.lines_): return ""
        self.at_ += 1
        return self.lines_[self.at_ - 1]
    def readlines(self):
        self.load_()
        out = self.lines_[self.at_:]
        self.at_ = len(self.lines_)
        return out
    def __iter__(self): return self
    def __next__(self):
        self.load_()
        if self.at_ >= len(self.lines_): raise StopIteration
        self.at_ += 1
        return self.lines_[self.at_ - 1]
    def write(self, text):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if self.mode == "r": raise OSError("not writable")
        native_fput(self.id_, text)
        return len(text)
    def writelines(self, lines):
        for x in lines: self.write(x)
    def flush(self): native_fflush()
    def close(self):
        if not self.closed: native_fclose(self.id_)
        self.closed = True
    def __enter__(self):
        if self.closed: raise ValueError("I/O operation on closed file.")
        return self
    def __exit__(self, kind, error, trace): self.close()
'''
BINARY = '''
class BinaryFile_:
    def __init__(self, name, mode):
        self.name, self.mode, self.closed = name, mode, False
        self.data_ = bytes([])
        self.loaded_ = False
        self.id_ = native_fopen(name, mode)
    def read(self, size=-1):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if not self.loaded_:
            if "r" not in self.mode: raise OSError("not readable")
            self.data_ = bytes(native_fbytes(self.id_))
            self.loaded_ = True
        out = self.data_ if size < 0 else self.data_[:size]
        self.data_ = self.data_[len(out):]
        return out
    def write(self, data):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if "r" in self.mode: raise OSError("not writable")
        native_fputb(self.id_, list(data))
        return len(data)
    def close(self):
        if not self.closed: native_fclose(self.id_)
        self.closed = True
    def __enter__(self): return self
    def __exit__(self, kind, error, trace): self.close()
'''
MODES = {"r", "w", "a", "x"}
OS = {
    "os.path.exists": ("p", "native_ostat(str(p), 0) > 0"), "os.path.isfile": ("p", "native_ostat(str(p), 1) > 0"), "os.path.isdir": ("p", "native_ostat(str(p), 2) > 0"),
    "os.path.getsize": ("p", "native_ostat(str(p), 3)"), "os.listdir": ("p='.'", "native_oslist(str(p))"), "os.getcwd": ("", "native_oscwd()"),
    "os.remove": ("p", "native_osdo('remove', str(p), '')"), "os.unlink": ("p", "native_osdo('remove', str(p), '')"), "os.rmdir": ("p", "native_osdo('rmdir', str(p), '')"),
    "os.mkdir": ("p", "native_osdo('mkdir', str(p), '')"), "os.rename": ("p, q", "native_osdo('rename', str(p), str(q))"), "os.replace": ("p, q", "native_osdo('rename', str(p), str(q))"),
    "os.makedirs": ("p, exist_ok=False", "os_makedirs_(str(p), exist_ok)"), "os.path.relpath": ("p, start='.'", "os_relpath_(str(p), str(start))"), "os.path.abspath": ("p", "os_abspath_(str(p))"),
    "os.getenv": ("k, d=None", "os_getenv_(k, d)"), "os.environ.get": ("k, d=None", "os_getenv_(k, d)"), "os.getpid": ("", "native_ospid()"),
    "tempfile.mkdtemp": ("", "native_ostemp()"), "shutil.rmtree": ("p", "os_rmtree_(str(p))"),
}
HELPERS = '''
def os_makedirs_(p, exist_ok):
    done = "/" if p.startswith("/") else ""
    parts = [x for x in p.split("/") if x]
    for i, x in enumerate(parts):
        done += x
        if i + 1 < len(parts):
            if native_ostat(done, 0) <= 0: native_osdo("mkdir", done, "")
        elif not exist_ok or native_ostat(done, 2) <= 0: native_osdo("mkdir", p, "")
        done += "/"
def os_abspath_(p):
    if not p.startswith("/"): p = native_oscwd() + "/" + p
    out = []
    for x in p.split("/"):
        if x == "..":
            if out: out.pop()
        elif x and x != ".": out.append(x)
    return "/" + "/".join(out)
def os_relpath_(p, start):
    a = [x for x in os_abspath_(p).split("/") if x]
    b = [x for x in os_abspath_(start).split("/") if x]
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    return "/".join([".."] * (len(b) - i) + a[i:]) or "."
def os_getenv_(k, d):
    v = native_osenv(k)
    return d if v is None else v
def os_rmtree_(p):
    for x in native_oslist(p):
        q = p + "/" + x
        if native_ostat(q, 2) > 0: os_rmtree_(q)
        else: native_osdo("remove", q, "")
    native_osdo("rmdir", p, "")
def os_walk_(top):
    dirs, files = [], []
    if native_ostat(top, 2) <= 0: return
    for x in native_oslist(top):
        (dirs if native_ostat(top + "/" + x, 2) > 0 else files).append(x)
    yield top, dirs, files
    for d in dirs:
        yield from os_walk_(top + "/" + d if top != "/" else "/" + d)
'''
PATH = '''
class CLASS:
    def __init__(self, *parts):
        self.root_ = ""
        self.names_ = []
        for part in parts: self.add_(str(part))
    def add_(self, text):
        if text.startswith("/"):
            self.root_ = "//" if text.startswith("//") and not text.startswith("///") else "/"
            self.names_ = []
        self.names_.extend([x for x in text.split("/") if x and x != "."])
    def made_(self, root, names):
        out = CLASS()
        out.root_ = root
        out.names_ = names
        return out
    def __str__(self): return self.root_ + "/".join(self.names_) or "."
    def as_posix(self): return str(self)
    def __repr__(self): return f"SHOWN({str(self)!r})"
    def __eq__(self, other): return isinstance(other, CLASS) and str(self) == str(other)
    def __hash__(self): return hash(str(self))
    def __lt__(self, other): return self.parts < other.parts
    def __le__(self, other): return self.parts <= other.parts
    def __gt__(self, other): return self.parts > other.parts
    def __truediv__(self, other): return CLASS(str(self), str(other))
    def __rtruediv__(self, other): return CLASS(other, str(self))
    def joinpath(self, *others):
        out = CLASS(str(self))
        for x in others: out.add_(str(x))
        return out
    @property
    def parts(self): return tuple(([self.root_] if self.root_ else []) + self.names_)
    @property
    def anchor(self): return self.root_
    @property
    def root(self): return self.root_
    @property
    def name(self): return self.names_[-1] if self.names_ else ""
    @property
    def suffix(self):
        i = self.name.rfind(".")
        return self.name[i:] if 0 < i < len(self.name) - 1 else ""
    @property
    def suffixes(self):
        if self.name.endswith("."): return []
        return ["." + x for x in self.name.lstrip(".").split(".")[1:]]
    @property
    def stem(self):
        i = self.name.rfind(".")
        return self.name[:i] if 0 < i < len(self.name) - 1 else self.name
    @property
    def parent(self): return self.made_(self.root_, self.names_[:-1])
    @property
    def parents(self): return tuple([self.made_(self.root_, self.names_[:i]) for i in range(len(self.names_) - 1, -1, -1)])
    def is_absolute(self): return self.root_ != ""
    def with_name(self, name):
        if not self.name: raise ValueError(f"{self!r} has an empty name")
        if not name or "/" in name or name == ".": raise ValueError(f"Invalid name {name!r}")
        return self.made_(self.root_, self.names_[:-1] + [name])
    def with_stem(self, stem): return self.with_name(stem + self.suffix)
    def with_suffix(self, suffix):
        if not self.name: raise ValueError(f"{self!r} has an empty name")
        if suffix and not suffix.startswith(".") or suffix == ".": raise ValueError(f"Invalid suffix {suffix!r}")
        return self.with_name(self.stem + suffix)
    def is_relative_to(self, other):
        o = CLASS(str(other))
        return self.root_ == o.root_ and self.names_[:len(o.names_)] == o.names_
    def relative_to(self, other):
        o = CLASS(str(other))
        if not self.is_relative_to(o): raise ValueError(f"{str(self)!r} is not in the subpath of {str(o)!r}")
        return self.made_("", self.names_[len(o.names_):])
    def match(self, pattern):
        want = [x for x in pattern.split("/") if x]
        if len(want) > len(self.names_) or pattern.startswith("/") and len(want) != len(self.names_): return False
        return all([fnmatch_.fnmatchcase(a, b) for a, b in zip(self.names_[len(self.names_) - len(want):], want)])
'''
REAL = '''
    def exists(self): return native_ostat(str(self), 0) > 0
    def is_file(self): return native_ostat(str(self), 1) > 0
    def is_dir(self): return native_ostat(str(self), 2) > 0
    def open(self, mode="r"): return TextFile_(str(self), mode, False)
    def read_text(self):
        with TextFile_(str(self), "r", False) as f: return f.read()
    def write_text(self, text):
        with TextFile_(str(self), "w", False) as f: return f.write(text)
    def read_bytes(self):
        with BinaryFile_(str(self), "rb") as f: return f.read()
    def write_bytes(self, data):
        with BinaryFile_(str(self), "wb") as f: return f.write(data)
    def mkdir(self, mode=0o777, parents=False, exist_ok=False):
        if parents: os_makedirs_(str(self), exist_ok)
        elif not exist_ok or not self.is_dir(): native_osdo("mkdir", str(self), "")
    def unlink(self, missing_ok=False):
        if not missing_ok or self.exists(): native_osdo("remove", str(self), "")
    def rmdir(self): native_osdo("rmdir", str(self), "")
    def touch(self):
        native_fclose(native_fopen(str(self), "a"))
    def rename(self, other):
        native_osdo("rename", str(self), str(other))
        return CLASS(str(other))
    def replace(self, other): return self.rename(other)
    def absolute(self): return self if self.root_ else CLASS(native_oscwd(), str(self))
    def resolve(self): return CLASS(os_abspath_(str(self)))
    def iterdir(self):
        for x in native_oslist(str(self)): yield self / x
    def glob(self, pattern):
        for p in self.found_([x for x in pattern.split("/") if x]): yield p
    def rglob(self, pattern):
        for p in self.found_(["**"] + [x for x in pattern.split("/") if x]): yield p
    def found_(self, want):
        if not want: return [self]
        out = []
        if want[0] == "**":
            out += self.found_(want[1:]) if len(want) > 1 else [self]
            for p in self.iterdir():
                if p.is_dir(): out += p.found_(want)
            return out
        if self.is_dir():
            for p in self.iterdir():
                if fnmatch_.fnmatchcase(p.name, want[0]) and (len(want) == 1 or p.is_dir()): out += p.found_(want[1:])
        return out
'''
PURE, POSIX = {"PurePath", "PurePosixPath"}, {"Path", "PosixPath"}
FAMILY = {"OSError", "IOError", "EnvironmentError", "FileNotFoundError", "PermissionError", "FileExistsError", "IsADirectoryError", "NotADirectoryError"}


def files(shims):
    module, full = shims.module, shims.full
    calls = [n for n in ast.walk(module) if isinstance(n, ast.Call)]
    texts, need = {n.value for n in ast.walk(module) if isinstance(n, ast.Constant) and isinstance(n.value, str)}, []
    made = lambda text, at, **parts: put(ast.parse(text, mode="eval").body, at, parts)

    def put(tree, at, parts):
        class Do(ast.NodeTransformer):
            def visit_Name(self, n):
                return parts.get(n.id, n)
        return Do().visit(placed(tree, at))

    def want(*names):
        need.extend(n for n in names if n not in need)

    def given(call, params):
        """The arguments of a call by the names of the parameters, or None when they don't fit."""
        names = [p.split("=")[0].strip() for p in params.split(",") if p.strip()]
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg not in names for k in call.keywords) or len(call.args) > len(names):
            return None
        got = dict(zip(names, call.args)) | {k.arg: k.value for k in call.keywords}
        for p in params.split(","):
            if "=" in p and p.split("=")[0].strip() not in got:
                got[p.split("=")[0].strip()] = made(p.split("=")[1].strip(), call)
        return got if set(got) == set(names) else None
    own = {f.name for f in ast.walk(module) if isinstance(f, (ast.FunctionDef, ast.ClassDef))}
    paths = {full(n).split(".")[-1] for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute)) and (full(n) or "").startswith("pathlib.")}
    if paths - PURE - POSIX:
        raise Refused(1, f"pathlib.{sorted(paths - PURE - POSIX)[0]} is not supported yet")

    def opened(call, name, args, kws):
        """open(name, mode, ..)"""
        kw = {k.arg: k.value for k in kws}
        mode = args[0] if args else kw.pop("mode", None)
        kw.pop("mode", None)
        newline = kw.pop("newline", None)
        for x in ("encoding", "buffering"):
            v = kw.pop(x, None)
            if v is not None and isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value.lower().replace("_", "-") not in ("utf-8", "utf8", "ascii"):
                raise Refused(call.lineno, f"files in {v.value} are not supported yet")
        if kw or len(args) > 1:
            raise Refused(call.lineno, "these arguments of open() are not supported yet")
        keep = newline is not None and not (isinstance(newline, ast.Constant) and newline.value is None)
        if keep and not (isinstance(newline, ast.Constant) and newline.value in ("", "\\n")):
            raise Refused(call.lineno, "this newline of open() is not supported yet")
        said = mode.value if isinstance(mode, ast.Constant) else "r" if mode is None else None
        if isinstance(said, str):
            said = said.replace("t", "")
            if said.replace("b", "") not in MODES:
                raise Refused(call.lineno, f"open() with mode {said!r} is not supported yet")
            if "b" in said:
                want("binary")
                return made(f"BinaryFile_(str(N), {said!r})", call, N=name)
        want("text")
        return made(f"TextFile_(str(N), M, {keep})", call, N=name, M=mode if mode is not None and not isinstance(mode, ast.Constant) else ast.copy_location(ast.Constant(said), call))

    class Do(ast.NodeTransformer):
        def visit_Call(self, n):
            self.generic_visit(n)
            f = n.func
            name = full(f) if isinstance(f, (ast.Name, ast.Attribute)) else None
            if name is None and isinstance(f, ast.Attribute) and f.attr == "get" and full(f.value) == "os.environ":
                name = "os.environ.get"
            if name in ("open", "io.open") and "open" not in own and n.args:
                return opened(n, n.args[0], n.args[1:], n.keywords)
            if isinstance(f, ast.Attribute) and paths and f.attr in ("open", "read_text", "write_text") and full(f) is None and (n.keywords or n.args and f.attr == "open"):
                if f.attr == "open":
                    return opened(n, f.value, n.args, n.keywords)
                n.keywords = [k for k in n.keywords if k.arg not in ("encoding", "newline")]
                if f.attr == "read_text":
                    n.args = []
                return n
            if name in ("pathlib.Path.cwd", "pathlib.Path.home") or isinstance(f, ast.Attribute) and f.attr in ("cwd", "home") and full(f.value) == "pathlib.Path":
                want("Path")
                return made("Path(native_oscwd())" if f.attr == "cwd" else "Path(os_getenv_('HOME', '/'))", n)
            if name in OS:
                params, text = OS[name]
                got = given(n, params)
                if got is None:
                    raise Refused(n.lineno, f"these arguments of {name} are not supported yet")
                want("helpers")
                return made(text, n, **got)
            if name == "os.walk" and len(n.args) == 1 and not n.keywords:
                want("helpers")
                return made("os_walk_(str(P))", n, P=n.args[0])
            if name == "json.load" and len(n.args) == 1 and ast.unparse(n.args[0]) != "sys.stdin" and "io" not in ast.unparse(n.args[0]):
                f.__class__, f._fields, f.id, f.ctx = ast.Name, ast.Name._fields, "json_loads_", ast.Load()
                n.args = [made("X.read()", n, X=n.args[0])]
                want("json")
            return n

        def visit_Attribute(self, n):
            self.generic_visit(n)
            name = full(n) or ""
            if name.startswith("pathlib."):
                kind = "Path" if name[8:] in POSIX else "PurePath"
                want(kind)
                return ast.copy_location(ast.Name(kind, n.ctx), n)
            return ast.copy_location(ast.Constant({"os.sep": "/", "os.linesep": "\n", "os.name": "posix", "os.curdir": "."}[name]), n) if name in ("os.sep", "os.linesep", "os.name", "os.curdir") else n

        def visit_Name(self, n):
            name = full(n) or ""
            if name.startswith("pathlib."):
                kind = "Path" if name[8:] in POSIX else "PurePath"
                want(kind)
                n.id = kind
            return n

        def visit_Subscript(self, n):
            self.generic_visit(n)
            if full(n.value) == "os.environ" and isinstance(n.ctx, ast.Load):
                want("env")
                return made("os_env_(K)", n, K=n.slice)
            return n

        def visit_Compare(self, n):
            self.generic_visit(n)
            if len(n.ops) == 1 and isinstance(n.ops[0], (ast.In, ast.NotIn)) and full(n.comparators[0]) == "os.environ":
                return made(f"native_osenv(K) is {'not ' if isinstance(n.ops[0], ast.In) else ''}None", n, K=n.left)
            return n

        def visit_ExceptHandler(self, h):
            kinds = {ast.unparse(k) for k in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])} if h.type is not None else set()
            if h.name and kinds and kinds <= FAMILY:
                for x in ast.walk(h):
                    if isinstance(x, ast.Attribute) and x.attr in ("errno", "strerror", "filename") and isinstance(x.value, ast.Name) and x.value.id == h.name:
                        x.__class__, x._fields = ast.Call, ast.Call._fields
                        x.func, x.args, x.keywords = ast.copy_location(ast.Name("native_oserror", ast.Load()), h), [x.value, ast.copy_location(ast.Constant(x.attr), h)], []
            self.generic_visit(h)
            return h

        def visit_ImportFrom(self, s):
            if s.module == "pathlib":
                s.names = []
            if s.module == "os":
                s.names = [a for a in s.names if a.name not in ("environ", "sep", "linesep") and "os." + a.name not in OS and a.name != "walk"]
            if s.module in ("tempfile", "shutil"):
                s.names = [a for a in s.names if f"{s.module}.{a.name}" not in OS]
            return s if s.names else None

        def visit_Import(self, s):
            s.names = [a for a in s.names if a.name not in ("pathlib", "tempfile", "shutil")]
            return s if s.names else None
    if not (paths or any(full(c.func) in ("open", "io.open", "json.load") or (full(c.func) or "").split(".")[0] in ("os", "tempfile", "shutil") for c in calls if isinstance(c.func, (ast.Name, ast.Attribute)))
            or any((full(n) or "").startswith("os.") for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute)))):
        return
    if paths and own & {"Path", "PurePath"}:
        raise Refused(1, "a class with the name of one in pathlib is not supported yet")
    # A file name that is a constant is as good as any other text.
    Do().visit(module)
    for node in ast.walk(module):
        for part in ("body",):
            if isinstance(getattr(node, part, None), list) and not node.body and isinstance(node, (ast.FunctionDef, ast.If, ast.Try, ast.With, ast.For, ast.While)):
                node.body = [placed(ast.Pass(), node)]
    if not need:
        return
    source = ""
    if "Path" in need:
        binary = any(isinstance(n, ast.Attribute) and n.attr in ("read_bytes", "write_bytes") for n in ast.walk(module))
        want("text", "helpers", *(["binary"] if binary else []))
        real = REAL if binary else "\n".join(REAL.split("\n")).replace(REAL[REAL.index("    def read_bytes"):REAL.index("    def mkdir")], "")
        source += "import fnmatch as fnmatch_\n" + (PATH + real).replace("CLASS", "Path").replace("SHOWN", "PosixPath").replace("\n\n    def", "\n    def")
    if "PurePath" in need:
        source += ("" if source else "import fnmatch as fnmatch_\n") + PATH.replace("CLASS", "PurePath").replace("SHOWN", "PurePosixPath")
    if "text" in need:
        source += FILE
    if "binary" in need:
        source += BINARY
    if "helpers" in need:
        source += HELPERS
    if "env" in need:
        source += "def os_env_(k):\n    v = native_osenv(k)\n    if v is None: raise KeyError(k)\n    return v\n"
    if "json" in need:
        source = "from json import loads as json_loads_\n" + source
        shims.froms["json_loads_"] = "json.loads"
    if "fnmatch_" in source:
        shims.mods["fnmatch_"] = "fnmatch"
    at = next((i for i, s in enumerate(module.body) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
    here = module.body[at] if module.body else module
    module.body[at:at] = [placed(copy.deepcopy(s), here) for s in ast.parse(source).body]
