"""Files, os, os.path, pathlib, shutil, tempfile and glob, written in Python over a few native functions."""
import ast
import copy
import errno
import os
import stat

from library import placed
from types_ import Refused

# Only the definitions that a program reaches are added to it, and of a class only the methods whose name it uses.
FILE = '''
class TextFile_:
    def __init__(self, name, mode, newline, errors, encoding, id):
        self.name, self.mode, self.newline_, self.errors, self.encoding, self.id_ = name, mode, newline, errors, encoding, id
        self.closed = False
        self.loaded_ = False
        self.lines_ = []
        self.at_ = 0
        if "b" in mode: native_stop("a mode with b that is only known at run time is not supported by the experiment")
    def __repr__(self): return f"<_io.TextIOWrapper name={self.name!r} mode={self.mode!r} encoding={self.encoding!r}>"
    def load_(self, whole):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if not self.loaded_:
            if "r" not in self.mode and "+" not in self.mode: raise OSError("not readable")
            self.lines_ = native_flines(self.id_, self.newline_, self.encoding, self.errors, whole)
            self.at_ = 0
            self.loaded_ = True
    def rest_(self): return native_bytelen("".join(self.lines_[self.at_:])) if self.loaded_ else 0
    def read(self, size=-1):
        if not self.loaded_ and not self.closed and (size is None or size < 0) and ("r" in self.mode or "+" in self.mode):
            self.lines_ = []
            self.at_ = 0
            self.loaded_ = True
            return native_ftext(self.id_, self.newline_, self.encoding, self.errors)
        self.load_(size is None or size < 0)
        text = "".join(self.lines_[self.at_:])
        self.at_ = len(self.lines_)
        if size is None or size < 0 or size >= len(text): return text
        self.lines_ = text[size:].splitlines(True)
        self.at_ = 0
        return text[:size]
    def readline(self):
        self.load_(False)
        if self.at_ >= len(self.lines_): return ""
        self.at_ += 1
        return self.lines_[self.at_ - 1]
    def readlines(self):
        self.load_(False)
        out = self.lines_[self.at_:]
        self.at_ = len(self.lines_)
        return out
    def __iter__(self): return self
    def __next__(self):
        self.load_(False)
        if self.at_ >= len(self.lines_): raise StopIteration
        self.at_ += 1
        return self.lines_[self.at_ - 1]
    def write(self, text):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if self.mode == "r": raise OSError("not writable")
        if isinstance(text, bytes): raise TypeError("write() argument must be str, not bytes")
        if self.loaded_:
            if self.at_ < len(self.lines_): native_stop("writing to a file in the middle of reading it is not supported by the experiment")
            self.loaded_ = False
        native_fput(self.id_, text if self.newline_ in "\\nt" else text.replace("\\n", self.newline_), self.encoding, self.errors)
        return len(text)
    def writelines(self, lines):
        for x in lines: self.write(x)
    def seek(self, to, whence=0):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if whence and to: raise OSError("can't do nonzero end-relative seeks" if whence == 2 else "can't do nonzero cur-relative seeks")
        if whence == 1: return self.tell()
        self.loaded_ = False
        return native_fseek(self.id_, to, whence, 0)
    def tell(self): return native_fseek(self.id_, 0, 1, self.rest_())
    def truncate(self, size=None):
        n = self.tell() if size is None else size
        native_fcut(self.id_, n)
        return n
    def readable(self): return "r" in self.mode or "+" in self.mode
    def writable(self): return self.mode != "r"
    def seekable(self): return True
    def isatty(self): return False
    def fileno(self): return self.id_ + 3
    def flush(self):
        if self.closed: raise ValueError("I/O operation on closed file.")
        native_fflush()
    def close(self):
        if not self.closed: native_fclose(self.id_)
        self.closed = True
    def __enter__(self):
        if self.closed: raise ValueError("I/O operation on closed file.")
        return self
    def __exit__(self, kind, error, trace): self.close()
class BinaryFile_:
    def __init__(self, name, mode, id):
        self.name, self.mode, self.closed, self.id_ = name, mode, False, id
        self.data_ = bytes([])
        self.at_ = 0
        self.loaded_ = False
    def load_(self):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if not self.loaded_:
            if "r" not in self.mode and "+" not in self.mode: raise OSError("not readable")
            self.data_ = bytes(native_fbytes(self.id_))
            self.at_ = 0
            self.loaded_ = True
    def read(self, size=-1):
        self.load_()
        i = self.at_
        self.at_ = len(self.data_) if size is None or size < 0 else min(i + size, len(self.data_))
        if i == 0 and self.at_ == len(self.data_): return self.data_
        return self.data_[i:self.at_]
    def read1(self, size=-1): return self.read(size)
    def readline(self):
        self.load_()
        i = self.at_
        k = self.data_.find(b"\\n", i)
        self.at_ = len(self.data_) if k < 0 else k + 1
        return self.data_[i:self.at_]
    def readlines(self): return [x for x in self]
    def __iter__(self): return self
    def __next__(self):
        x = self.readline()
        if len(x) == 0: raise StopIteration
        return x
    def write(self, data):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if self.mode == "rb": raise OSError("write")
        if isinstance(data, str): raise TypeError("a bytes-like object is required, not 'str'")
        if self.loaded_:
            if self.at_ < len(self.data_): native_fseek(self.id_, self.at_ - len(self.data_), 1, 0)
            self.loaded_ = False
        native_fputb(self.id_, data.xs)
        return len(data)
    def writelines(self, lines):
        for x in lines: self.write(x)
    def tell(self): return native_fseek(self.id_, 0, 1, len(self.data_) - self.at_ if self.loaded_ else 0)
    def seek(self, to, whence=0):
        if self.closed: raise ValueError("I/O operation on closed file.")
        if whence == 1: to += self.tell()
        self.loaded_ = False
        return native_fseek(self.id_, to, 0 if whence == 1 else whence, 0)
    def truncate(self, size=None):
        n = self.tell() if size is None else size
        native_fcut(self.id_, n)
        return n
    def readable(self): return "r" in self.mode or "+" in self.mode
    def writable(self): return self.mode != "rb"
    def seekable(self): return True
    def isatty(self): return False
    def fileno(self): return self.id_ + 3
    def flush(self): native_fflush()
    def close(self):
        if not self.closed: native_fclose(self.id_)
        self.closed = True
    def __enter__(self): return self
    def __exit__(self, kind, error, trace): self.close()
class StreamBytes_:
    def __init__(self, fd): self.fd_ = fd
    def write(self, data):
        native_outb(self.fd_, data.xs)
        return len(data)
    def writelines(self, lines):
        for x in lines: self.write(x)
    def flush(self): pass
class StatResult_:
    def __init__(self, p, own):
        self.st_mode = native_ostat(p, own + 10)
        self.st_ino = native_ostat(p, own + 14)
        self.st_dev = native_ostat(p, own + 13)
        self.st_nlink = native_ostat(p, own + 15)
        self.st_uid = native_ostat(p, own + 16)
        self.st_gid = native_ostat(p, own + 17)
        self.st_size = native_ostat(p, own + 3)
        self.st_atime = native_ostat(p, own + 18) + 1e-9 * native_ostat(p, own + 19)
        self.st_mtime = native_ostat(p, own + 11) + 1e-9 * native_ostat(p, own + 12)
        self.st_ctime = native_ostat(p, own + 20) + 1e-9 * native_ostat(p, own + 21)
        self.st_atime_ns = native_ostat(p, own + 18) * 1000000000 + native_ostat(p, own + 19)
        self.st_mtime_ns = native_ostat(p, own + 11) * 1000000000 + native_ostat(p, own + 12)
        self.st_ctime_ns = native_ostat(p, own + 20) * 1000000000 + native_ostat(p, own + 21)
class DirEntry_:
    def __init__(self, name, path): self.name, self.path = name, path
    def __repr__(self): return f"<DirEntry {self.name!r}>"
    def __str__(self): return self.path
    def is_symlink(self): return native_ostat(self.path, 5) > 0
    def is_dir(self, *, follow_symlinks=True): return native_ostat(self.path, 2) > 0 and (follow_symlinks or native_ostat(self.path, 5) <= 0)
    def is_file(self, *, follow_symlinks=True): return native_ostat(self.path, 1) > 0 and (follow_symlinks or native_ostat(self.path, 5) <= 0)
    def stat(self, *, follow_symlinks=True): return StatResult_(self.path, 0 if follow_symlinks else 100)
    def inode(self): return native_ostat(self.path, 114)
class ScanDir_:
    def __init__(self, top):
        self.list_ = [DirEntry_(x, os_join_(top, x)) for x in native_oslist(top)]
        self.at_ = 0
    def __iter__(self): return self
    def __next__(self):
        if self.at_ >= len(self.list_): raise StopIteration
        self.at_ += 1
        return self.list_[self.at_ - 1]
    def close(self): self.list_ = []
    def __enter__(self): return self
    def __exit__(self, kind, error, trace): self.close()
class TempDir_:
    def __init__(self, name): self.name = name
    def cleanup(self): os_rmtree_(self.name, True)
    def __enter__(self): return self.name
    def __exit__(self, kind, error, trace): self.cleanup()
def open_text_(name, mode, newline, errors, encoding): return TextFile_(name, mode, newline, errors, encoding, native_fopen(name, mode))
def open_bytes_(name, mode): return BinaryFile_(name, mode, native_fopen(name, mode))
class SHUTILERROR(OSError): pass
class SameFileError(SHUTILERROR): pass
def os_join_(a, b): return a + b if a.endswith("/") or not a else a + "/" + b
def os_makedirs_(p, mode, exist_ok):
    done = "/" if p.startswith("/") else ""
    parts = [x for x in p.split("/") if x]
    if not parts: native_osdo("mkdir", p, "", mode)
    for i, x in enumerate(parts):
        done += x
        if i + 1 < len(parts):
            if native_ostat(done, 0) <= 0: native_osdo("mkdir", done, "", 511)
        elif not exist_ok or native_ostat(done, 2) <= 0: native_osdo("mkdir", p, "", mode)
        done += "/"
def os_removedirs_(p):
    native_osdo("rmdir", p, "", 0)
    p = p.rstrip("/")
    while "/" in p:
        p = p[:p.rfind("/")].rstrip("/")
        if not p: return
        try: native_osdo("rmdir", p, "", 0)
        except OSError: return
def os_abspath_(p):
    if not p.startswith("/"): p = native_oscwd() + "/" + p
    out = []
    for x in p.split("/"):
        if x == "..":
            if out: out.pop()
        elif x and x != ".": out.append(x)
    return "/" + "/".join(out)
def os_realpath_(p):
    todo = p.split("/")[::-1]
    out = [] if p.startswith("/") else [x for x in native_oscwd().split("/") if x]
    links = 0
    while todo:
        x = todo.pop()
        if x == "..":
            if out: out.pop()
        elif x and x != ".":
            q = "/" + "/".join(out + [x])
            if native_ostat(q, 5) > 0 and links < 40:
                links += 1
                to = native_oslink(q)
                if to.startswith("/"): out = []
                todo += to.split("/")[::-1]
            else: out.append(x)
    return "/" + "/".join(out)
def os_relpath_(p, start):
    if not p: raise ValueError("no path specified")
    a = [x for x in os_abspath_(p).split("/") if x]
    b = [x for x in os_abspath_(start).split("/") if x]
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    return "/".join([".."] * (len(b) - i) + a[i:]) or "."
def os_commonpath_(paths):
    xs = [str(p) for p in paths]
    if not xs: raise ValueError("commonpath() arg is an empty iterable")
    full = [x.startswith("/") for x in xs]
    if any(full) and not all(full): raise ValueError("Can't mix absolute and relative paths")
    split = [[y for y in x.split("/") if y and y != "."] for x in xs]
    a, b = min(split), max(split)
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    return ("/" if full[0] else "") + "/".join(a[:i])
def os_expanduser_(p):
    if p != "~" and not p.startswith("~/"): return p
    return (os_getenv_("HOME", "/").rstrip("/") + p[1:]) or "/"
def os_getenv_(k, d):
    v = native_osenv(k)
    return d if v is None else v
def os_env_(k):
    v = native_osenv(k)
    if v is None: raise KeyError(k)
    return v
def os_samefile_(p, q): return native_ostat(p, 14) == native_ostat(q, 14) and native_ostat(p, 13) == native_ostat(q, 13)
def os_rmtree_(p, ignore):
    try:
        if native_ostat(p, 5) > 0: raise OSError("Cannot call rmtree on a symbolic link")
        for x in native_oslist(p):
            q = p + "/" + x
            if native_ostat(q, 2) > 0 and native_ostat(q, 5) <= 0: os_rmtree_(q, ignore)
            else: native_osdo("remove", q, "", 0)
        native_osdo("rmdir", p, "", 0)
    except OSError:
        if not ignore: raise
def os_walk_(top, links):
    dirs, files = [], []
    if native_ostat(top, 2) <= 0: return
    for x in native_oslist(top):
        (dirs if native_ostat(os_join_(top, x), 2) > 0 else files).append(x)
    yield top, dirs, files
    for d in dirs:
        q = os_join_(top, d)
        if links or native_ostat(q, 5) <= 0: yield from os_walk_(q, links)
def os_walk_up_(top, links):
    dirs, files = [], []
    if native_ostat(top, 2) <= 0: return
    for x in native_oslist(top):
        (dirs if native_ostat(os_join_(top, x), 2) > 0 else files).append(x)
    for d in dirs:
        q = os_join_(top, d)
        if links or native_ostat(q, 5) <= 0: yield from os_walk_up_(q, links)
    yield top, dirs, files
def os_walk_told_(top, links, fail):
    dirs, files, names = [], [], []
    try: names = native_oslist(top)
    except OSError as e:
        fail(e)
        return
    for x in names:
        (dirs if native_ostat(os_join_(top, x), 2) > 0 else files).append(x)
    yield top, dirs, files
    for d in dirs:
        q = os_join_(top, d)
        if links or native_ostat(q, 5) <= 0: yield from os_walk_told_(q, links, fail)
def os_same_file_(p, q, shallow):
    if native_ostat(p, 10) & 0o170000 != 0o100000 or native_ostat(q, 10) & 0o170000 != 0o100000: return False
    if native_ostat(p, 3) != native_ostat(q, 3): return False
    if shallow and native_ostat(p, 11) == native_ostat(q, 11) and native_ostat(p, 12) == native_ostat(q, 12): return True
    return native_ossame(p, q)
def sh_target_(p, q): return os_join_(q, p[p.rfind("/") + 1:]) if native_ostat(q, 2) > 0 else q
def sh_copy_(how, p, q):
    if native_ostat(p, 0) > 0 and native_ostat(q, 0) > 0 and os_samefile_(p, q): raise SameFileError(f"{p!r} and {q!r} are the same file")
    native_osdo(how, p, q, 0)
    return q
def sh_copytree_(p, q, links, exist_ok):
    names = native_oslist(p)
    os_makedirs_(q, 511, exist_ok)
    for x in names:
        a, b = os_join_(p, x), os_join_(q, x)
        if links and native_ostat(a, 5) > 0: native_osdo("symlink", native_oslink(a), b, 0)
        elif native_ostat(a, 2) > 0: sh_copytree_(a, b, links, exist_ok)
        else: sh_copy_("copy2", a, b)
    return q
def sh_move_(p, q):
    to = q
    if native_ostat(q, 2) > 0:
        if native_ostat(p, 0) > 0 and os_samefile_(p, q):
            native_osdo("rename", p, q, 0)
            return q
        s = p.rstrip("/")
        to = os_join_(q, s[s.rfind("/") + 1:])
        if native_ostat(to, 0) > 0: raise SHUTILERROR(f"Destination path '{to}' already exists")
    if native_ostat(p, 4) <= 0: native_osdo("copyfile", p, to, 0)
    if native_ostat(p, 2) > 0 and native_ostat(p, 5) <= 0 and (os_abspath_(to) + "/").startswith(os_abspath_(p) + "/"): raise SHUTILERROR(f"Cannot move a directory '{p}' into itself '{q}'.")
    try: native_osdo("rename", p, to, 0)
    except OSError:
        if native_ostat(p, 5) > 0:
            native_osdo("symlink", native_oslink(p), to, 0)
            native_osdo("remove", p, "", 0)
        elif native_ostat(p, 2) > 0:
            sh_copytree_(p, to, True, False)
            os_rmtree_(p, False)
        else:
            sh_copy_("copy2", p, to)
            native_osdo("remove", p, "", 0)
    return to
def tmp_name_(suffix, prefix, dir, folder): return native_ostemp(os_join_(os_abspath_(dir), prefix), suffix, folder)
def tmp_open_(suffix, prefix, dir):
    name = tmp_name_(suffix, prefix, dir, False)
    return native_fopen(name, "r+") + 3, name
def path_read_(p, encoding, errors, newline):
    with TextFile_(p, "r", newline, errors, encoding, native_fopen(p, "r")) as f: return f.read()
def path_write_(p, text, encoding, errors, newline):
    with TextFile_(p, "w", newline, errors, encoding, native_fopen(p, "w")) as f: return f.write(text)
def glob_magic_(s): return "*" in s or "?" in s or "[" in s
def glob_below_(top, dirs):
    out = []
    for x in native_oslist(top or ".") if native_ostat(top or ".", 2) > 0 else []:
        if not x.startswith("."):
            q = os_join_(top, x)
            down = native_ostat(q, 2) > 0
            if down or not dirs: out.append(x)
            if down: out += [x + "/" + y for y in glob_below_(q, dirs)]
    return out
def glob_in_(top, name, deep, dirs):
    if not glob_magic_(name): return [name] if (native_ostat(os_join_(top, name), 4) > 0 if name else native_ostat(top, 2) > 0) else []
    if deep and name == "**": return [""] + glob_below_(top, dirs) if native_ostat(top or ".", 2) > 0 else []
    if native_ostat(top or ".", 2) <= 0: return []
    return [x for x in native_oslist(top or ".") if fnmatch_.fnmatchcase(x, name) and (name.startswith(".") or not x.startswith(".")) and (not dirs or native_ostat(os_join_(top, x), 2) > 0)]
def glob_find_(pattern, deep, dirs):
    i = pattern.rfind("/") + 1
    head, name = pattern[:i], pattern[i:]
    if head.strip("/"): head = head.rstrip("/")
    if not glob_magic_(pattern):
        if name: return [pattern] if native_ostat(pattern, 4) > 0 else []
        return [pattern] if native_ostat(head, 2) > 0 else []
    if not head: return glob_in_("", name, deep, dirs)
    tops = glob_find_(head, deep, True) if head != pattern and glob_magic_(head) else [head]
    return [os_join_(top, x) for top in tops for x in glob_in_(top, name, deep, dirs)]
def glob_(pattern, deep):
    out = glob_find_(pattern, deep, False)
    return out[1:] if deep and pattern.startswith("**") and out and not out[0] else out
'''
MODES = {"r", "w", "a", "x", "r+", "w+", "a+", "x+"}
P = lambda f: ("p", f)
OS = {
    "os.path.exists": P("native_ostat(str(p), 0) > 0"), "os.path.isfile": P("native_ostat(str(p), 1) > 0"), "os.path.isdir": P("native_ostat(str(p), 2) > 0"),
    "os.path.lexists": P("native_ostat(str(p), 4) > 0"), "os.path.islink": P("native_ostat(str(p), 5) > 0"), "os.path.getsize": P("native_ostat(str(p), 3)"),
    "os.path.getmtime": P("StatResult_(str(p), 0).st_mtime"), "os.path.getatime": P("StatResult_(str(p), 0).st_atime"), "os.path.getctime": P("StatResult_(str(p), 0).st_ctime"),
    "os.path.samefile": ("p, q", "os_samefile_(str(p), str(q))"), "os.path.realpath": P("os_realpath_(str(p))"), "os.path.expanduser": P("os_expanduser_(str(p))"),
    "os.path.normcase": P("str(p)"), "os.path.splitdrive": P("('', str(p))"), "os.path.commonpath": ("paths", "os_commonpath_(paths)"),
    "os.path.relpath": ("p, start='.'", "os_relpath_(str(p), str(start))"), "os.path.abspath": P("os_abspath_(str(p))"),
    "os.stat": ("p", "StatResult_(str(p), 0)"), "os.lstat": P("StatResult_(str(p), 100)"), "os.fspath": P("str(p)"),
    "os.listdir": ("p='.'", "native_oslist(str(p))"), "os.scandir": ("p='.'", "ScanDir_(str(p))"), "os.getcwd": ("", "native_oscwd()"),
    "os.remove": P("native_osdo('remove', str(p), '', 0)"), "os.unlink": P("native_osdo('remove', str(p), '', 0)"), "os.rmdir": P("native_osdo('rmdir', str(p), '', 0)"),
    "os.removedirs": P("os_removedirs_(str(p))"), "os.mkdir": ("p, mode=511", "native_osdo('mkdir', str(p), '', mode)"), "os.makedirs": ("p, mode=511, exist_ok=False", "os_makedirs_(str(p), mode, exist_ok)"),
    "os.rename": ("p, q", "native_osdo('rename', str(p), str(q), 0)"), "os.replace": ("p, q", "native_osdo('rename', str(p), str(q), 0)"),
    "os.symlink": ("p, q", "native_osdo('symlink', str(p), str(q), 0)"), "os.link": ("p, q", "native_osdo('link', str(p), str(q), 0)"), "os.readlink": P("native_oslink(str(p))"),
    "os.chmod": ("p, mode", "native_osdo('chmod', str(p), '', mode)"), "os.truncate": ("p, n", "native_osdo('truncate', str(p), '', n)"), "os.access": ("p, mode", "native_ostat(str(p), 1000 + mode) > 0"),
    "os.fsync": ("fd", "native_fflush()"), "os.close": ("fd", "native_fclose(fd - 3)"), "os.getpid": ("", "native_ospid()"), "os.isatty": ("fd", "native_isatty(fd)"),
    "os.getenv": ("k, d=None", "os_getenv_(k, d)"), "os.environ.get": ("k, d=None", "os_getenv_(k, d)"),
    "tempfile.mkdtemp": ("suffix='', prefix='tmp', dir=T", "tmp_name_(suffix, prefix, str(dir), True)"), "tempfile.gettempdir": ("", "os_getenv_('TMPDIR', '/tmp')"),
    "tempfile.mkstemp": ("suffix='', prefix='tmp', dir=T, text=False", "tmp_open_(suffix, prefix, str(dir))"),
    "tempfile.TemporaryDirectory": ("suffix='', prefix='tmp', dir=T", "TempDir_(tmp_name_(suffix, prefix, str(dir), True))"),
    "shutil.rmtree": ("p, ignore_errors=False", "os_rmtree_(str(p), ignore_errors)"), "shutil.copyfile": ("src, dst", "sh_copy_('copyfile', str(src), str(dst))"),
    "shutil.copy": ("src, dst", "sh_copy_('copy', str(src), sh_target_(str(src), str(dst)))"), "shutil.copy2": ("src, dst", "sh_copy_('copy2', str(src), sh_target_(str(src), str(dst)))"),
    "shutil.copytree": ("src, dst, symlinks=False, dirs_exist_ok=False", "sh_copytree_(str(src), str(dst), symlinks, dirs_exist_ok)"), "shutil.move": ("src, dst", "sh_move_(str(src), str(dst))"),
    "shutil.copyfileobj": ("fsrc, fdst, length=0", "fdst.write(fsrc.read())"),
    "glob.glob": ("pattern, recursive=False", "glob_(str(pattern), recursive)"), "glob.iglob": ("pattern, recursive=False", "iter(glob_(str(pattern), recursive))"),
    "filecmp.cmp": ("f1, f2, shallow=True", "os_same_file_(str(f1), str(f2), shallow)"),
    "stat.S_ISREG": P("p & 0o170000 == 0o100000"), "stat.S_ISDIR": P("p & 0o170000 == 0o040000"), "stat.S_ISLNK": P("p & 0o170000 == 0o120000"), "stat.S_IMODE": P("p & 0o7777"),
}
# Modules that exist here only through the table above, and those with constants.
WHOLE, CONSTANTS = {"shutil", "tempfile", "glob", "filecmp", "stat", "errno", "pathlib"}, {"os": os, "stat": stat, "errno": errno}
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
    def exists(self, follow_symlinks=True): return native_ostat(str(self), 0 if follow_symlinks else 4) > 0
    def is_file(self): return native_ostat(str(self), 1) > 0
    def is_dir(self): return native_ostat(str(self), 2) > 0
    def is_symlink(self): return native_ostat(str(self), 5) > 0
    def stat(self): return StatResult_(str(self), 0)
    def lstat(self): return StatResult_(str(self), 100)
    def samefile(self, other): return os_samefile_(str(self), str(other))
    def readlink(self): return CLASS(native_oslink(str(self)))
    def symlink_to(self, target): native_osdo("symlink", str(target), str(self), 0)
    def chmod(self, mode): native_osdo("chmod", str(self), "", mode)
    def expanduser(self): return CLASS(os_expanduser_(str(self)))
    def read_text(self): return path_read_(str(self), "utf-8", "strict", "t")
    def read_bytes(self):
        with BinaryFile_(str(self), "rb", native_fopen(str(self), "rb")) as f: return f.read()
    def write_bytes(self, data):
        with BinaryFile_(str(self), "wb", native_fopen(str(self), "wb")) as f: return f.write(data)
    def mkdir(self, mode=0o777, parents=False, exist_ok=False):
        if parents: os_makedirs_(str(self), mode, exist_ok)
        elif not exist_ok or not self.is_dir(): native_osdo("mkdir", str(self), "", mode)
    def unlink(self, missing_ok=False):
        if not missing_ok or native_ostat(str(self), 4) > 0: native_osdo("remove", str(self), "", 0)
    def rmdir(self): native_osdo("rmdir", str(self), "", 0)
    def touch(self, mode=0o666, exist_ok=True):
        native_fclose(native_fopen(str(self), "a" if exist_ok else "x"))
    def rename(self, other):
        native_osdo("rename", str(self), str(other), 0)
        return CLASS(str(other))
    def replace(self, other):
        native_osdo("rename", str(self), str(other), 0)
        return CLASS(str(other))
    def absolute(self): return self if self.root_ else CLASS(native_oscwd(), str(self))
    def resolve(self, strict=False):
        if strict: native_ostat(str(self), 3)
        return CLASS(os_realpath_(str(self)))
    def iterdir(self):
        for x in native_oslist(str(self)): yield self / x
    def walk(self, top_down=True, on_error=None, follow_symlinks=False):
        for top, dirs, files in os_walk_(str(self), follow_symlinks) if top_down else os_walk_up_(str(self), follow_symlinks): yield CLASS(top), dirs, files
    def glob(self, pattern):
        for p in self.found_([x for x in pattern.split("/") if x]): yield p
    def rglob(self, pattern):
        for p in self.found_(["**"] + [x for x in pattern.split("/") if x]): yield p
    def found_(self, want):
        if not want: return [self]
        out = []
        if want[0] == "**":
            out += self.found_(want[1:]) if len(want) > 1 else [self]
            if self.is_dir():
                for p in self.iterdir():
                    if p.is_dir() and native_ostat(str(p), 5) <= 0: out += p.found_(want)
            return out
        if self.is_dir():
            for p in self.iterdir():
                if fnmatch_.fnmatchcase(p.name, want[0]) and (len(want) == 1 or p.is_dir()): out += p.found_(want[1:])
        return out
'''
PURE, POSIX = {"PurePath", "PurePosixPath"}, {"Path", "PosixPath"}
def names_in(text):
    """The functions and classes of this file that an expression uses."""
    return [n.id for n in ast.walk(ast.parse(text, mode="eval")) if isinstance(n, ast.Name) and n.id.endswith("_") and not n.id.startswith("native_")]


def reached(text, need, module):
    """The definitions in text that are needed, each class with the methods whose names the program or these definitions use."""
    defs = {d.name: d for d in ast.parse(text).body}
    used = {n.attr for n in ast.walk(module) if isinstance(n, ast.Attribute)} | {n.value for n in ast.walk(module) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier()} | {"write", "read"}
    kept, methods = set(), set()
    while True:
        todo = [defs[k] for k in need if k in defs and k not in kept] + [f for k in kept if isinstance(defs[k], ast.ClassDef) for f in defs[k].body if isinstance(f, ast.FunctionDef) and id(f) not in methods and (f.name in used or f.name.startswith("__"))]
        if not todo:
            break
        for d in todo:
            whole = isinstance(d, ast.ClassDef)
            kept.add(d.name) if d.name in defs and defs[d.name] is d else methods.add(id(d))
            if whole and d.name == "StatResult_":
                d.body[0].body = [s for s in d.body[0].body if s.targets[0].attr in used] or [ast.Pass()]
            for n in (x for part in (d.bases if whole else [d]) for x in ast.walk(part)):
                if isinstance(n, ast.Name) and n.id in defs and n.id not in need:
                    need.append(n.id)
                if isinstance(n, ast.Attribute):
                    used.add(n.attr)
    out = []
    for k, d in defs.items():
        if k in kept:
            if isinstance(d, ast.ClassDef):
                d.body = [f for f in d.body if not isinstance(f, ast.FunctionDef) or id(f) in methods]
            out.append(ast.unparse(d))
    return "\n".join(out) + "\n"


FAMILY = {"OSError", "IOError", "EnvironmentError", "FileNotFoundError", "PermissionError", "FileExistsError", "IsADirectoryError", "NotADirectoryError"}


def files(shims):
    module, full = shims.module, shims.full
    calls = [n for n in ast.walk(module) if isinstance(n, ast.Call)]
    need, busy = [], {id(c.func) for c in calls}
    made = lambda text, at, /, **parts: put(ast.parse(text, mode="eval").body, at, parts)

    def put(tree, at, parts):
        class Do(ast.NodeTransformer):
            def visit_Name(self, n):
                return parts.get(n.id, n)
        return Do().visit(placed(tree, at))

    def said(x, name, call):
        """An argument that is None by default, which stands for that name."""
        name = ast.copy_location(ast.Constant(name), call)
        if x is None or isinstance(x, ast.Constant) and x.value is None:
            return name
        if isinstance(x, (ast.Name, ast.Attribute)):  # it may be None at run time
            none = ast.copy_location(ast.Compare(copy.deepcopy(x), [ast.Is()], [ast.copy_location(ast.Constant(None), call)]), call)
            return ast.copy_location(ast.IfExp(none, name, x), call)
        return x

    def want(*names):
        need.extend(n for n in names if n not in need)

    def given(call, params):
        """The arguments of a call by the names of the parameters, or None when they don't fit."""
        names = [p.split("=")[0].strip() for p in params.split(",") if p.strip()]
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg not in names for k in call.keywords) or len(call.args) > len(names):
            return None
        got = dict(zip(names, call.args)) | {k.arg: k.value for k in call.keywords}
        for p in params.split(","):
            k = p.split("=")[0].strip()
            if "=" in p and (k not in got or k in ("suffix", "prefix", "dir") and isinstance(got[k], ast.Constant) and got[k].value is None):
                got[k] = made("os_getenv_('TMPDIR', '/tmp')" if p.split("=")[1] == "T" else p.split("=")[1].strip(), call)
        return got if set(got) == set(names) else None
    own = {f.name for f in ast.walk(module) if isinstance(f, (ast.FunctionDef, ast.ClassDef))}
    methods = {id(f) for c in ast.walk(module) if isinstance(c, ast.ClassDef) for f in c.body}
    named = {f.name for f in ast.walk(module) if isinstance(f, (ast.FunctionDef, ast.ClassDef)) and id(f) not in methods}
    paths = {full(n).split(".")[-1] for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute)) and (full(n) or "").startswith("pathlib.")}
    if paths - PURE - POSIX:
        raise Refused(1, f"pathlib.{sorted(paths - PURE - POSIX)[0]} is not supported yet")

    def coded(call, kw):
        """What encoding= and errors= and newline= say."""
        enc, how, nl = said(kw.pop("encoding", None), "utf-8", call), said(kw.pop("errors", None), "strict", call), said(kw.pop("newline", None), "t", call)
        if isinstance(enc, ast.Constant):
            plain = str(enc.value).lower().replace("_", "-")
            if plain not in ("utf-8", "utf8", "u8", "utf-8-sig", "ascii", "us-ascii", "latin-1", "latin1", "iso-8859-1", "iso8859-1", "l1"):
                raise Refused(call.lineno, f"files in {enc.value} are not supported yet")
        if isinstance(how, ast.Constant) and how.value not in ("strict", "replace", "ignore", "backslashreplace", "surrogateescape"):
            raise Refused(call.lineno, f"errors={how.value!r} for a file is not supported yet")
        return enc, how, nl

    def passed(call, name):
        """The constants that a parameter of the function around a call gets, or None when it may get anything else."""
        f = next((f for f in ast.walk(module) if isinstance(f, ast.FunctionDef) and any(n is call for s in f.body for n in ast.walk(s)) and any(a.arg == name for a in [*f.args.args, *f.args.kwonlyargs])), None)
        if f is None or any(isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load) for n in ast.walk(f)) or sum(isinstance(g, ast.FunctionDef) and g.name == f.name for g in ast.walk(module)) != 1:
            return None
        names = [a.arg for a in f.args.args]
        given = dict(zip(names[len(names) - len(f.args.defaults):], f.args.defaults)) | {a.arg: d for a, d in zip(f.args.kwonlyargs, f.args.kw_defaults) if d is not None}
        out, heads = set(), set()
        for c in calls:
            if isinstance(c.func, (ast.Name, ast.Attribute)) and (c.func.id if isinstance(c.func, ast.Name) else c.func.attr) == f.name:
                heads.add(id(c.func))
                at = names.index(name) - (isinstance(c.func, ast.Attribute) and names[:1] == ["self"]) if name in names else len(c.args)
                x = next((k.value for k in c.keywords if k.arg == name), c.args[at] if at < len(c.args) else given.get(name))
                xs = [x.body, x.orelse] if isinstance(x, ast.IfExp) else [x]
                if not all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in xs) or any(isinstance(a, ast.Starred) for a in c.args) or any(k.arg is None for k in c.keywords):
                    return None
                out |= {x.value for x in xs}
        if any(isinstance(n, (ast.Name, ast.Attribute)) and isinstance(n.ctx, ast.Load) and id(n) not in heads and (n.id if isinstance(n, ast.Name) else n.attr) == f.name for n in ast.walk(module)):
            return None
        return out

    def opened(call, name, args, kws, id=None):
        """open(name, mode, buffering, encoding, errors, newline)"""
        if any(k.arg is None for k in kws) or any(isinstance(a, ast.Starred) for a in args) or len(args) > 5:
            raise Refused(call.lineno, "these arguments of open() are not supported yet")
        kw = dict(zip(("mode", "buffering", "encoding", "errors", "newline"), args)) | {k.arg: k.value for k in kws}
        mode = kw.pop("mode", None)
        kw.pop("buffering", None)
        if isinstance(mode, ast.IfExp):
            one = lambda m: opened(call, copy.deepcopy(name), [], [ast.keyword("mode", m), *(ast.keyword(k, copy.deepcopy(v)) for k, v in kw.items())], id)
            return ast.copy_location(ast.IfExp(mode.test, one(mode.body), one(mode.orelse)), call)
        enc, how, nl = coded(call, kw)
        if kw:
            raise Refused(call.lineno, f"open() with {sorted(kw)[0]}= is not supported yet")
        text = "r" if mode is None else mode.value if isinstance(mode, ast.Constant) else None
        kinds = passed(call, mode.id) if isinstance(mode, ast.Name) else None
        if kinds and any("b" in k for k in kinds):
            # A parameter that is only ever given these modes.
            if all("b" in k for k in kinds):
                want("open_bytes_")
                return made("open_bytes_(str(N), M)", call, N=name, M=mode)
            want("open_bytes_", "open_text_")
            return made("open_bytes_(str(N), M) if 'b' in M else open_text_(str(N), M, W, H, E)", call, N=name, M=mode, W=nl, H=how, E=enc)
        binary = isinstance(mode, ast.BinOp) and isinstance(mode.right, ast.Constant) and "b" in str(mode.right.value)
        if isinstance(text, str):
            plain = "".join(c for c in text if c not in "tb") if "+" not in text else "".join(c for c in text if c not in "tb+") + "+"
            if plain not in MODES:
                raise Refused(call.lineno, f"open() with mode {text!r} is not supported yet")
            binary = "b" in text
            text = plain[0] + "b" + plain[1:] if binary else plain if "t" not in text else text
        mode = mode if text is None else ast.copy_location(ast.Constant(text), call)
        at = id or made("native_fopen(str(N), M)", call, N=copy.deepcopy(name), M=copy.deepcopy(mode))
        if id is None and any(isinstance(n, ast.Call) for n in ast.walk(name)):
            # The name is worked out once.
            want("open_text_" if not binary else "open_bytes_")
            return made("open_bytes_(str(N), M)" if binary else "open_text_(str(N), M, W, H, E)", call, N=name, M=mode, W=nl, H=how, E=enc)
        want("BinaryFile_" if binary else "TextFile_")
        return made("BinaryFile_(str(N), M, I)" if binary else "TextFile_(str(N), M, W, H, E, I)", call, N=name, M=mode, W=nl, H=how, E=enc, I=at)

    def parts_of_error(h, name):
        for x in ast.walk(h):
            if isinstance(x, ast.Attribute) and x.attr in ("errno", "strerror", "filename") and isinstance(x.value, ast.Name) and x.value.id == name:
                x.__class__, x._fields = ast.Call, ast.Call._fields
                x.func, x.args, x.keywords = ast.copy_location(ast.Name("native_oserror", ast.Load()), h), [x.value, ast.copy_location(ast.Constant(x.attr), h)], []

    def stream(n):
        """sys.stdin, sys.stdout or sys.stderr"""
        k = ast.unparse(n)
        return k[4:] if k in ("sys.stdin", "sys.stdout", "sys.stderr") and full(n) == k else None

    def whole_text(n):
        """sys.stdin.buffer.read().decode(..), which the runtime reads as text"""
        x = n.func.value if isinstance(n.func, ast.Attribute) and n.func.attr == "decode" else None
        opts = [*n.args, *(k.value for k in n.keywords)]
        return isinstance(x, ast.Call) and not x.args and ast.unparse(x.func) == "sys.stdin.buffer.read" and all(isinstance(v, ast.Constant) for v in opts)

    # f(**OPTIONS), where OPTIONS is a dictionary of constants that is only used in this way.
    tables = {s.targets[0].id: s.value for s in module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and (isinstance(s.value, ast.Dict) and all(isinstance(x, ast.Constant) for x in [*s.value.keys, *s.value.values])
              or isinstance(s.value, ast.Call) and full(s.value.func) == "dict" and not s.value.args and all(k.arg and isinstance(k.value, ast.Constant) for k in s.value.keywords))}
    for name, v in tables.items():
        spread = [(c, k) for c in calls for k in c.keywords if k.arg is None and isinstance(k.value, ast.Name) and k.value.id == name]
        if spread and sum(isinstance(n, ast.Name) and n.id == name for n in ast.walk(module)) == len(spread) + 1:
            pairs = [(k.value, x) for k, x in zip(v.keys, v.values)] if isinstance(v, ast.Dict) else [(k.arg, k.value) for k in v.keywords]
            for c, k in spread:
                i = c.keywords.index(k)
                c.keywords[i:i + 1] = [ast.copy_location(ast.keyword(a, copy.deepcopy(x)), k) for a, x in pairs]

    class Do(ast.NodeTransformer):
        def visit_Assign(self, s):
            v = s.value
            if isinstance(v, ast.Call) and full(v.func) == "io.TextIOWrapper" and len(s.targets) == 1 and (k := stream(s.targets[0])) and v.args and ast.unparse(v.args[0]) == f"sys.{k}.buffer":
                # sys.stdout = io.TextIOWrapper(sys.stdout.buffer, ..)
                return self.visit(ast.copy_location(ast.Expr(made(f"sys.{k}.reconfigure()", s)), s)) if not v.keywords else ast.copy_location(ast.Expr(ast.copy_location(ast.Call(made(f"sys.{k}.reconfigure", s), [], [w for w in v.keywords if w.arg not in ("line_buffering", "write_through")]), s)), s)
            self.generic_visit(s)
            return s

        def visit_Call(self, n):
            if whole_text(n):
                return n
            if isinstance(n.func, ast.Attribute) and (k := stream(n.func.value)) and n.func.attr in ("isatty", "fileno") and not n.args:
                fd = ("stdin", "stdout", "stderr").index(k)
                return made(f"native_isatty({fd})" if n.func.attr == "isatty" else str(fd), n)
            if full(n.func) == "io.TextIOWrapper" and n.args and isinstance(n.args[0], ast.Attribute) and n.args[0].attr == "buffer" and (k := stream(n.args[0].value)) in ("stdout", "stderr"):
                return n.args[0].value
            self.generic_visit(n)
            f = n.func
            name = full(f) if isinstance(f, (ast.Name, ast.Attribute)) else None
            if name is None and isinstance(f, ast.Attribute) and f.attr == "get" and full(f.value) == "os.environ":
                name = "os.environ.get"
            if name in ("open", "io.open") and "open" not in named and n.args:
                return opened(n, n.args[0], n.args[1:], n.keywords)
            if name == "os.fdopen" and n.args:
                return opened(n, ast.copy_location(ast.Constant("<file>"), n), n.args[1:], n.keywords, made("F - 3", n, F=n.args[0]))
            if name == "tempfile.NamedTemporaryFile":
                kw = dict(zip(("mode", "buffering", "encoding", "newline"), n.args)) | {k.arg: k.value for k in n.keywords}
                if len(n.args) > 4 or not (isinstance(d := kw.pop("delete", None), ast.Constant) and d.value is False):
                    raise Refused(n.lineno, "tempfile.NamedTemporaryFile is only supported with delete=False")
                got = given(ast.Call(n.func, [], [ast.keyword(k, kw.pop(k)) for k in ("suffix", "prefix", "dir") if k in kw], lineno=n.lineno, col_offset=0), "suffix='', prefix='tmp', dir=T")
                want("tmp_name_", "os_getenv_")
                return opened(n, made("tmp_name_(suffix, prefix, str(dir), False)", n, **got), [], [ast.keyword(k, v) for k, v in ({"mode": ast.copy_location(ast.Constant("w+b"), n)} | kw).items()])
            if isinstance(f, ast.Attribute) and paths and f.attr in ("open", "read_text", "write_text") and full(f) is None and f.attr not in own:
                if f.attr == "open":
                    return opened(n, f.value, n.args, n.keywords)
                names = ("data",) * (f.attr == "write_text") + ("encoding", "errors", "newline")
                kw = dict(zip(names, n.args)) | {k.arg: k.value for k in n.keywords}
                if len(n.args) > len(names) or set(kw) - set(names) or "data" in names and "data" not in kw:
                    raise Refused(n.lineno, f"these arguments of {f.attr} are not supported yet")
                data, (enc, how, nl) = kw.pop("data", None), coded(n, kw)
                want("path_write_" if data is not None else "path_read_")
                return made("path_read_(str(P), E, H, W)" if data is None else "path_write_(str(P), D, E, H, W)", n, P=f.value, D=data, E=enc, H=how, W=nl)
            if name in ("pathlib.Path.cwd", "pathlib.Path.home") or isinstance(f, ast.Attribute) and f.attr in ("cwd", "home") and full(f.value) == "pathlib.Path":
                want("Path", "os_getenv_")
                return made("Path(native_oscwd())" if f.attr == "cwd" else "Path(os_getenv_('HOME', '/'))", n)
            if name in OS:
                params, text = OS[name]
                got = given(n, params)
                if got is None:
                    raise Refused(n.lineno, f"these arguments of {name} are not supported yet")
                text = text.replace("SHUTILERROR", error)
                want(*names_in(text), *("os_getenv_" for k in ("dir",) if k in got))
                return made(text, n, **got)
            if name == "os.walk":
                got = given(n, "top, topdown=True, onerror=None, followlinks=False")
                told = got is not None and not (isinstance(got["onerror"], ast.Constant) and got["onerror"].value is None)
                if got is None or not isinstance(got["topdown"], ast.Constant) or told and not got["topdown"].value:
                    raise Refused(n.lineno, "these arguments of os.walk are not supported yet")
                if told:
                    want("os_walk_told_")
                    for g in ast.walk(module):
                        if isinstance(g, ast.FunctionDef) and isinstance(got["onerror"], ast.Name) and g.name == got["onerror"].id and g.args.args:
                            parts_of_error(g, g.args.args[0].arg)
                    return made("os_walk_told_(str(P), F, E)", n, P=got["top"], F=got["followlinks"], E=got["onerror"])
                walk = "os_walk_" if got["topdown"].value else "os_walk_up_"
                want(walk)
                return made(f"{walk}(str(P), F)", n, P=got["top"], F=got["followlinks"])
            if name and name.startswith("os.path.") and paths and name not in ("os.path.commonprefix",):
                n.args = [ast.copy_location(ast.Call(ast.copy_location(ast.Name("str", ast.Load()), n), [a], []), n) if not isinstance(a, (ast.Starred, ast.Constant)) else a for a in n.args]
            if name == "json.load" and len(n.args) == 1 and ast.unparse(n.args[0]) != "sys.stdin" and "io" not in ast.unparse(n.args[0]):
                f.__class__, f._fields, f.id, f.ctx = ast.Name, ast.Name._fields, "json_loads_", ast.Load()
                n.args = [made("X.read()", n, X=n.args[0])]
                want("json")
            return n

        def value(self, n, name):
            """What a name stands for where it is not called: a constant, or a function that is passed on."""
            mod, _, last = name.rpartition(".")
            if name in ("shutil.Error", "shutil.SameFileError"):
                want("SameFileError", error)
                return ast.copy_location(ast.Name(error if last == "Error" else last, n.ctx), n)
            if mod in CONSTANTS and isinstance(n.ctx, ast.Load) and last not in ("environ", "path"):
                v = getattr(CONSTANTS[mod], last, self)
                if v is None or isinstance(v, (int, str)):
                    return ast.copy_location(ast.Constant(v), n)
            if mod == "os.path" and last in ("sep", "curdir", "pardir", "extsep", "altsep", "pathsep"):
                return ast.copy_location(ast.Constant(getattr(os.path, last)), n)
            if name in OS and id(n) not in busy and isinstance(n.ctx, ast.Load):
                params, text = OS[name]
                first = params.split(",")[0].split("=")[0].strip()
                if not first or any("=" not in p for p in params.split(",")[1:]):
                    raise Refused(n.lineno, f"passing {name} on as a value is not supported yet")
                want(*names_in(text))
                got = {p.split("=")[0].strip(): made(p.split("=")[1], n) for p in params.split(",")[1:]} | {first: ast.copy_location(ast.Name("path_", ast.Load()), n)}
                return ast.copy_location(ast.Lambda(ast.arguments([], [ast.copy_location(ast.arg("path_"), n)], None, [], [], None, []), made(text, n, **got)), n)
            if mod.split(".")[0] in WHOLE - {"pathlib"} and name not in OS and name != "tempfile.NamedTemporaryFile":
                raise Refused(n.lineno, f"{name} is not supported yet")
            return n

        def visit_Attribute(self, n):
            self.generic_visit(n)
            name = full(n) or ""
            if name.startswith("pathlib."):
                kind = "Path" if name[8:] in POSIX else "PurePath"
                want(kind)
                return ast.copy_location(ast.Name(kind, n.ctx), n)
            if n.attr == "buffer" and (k := stream(n.value)):
                if k == "stdin":
                    want("BinaryFile_")
                    return made("BinaryFile_('<stdin>', 'rb', native_fstd(0))", n) if "stdin_bytes_" not in shared else ast.copy_location(ast.Name("stdin_bytes_", ast.Load()), n)
                want("StreamBytes_")
                return made(f"StreamBytes_({1 if k == 'stdout' else 2})", n)
            return self.value(n, name)

        def visit_Name(self, n):
            name = full(n) or ""
            if name.startswith("pathlib."):
                kind = "Path" if name[8:] in POSIX else "PurePath"
                want(kind)
                n.id = kind
            return self.value(n, name) if "." in name else n

        def visit_Subscript(self, n):
            self.generic_visit(n)
            if full(n.value) == "os.environ" and isinstance(n.ctx, ast.Load):
                want("os_env_")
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
                parts_of_error(h, h.name)
            self.generic_visit(h)
            return h

        def visit_ImportFrom(self, s):
            if s.module == "pathlib":
                s.names = []
            if s.module == "os":
                s.names = [a for a in s.names if a.name not in ("environ", "walk", "fdopen") and "os." + a.name not in OS and (a.name == "path" or not isinstance(getattr(os, a.name, self), (int, str, type(None))))]
            if s.module == "os.path":
                s.names = [a for a in s.names if "os.path." + a.name not in OS and not isinstance(getattr(os.path, a.name, self), (int, str, type(None)))]
            if s.module in WHOLE - {"pathlib"}:
                s.names = []
            if s.module == "io":
                s.names = [a for a in s.names if a.name not in ("TextIOWrapper", "open")]
            return s if s.names else None

        def visit_Import(self, s):
            s.names = [a for a in s.names if a.name not in WHOLE]
            return s if s.names else None
    if not (paths or any(full(c.func) in ("open", "io.open", "json.load") or (full(c.func) or "").split(".")[0] in WHOLE | {"os"} for c in calls if isinstance(c.func, (ast.Name, ast.Attribute)))
            or any((full(n) or "").split(".")[0] in WHOLE | {"os"} and "." in full(n) or isinstance(n, ast.Attribute) and n.attr in ("buffer", "isatty", "fileno") and stream(n.value) for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute)))):
        return
    if paths and own & {"Path", "PurePath"}:
        raise Refused(1, "a class with the name of one in pathlib is not supported yet")
    error = "Error" if "Error" not in own else "shutil_Error"
    shared = {"stdin_bytes_"} if sum(isinstance(n, ast.Attribute) and n.attr == "buffer" and stream(n.value) == "stdin" for n in ast.walk(module)) > 0 else set()
    Do().visit(module)
    for node in ast.walk(module):
        for part in ("body",):
            if isinstance(getattr(node, part, None), list) and not node.body and isinstance(node, (ast.FunctionDef, ast.If, ast.Try, ast.With, ast.For, ast.While)):
                node.body = [placed(ast.Pass(), node)]
    if not need:
        return
    text = FILE
    if "Path" in need:
        text += (PATH + REAL).replace("CLASS", "Path").replace("SHOWN", "PosixPath").replace("\n\n    def", "\n    def")
    if "BinaryFile_" not in need and "open_bytes_" not in need:
        text = text.replace('        if isinstance(text, bytes): raise TypeError("write() argument must be str, not bytes")\n', "")
    if "PurePath" in need:
        text += PATH.replace("CLASS", "PurePath").replace("SHOWN", "PurePosixPath")
    source = reached(text.replace("SHUTILERROR", error), need, module)
    if "fnmatch_." in source:
        source = "import fnmatch as fnmatch_\n" + source
    if shared and "BinaryFile_" in need:
        source += "\nstdin_bytes_ = BinaryFile_('<stdin>', 'rb', native_fstd(0))\n"
    if "json" in need:
        source = "from json import loads as json_loads_\n" + source
        shims.froms["json_loads_"] = "json.loads"
    if "fnmatch_." in source:
        shims.mods["fnmatch_"] = "fnmatch"
    at = next((i for i, s in enumerate(module.body) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
    here = module.body[at] if module.body else module
    module.body[at:at] = [placed(copy.deepcopy(s), here) for s in ast.parse(source).body]
