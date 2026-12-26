"""Classes based on cmd.Cmd get its methods written out, and csv.DictReader with .fieldnames becomes a class.

The text follows Python's own cmd.py and csv.py. The lists that 'help' prints are known here.
"""
import ast
import cmd
import copy
import inspect
import io

from library import placed
from types_ import Refused

ATTRIBUTES = '''
prompt = "(Cmd) "
ruler = "="
lastcmd = ""
intro = None
doc_leader = ""
doc_header = "Documented commands (type help <topic>):"
misc_header = "Miscellaneous help topics:"
undoc_header = "Undocumented commands:"
nohelp = "*** No help on %s"
use_rawinput = 1
'''
METHODS = '''
def __init__(self, completekey="tab", stdin=None, stdout=None):
    self.stdin = stdin if stdin is not None else sys.stdin
    self.stdout = stdout if stdout is not None else sys.stdout
    self.cmdqueue = []
    self.completekey = completekey
def cmdloop(self, intro=None):
    self.preloop()
    if intro is not None: self.intro = intro
    if self.intro: self.stdout.write(str(self.intro) + "\\n")
    stop = None
    while not stop:
        if self.cmdqueue:
            line = self.cmdqueue.pop(0)
        elif self.use_rawinput:
            try: line = input(self.prompt)
            except EOFError: line = "EOF"
        else:
            self.stdout.write(self.prompt)
            line = self.stdin.readline()
            if not len(line): line = "EOF"
            else: line = line.rstrip("\\r\\n")
        line = self.precmd(line)
        stop = self.onecmd(line)
        stop = self.postcmd(stop, line)
    self.postloop()
def precmd(self, line): return line
def postcmd(self, stop, line): return stop
def preloop(self): pass
def postloop(self): pass
def parseline(self, line):
    line = line.strip()
    if not line: return None, None, line
    elif line[0] == "?": line = "help " + line[1:]
    elif line[0] == "!":
        SHELL
    i, n = 0, len(line)
    while i < n and line[i] in "IDENT": i = i + 1
    return line[:i], line[i:].strip(), line
def onecmd(self, line):
    cmd, arg, line = self.parseline(line)
    if not line: return self.emptyline()
    if cmd is None: return self.default(line)
    self.lastcmd = line
    if line == "EOF": self.lastcmd = ""
    if cmd == "": return self.default(line)
    func = getattr(self, "do_" + cmd, None)
    if func is None: return self.default(line)
    return func(arg)
def emptyline(self):
    if self.lastcmd: return self.onecmd(self.lastcmd)
def default(self, line):
    self.stdout.write("*** Unknown syntax: %s\\n" % line)
def do_help(self, arg):
    if arg:
        TOPICS
        docs = DOCS
        if docs.get(arg): self.stdout.write("%s\\n" % docs[arg])
        else: self.stdout.write("%s\\n" % self.nohelp.replace("%s", arg, 1))
    else:
        self.stdout.write("%s\\n" % str(self.doc_leader))
        PARTS
'''


def consoles(shims):
    module, full = shims.module, shims.full
    classes = {c.name: c for c in ast.walk(module) if isinstance(c, ast.ClassDef)}
    for c in classes.values():
        if not any(full(b) == "cmd.Cmd" for b in c.bases):
            continue
        if any(ast.unparse(b) == c.name for d in classes.values() for b in d.bases):
            raise Refused(c.lineno, "a class based on another one that is based on cmd.Cmd is not supported yet")
        c.bases = [b for b in c.bases if full(b) != "cmd.Cmd"]
        methods = {f.name: f for f in c.body if isinstance(f, ast.FunctionDef)}
        names = set(methods) | {t.id for s in c.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}
        for s in list(c.body):  # do_exit = do_quit
            if isinstance(s, ast.Assign) and isinstance(s.value, ast.Name) and s.value.id in methods:
                for t in s.targets:
                    if isinstance(t, ast.Name):
                        methods[t.id] = methods[s.value.id]
        commands = sorted({n[3:] for n in names if n.startswith("do_")} | {"help"})
        topics = sorted(n[5:] for n in names if n.startswith("help_"))
        doc = lambda n: inspect.cleandoc(ast.get_docstring(methods["do_" + n], False) or "") if "do_" + n in methods else cmd.Cmd.do_help.__doc__
        parts = ""
        for head, xs in (("doc_header", [n for n in commands if n in topics or doc(n)]), ("misc_header", [n for n in topics if n not in commands]), ("undoc_header", [n for n in commands if n not in topics and not doc(n)])):
            if xs:
                out = io.StringIO()
                cmd.Cmd(stdout=out).columnize(xs, 79)
                parts += f"        self.stdout.write('%s\\n' % str(self.{head}))\n        if self.ruler: self.stdout.write('%s\\n' % str(self.ruler * len(self.{head})))\n        self.stdout.write({out.getvalue()!r} + '\\n')\n"
        text = METHODS.replace("        PARTS\n", parts).replace("IDENT", cmd.IDENTCHARS).replace("DOCS", repr({n: doc(n) for n in commands}))
        text = text.replace("SHELL", 'line = "shell " + line[1:]' if "do_shell" in names else "return None, None, line")
        text = text.replace("        TOPICS\n", "".join(f"        if arg == {n!r}: return self.help_{n}()\n" for n in topics))
        given = {f.name: f for f in ast.parse(text).body}
        above = set()

        class Super(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                if isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "super" and n.attr in given:
                    above.add(n.attr)
                    return ast.copy_location(ast.Attribute(ast.copy_location(ast.Name(self.me, ast.Load()), n), f"cmd_{n.attr.strip('_')}_", ast.Load()), n)
                if isinstance(n.value, ast.Attribute) and full(n.value) == "cmd.Cmd":
                    raise Refused(n.lineno, "this use of cmd.Cmd is not supported yet")
                return n
        for f in c.body:
            if isinstance(f, ast.FunctionDef) and f.args.args:
                do = Super()
                do.me = f.args.args[0].arg
                do.visit(f)
        # An own __init__ that never calls the one of cmd.Cmd is as wrong in Python.
        more = []
        for s in ast.parse(ATTRIBUTES).body:
            if s.targets[0].id not in names:
                more.append(placed(s, c))
        for name, f in given.items():
            if name in above:
                g = copy.deepcopy(f)
                g.name = f"cmd_{name.strip('_')}_"
                more.append(placed(g, c))
            if name not in names:
                more.append(placed(f, c))
        c.body += more
        if not any(isinstance(s, ast.Import) and any(a.name == "sys" and not a.asname for a in s.names) for s in module.body):
            module.body.insert(next((i for i, s in enumerate(module.body) if isinstance(s, (ast.Import, ast.ImportFrom)) and getattr(s, "module", "") != "__future__"), 0), placed(ast.parse("import sys").body[0], c))


READER = '''
class DictReader_:
    def __init__(self, rows): self.rows_, self.names_, self.read_, self.line_num = rows, [], False, 0
    def row_(self):
        self.line_num, row = next(self.rows_)
        return row
    @property
    def fieldnames(self):
        if not self.read_:
            self.read_ = True
            try: self.names_ = self.row_()
            except StopIteration: self.names_ = None
        return self.names_
    def __iter__(self): return self
    def __next__(self):
        names = self.fieldnames
        row = self.row_()
        while row == []: row = self.row_()
        if len(row) > len(names): native_stop("a row with more fields than the header is not supported by the experiment here")
        d = {}
        for i, k in enumerate(names): d[k] = row[i] if i < len(row) else None
        return d
'''


STOP = 'if len(row) > len(names): native_stop("a row with more fields than the header is not supported by the experiment here")'


def readers(shims):
    """csv.DictReader(rows) where the program asks for .fieldnames."""
    module, full = shims.module, shims.full
    if not any(isinstance(n, ast.Attribute) and n.attr == "fieldnames" and isinstance(n.ctx, ast.Load) or isinstance(n, ast.keyword) and n.arg in ("restkey", "restval") for n in ast.walk(module)):
        return
    for n in ast.walk(module):
        if isinstance(n, ast.Call) and full(n.func) == "csv.DictReader" and len(n.args) == 1 and all(k.arg in ("delimiter", "skipinitialspace") or k.arg in ("restkey", "restval") and isinstance(k.value, ast.Constant) for k in n.keywords):
            count = sum(isinstance(f, ast.FunctionDef) and f.name.startswith("csv_rows_") for f in module.body) + 1
            made = placed(ast.parse(f"def csv_rows_{count}(xs):\n r = csv.reader(xs)\n for row in r: yield r.line_num, row").body[0], n)
            rest = {k.arg: k.value for k in n.keywords if k.arg in ("restkey", "restval")}
            made.body[0].value.keywords = [k for k in n.keywords if k.arg not in rest]
            module.body.insert(next((i for i, s in enumerate(module.body) if not isinstance(s, (ast.Import, ast.ImportFrom, ast.Expr))), 0), made)
            if isinstance(n.args[0], ast.Call) and full(n.args[0].func) == "io.StringIO":
                n.args[0] = placed(ast.Call(ast.Name("list", ast.Load()), [n.args[0]], []), n)  # nothing else reads it
            inner = placed(ast.Call(ast.Name(made.name, ast.Load()), n.args, []), n)
            n.func, n.args, n.keywords = placed(ast.Name("DictReader_", ast.Load()), n), [inner], []
            text = READER
            if "restkey" in rest:
                text = text.replace(STOP, "extra = row[len(names):]").replace("        return d\n", f"        if extra: d[{rest['restkey'].value!r}] = extra\n        return d\n")
            if "restval" in rest:
                text = text.replace("else None\n", f"else {rest['restval'].value!r}\n")
            shims.add(text, n)
            if not any(isinstance(s, ast.Import) and any(a.name == "csv" and not a.asname for a in s.names) for s in module.body):
                module.body.insert(next((i for i, s in enumerate(module.body) if isinstance(s, (ast.Import, ast.ImportFrom)) and getattr(s, "module", "") != "__future__"), 0), placed(ast.parse("import csv").body[0], n))
