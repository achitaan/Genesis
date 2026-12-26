"""argparse: a parser that is described with constants becomes a class for the result and one function that fills it.

Python's own argparse writes the help and usage texts when the program is compiled.
"""
import argparse
import ast
import copy
import os
from pathlib import Path

from library import placed
from types_ import Refused

SCAN = '''
def args_scan_(argv, options, kinds, places, abbrev, numbers):
    """Sort the words of a command line: what each option and each positional gets, what is left and what is wrong."""
    marks, found = [], {}
    rest = False
    for i, word in enumerate(argv):
        if rest: marks.append("A"); continue
        if word == "--": marks.append("-"); rest = True; continue
        if not word or word[0] != "-" or len(word) == 1 and word not in options: marks.append("A"); continue
        name, sep, given = word.partition("=")
        if word in options: hits = [(word, "", "")]
        elif sep and name in options: hits = [(name, "=", given)]
        elif word[1] == "-": hits = [(o, sep, given) for o in options if abbrev and o.startswith(name)]
        else: hits = [(o, "", "") if o == name else (o, "+", word[2:]) if o == word[:2] else (o, sep, given) for o in options if o == word[:2] or abbrev and o.startswith(name)]
        if not hits:
            digits = word[1:].replace(".", "", 1).replace("_", "")
            if digits.isdigit() and not numbers or " " in word: marks.append("A"); continue
        marks.append("O")
        found[i] = hits
    events, extras, places = [], [], list(places)
    low = {"0": 0, "1": 1, "?": 0, "*": 0, "+": 1, "A...": 1, "...": 0}

    def take_places(start):
        nonlocal places
        end = start
        while end < len(argv) and marks[end] != "O": end += 1
        room = len([m for m in marks[start:end] if m == "A"])
        need, n = 0, 0
        for p in places:
            k = low[kinds[p]] if kinds[p] in low else int(kinds[p])
            if need + k > room: break
            need += k
            n += 1
        for p in places[:n]:
            kind = kinds[p]
            least = low[kind] if kind in low else int(kind)
            free = room - need
            count = least + (free if kind in ("*", "+", "A...", "...") else min(free, 1) if kind == "?" else 0)
            room -= count
            need -= least
            got = []
            if kind in ("A...", "...") :
                got = [x for i, x in enumerate(argv[start:]) if not (i == 0 and marks[start] == "-" and kind == "A...")]
                start = len(argv)
            else:
                while len(got) < count or start < end and marks[start] == "-":
                    if marks[start] == "A": got.append(argv[start])
                    start += 1
            events.append((p, got, ""))
            if start == len(argv) and kind in ("A...", "..."): room = 0
        places = places[n:]
        return start
    at, last = 0, max(found, default=-1)
    while at <= last:
        nxt = at
        while nxt <= last and nxt not in found: nxt += 1
        if at != nxt:
            end = take_places(at)
            if end > at: at = end; continue
        if at not in found:
            extras += argv[at:nxt]
            at = nxt
        hits = found[at]
        if len(hits) > 1: return events, extras, f"ambiguous option: {argv[at]} could match {', '.join([h[0] for h in hits])}"
        if not hits: extras.append(argv[at]); at += 1; continue
        name, sep, given = hits[0]
        at += 1
        while True:
            a = options[name]
            kind = kinds[a]
            if sep:
                if kind == "0" and name[1] != "-" and given:
                    if sep == "=": return events, extras, f"\1{a}\1ignored explicit argument {given!r}"
                    events.append((a, [], name))
                    name = "-" + given[0]
                    if name not in options: extras.append("-" + given); break
                    given = given[1:]
                    if not given: sep = ""
                    elif given[0] == "=": sep, given = "=", given[1:]
                    continue
                if kind == "0" or kind.isdigit() and int(kind) > 1: return events, extras, f"\1{a}\1ignored explicit argument {given!r}"
                events.append((a, [given], name))
                break
            end = at
            while end < len(argv) and (marks[end] == "A" or kind == "..."): end += 1
            count = end - at
            least = low[kind] if kind in low else int(kind)
            if count < least: return events, extras, f"\1{a}\1expected {'one argument' if kind == '1' else 'at least one argument' if kind == '+' else f'{least} argument' + ('s' if least != 1 else '')}"
            if kind not in ("*", "+", "..."): count = min(count, 1 if kind == "?" else least)
            events.append((a, argv[at:at + count], name))
            at += count
            break
    at = take_places(at)
    return events, extras + argv[at:], ""
def args_say_(usage, prog, message):
    print(f"{usage}{prog}: error: {message}", file=sys.stderr)
'''


class Action:
    pass


class Parser:
    def __init__(self, real, call):
        self.fails = getattr(call, "fails", None)
        self.real, self.call, self.actions, self.groups, self.defaults, self.subs = real, call, [], [], {}, {}


MAKES = {"add_subparsers", "add_parser", "add_argument_group", "add_mutually_exclusive_group"}


def blocks(home):
    """The lists of statements of a function or module, without those of functions inside it: a parser may be made in a try."""
    out, todo = [], [home]
    while todo:
        n = todo.pop()
        for part in ("body", "orelse", "finalbody"):
            if isinstance(b := getattr(n, part, None), list):
                out.append(b)
                todo += [s for s in b if not isinstance(s, (ast.FunctionDef, ast.ClassDef))]
        todo += getattr(n, "handlers", [])
    return out


class Unfold:
    """Writes out loops over constants and calls of helpers that describe a parser, so that only plain calls are left."""

    def __init__(self, module, full, value):
        self.module, self.full, self.value, self.count = module, full, value, 0
        self.helpers = {f.name: f for f in module.body if isinstance(f, ast.FunctionDef)}
        self.used = set()

    def run(self):
        makes = lambda s: isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Call) and self.full(s.value.func) == "argparse.ArgumentParser"
        for home in [self.module, *(f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef))]:
            for body in blocks(home):
                if any(makes(s) for s in body):
                    self.parsers, self.local = set(), {}
                    body[:] = self.block(list(body))
                    self.sweep(body)
        self.sweep(self.module.body)

    def sweep(self, body):
        """Take out the helpers that nothing calls any more."""
        while True:
            named = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name)}
            gone = [f for f in body if isinstance(f, ast.FunctionDef) and id(f) in self.used and f.name not in named]
            if not gone:
                return
            for f in gone:
                body.remove(f)

    def about(self, node):
        """Whether a statement has to do with a parser, itself or through a local helper that does."""
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        return bool(names & self.parsers) or any(self.about(self.local[n]) for n in names & self.local.keys())

    def helper(self, f):
        return (self.local.get(f.id) or self.helpers.get(f.id)) if isinstance(f, ast.Name) else None

    def block(self, todo):
        out = []
        while todo:
            s = todo.pop(0)
            if isinstance(s, ast.FunctionDef):
                self.local[s.name] = s
                out.append(s)
                continue
            if isinstance(s, ast.For) and not s.orelse and self.about(s):
                rounds = self.rounds(s)
                if rounds is not None:
                    todo[:0] = [x for names in rounds for x in self.filled(s.body, names)]
                    continue
            if isinstance(s, ast.If) and self.about(s):
                known = self.truth(s.test)
                if known is not None:
                    todo[:0] = s.body if known else s.orelse
                    continue
            call = s.value if isinstance(s, (ast.Assign, ast.AnnAssign, ast.Expr)) else None
            if isinstance(call, ast.Call):
                target = s.targets[0].id if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) else s.target.id if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) else None
                f = call.func
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Call) and self.about(f.value) and (isinstance(f.value.func, ast.Attribute) and f.value.func.attr in MAKES or self.helper(f.value.func)):
                    # commands.add_parser("x").add_argument("y")
                    self.count += 1
                    name = f"parser_{self.count}_"
                    first = ast.copy_location(ast.Assign([ast.copy_location(ast.Name(name, ast.Store()), s)], f.value), s)
                    f.value = ast.copy_location(ast.Name(name, ast.Load()), s)
                    todo[:0] = [first, s]
                    continue
                h = self.helper(f)
                if h is not None and (target or isinstance(s, ast.Expr)) and (self.about(call) or self.about(h)):
                    inside = self.inlined(h, call, target)
                    if inside is not None:
                        self.used.add(id(h))
                        todo[:0] = inside
                        continue
                if target and (self.full(f) == "argparse.ArgumentParser" or isinstance(f, ast.Attribute) and f.attr in MAKES and isinstance(f.value, ast.Name) and f.value.id in self.parsers):
                    self.parsers.add(target)
            out.append(s)
        return out

    def rounds(self, s):
        """What the names of a loop stand for in each round, if that is known here."""
        x = s.iter
        if any(isinstance(n, (ast.Break, ast.Continue, ast.Return)) for b in s.body for n in ast.walk(b)):
            return None
        if isinstance(x, ast.Name):
            made = [t.value for t in self.module.body if isinstance(t, ast.Assign) and len(t.targets) == 1 and isinstance(t.targets[0], ast.Name) and t.targets[0].id == x.id]
            x = made[0] if len(made) == 1 else x
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in ("items", "keys", "values") and not x.args and isinstance(x.func.value, ast.Name):
            made = [t.value for t in self.module.body if isinstance(t, ast.Assign) and len(t.targets) == 1 and isinstance(t.targets[0], ast.Name) and t.targets[0].id == x.func.value.id]
            if len(made) != 1 or not isinstance(made[0], ast.Dict) or None in made[0].keys:
                return None
            d = made[0]
            items = [ast.copy_location(ast.Tuple([k, v], ast.Load()), k) for k, v in zip(d.keys, d.values)] if x.func.attr == "items" else d.keys if x.func.attr == "keys" else d.values
        elif isinstance(x, (ast.Tuple, ast.List)):
            items = x.elts
        elif isinstance(x, ast.Dict) and None not in x.keys:
            items = x.keys
        else:
            return None
        out = []
        for item in items:
            names = {}
            if not self.bind(s.target, item, names):
                return None
            out.append(names)
        return out

    def bind(self, target, item, names):
        if isinstance(target, ast.Name):
            names[target.id] = item
            return not isinstance(item, ast.Starred)
        return isinstance(target, ast.Tuple) and isinstance(item, (ast.Tuple, ast.List)) and len(target.elts) == len(item.elts) and all(self.bind(t, x, names) for t, x in zip(target.elts, item.elts))

    def filled(self, body, names):
        """A copy of statements with names replaced by what they stand for."""
        class Fill(ast.NodeTransformer):
            def visit_Name(self, n):
                if n.id not in names:
                    return n
                if isinstance(names[n.id], str):
                    n.id = names[n.id]
                    return n
                return copy.deepcopy(names[n.id])
        return [Fill().visit(copy.deepcopy(s)) for s in body]

    def truth(self, test):
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            t = self.truth(test.operand)
            return None if t is None else not t
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            try:
                a, b = ast.literal_eval(test.left), ast.literal_eval(test.comparators[0])
            except (ValueError, TypeError):
                return None
            op = test.ops[0]
            return a == b if isinstance(op, (ast.Eq, ast.Is)) else a != b if isinstance(op, (ast.NotEq, ast.IsNot)) else a in b if isinstance(op, ast.In) else a not in b if isinstance(op, ast.NotIn) else None
        return bool(test.value) if isinstance(test, ast.Constant) else None

    def inlined(self, h, call, target):
        """The body of a helper in place of a call, or None if it is more than a list of steps."""
        a = h.args
        if h.decorator_list or a.vararg or a.kwarg or a.posonlyargs or any(isinstance(x, ast.Starred) for x in call.args) or any(k.arg is None for k in call.keywords):
            return None
        body = [s for i, s in enumerate(h.body) if not (i == 0 and isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        end = body.pop() if body and isinstance(body[-1], ast.Return) else None
        if any(isinstance(n, (ast.Return, ast.Yield, ast.Global, ast.Nonlocal)) for s in body for n in ast.walk(s)) or target and (end is None or end.value is None):
            return None
        params = [x.arg for x in a.args + a.kwonlyargs]
        names = dict(zip([x.arg for x in a.args], call.args))
        if len(call.args) > len(a.args):
            return None
        for k in call.keywords:
            if k.arg not in params or k.arg in names:
                return None
            names[k.arg] = k.value
        for x, d in [*zip(a.args[len(a.args) - len(a.defaults):], a.defaults), *((x, d) for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None)]:
            names.setdefault(x.arg, d)
        simple = lambda x: isinstance(x, (ast.Name, ast.Constant, ast.Attribute, ast.Lambda)) or isinstance(x, (ast.Tuple, ast.List)) and all(map(simple, x.elts)) or isinstance(x, ast.JoinedStr)
        if set(names) != set(params) or not all(map(simple, names.values())):
            return None
        stores = {n.id for s in body for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {s.name for s in body if isinstance(s, ast.FunctionDef)}
        if stores & set(params):
            return None
        self.count += 1
        own = {n: f"{n}_{self.count}_" for n in stores}
        if end is not None and isinstance(end.value, ast.Name) and end.value.id in own and target:
            own[end.value.id] = target
            out = self.filled(body, names | own)
        else:
            out = self.filled(body, names | own)
            if target:
                out.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(target, ast.Store()), call)], self.filled([end], names | own)[0].value), call))
        for s in out:
            if isinstance(s, ast.FunctionDef) and s.name in own:
                s.name = own[s.name]
        return out


def own_parsers(module, full):
    """class Parser(argparse.ArgumentParser) with an error() of its own: the class becomes the function error()."""
    for c in list(module.body):
        if not isinstance(c, ast.ClassDef) or len(c.bases) != 1 or full(c.bases[0]) != "argparse.ArgumentParser" or c.keywords or c.decorator_list:
            continue
        body = [s for s in c.body if not isinstance(s, ast.Pass) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        refuse = lambda n: Refused(n.lineno, "in a class based on ArgumentParser only error(self, message) that ends the program or raises an exception is supported yet")
        f = body[0] if body else None
        if len(body) > 1 or f and not (isinstance(f, ast.FunctionDef) and f.name == "error" and len(f.args.args) == 2 and not f.decorator_list and not f.args.defaults):
            raise refuse(body[-1])
        if f:
            me, message = (a.arg for a in f.args.args)
            own = lambda n, name: isinstance(n, ast.Attribute) and n.attr == name and isinstance(n.value, ast.Name) and n.value.id == me
            code = lambda text, at: placed(ast.parse(text, mode="eval").body, at)

            class Own(ast.NodeTransformer):
                def visit_Call(self, n):
                    self.generic_visit(n)
                    if own(n.func, "print_usage") and len(n.args) <= 1:
                        new = code("print(usage_, end='')", n)
                        new.keywords += [ast.copy_location(ast.keyword("file", a), a) for a in n.args]
                        return new
                    if own(n.func, "format_usage") and not n.args:
                        return code("usage_", n)
                    if own(n.func, "exit") and len(n.args) <= 2 and not n.keywords:
                        new = code("args_exit_(0, '')", n)
                        new.args[:len(n.args)] = n.args
                        return new
                    if isinstance(n.func, ast.Attribute) and n.func.attr == "error" and ast.unparse(n.func.value) in ("super()", f"super({c.name}, {me})") and len(n.args) == 1:
                        new = code("args_error_(usage_, prog_, 0)", n)
                        new.args[2] = n.args[0]
                        return new
                    return n

                def visit_Attribute(self, n):
                    self.generic_visit(n)
                    return code("prog_", n) if own(n, "prog") else n
            f = Own().visit(f)
            last = f.body[-1]
            ends = isinstance(last, ast.Raise) or isinstance(last, ast.Expr) and isinstance(last.value, ast.Call) and ast.unparse(last.value.func) in ("args_exit_", "args_error_", "sys.exit")
            if not ends or any(isinstance(n, ast.Name) and n.id == me for n in ast.walk(f)) or any(isinstance(n, ast.Return) for n in ast.walk(f)):
                raise refuse(f)
            f.name = f"args_error_{c.name}_"
            f.args = placed(ast.parse(f"def f(usage_, prog_, {message}): pass").body[0].args, f)
            f.returns = None
        module.body[module.body.index(c):module.body.index(c) + 1] = [f] if f else []
        for n in ast.walk(module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == c.name:
                n.func, n.fails = copy.deepcopy(c.bases[0]), f and f.name
        for n in ast.walk(module):
            for part in ("annotation", "returns"):
                if isinstance(x := getattr(n, part, None), ast.Name) and x.id == c.name:
                    setattr(n, part, copy.deepcopy(c.bases[0]))


def arguments(shims, path):
    module, full = shims.module, shims.full
    if not any((full(n) or "").startswith("argparse.") for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute))):
        return
    own_parsers(module, full)
    stores = [n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
    consts = {s.targets[0].id: s.value for s in module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stores.count(s.targets[0].id) == 1}
    doc = ast.get_docstring(module, clean=False)
    refuse = lambda n, why="this use of argparse is not supported yet": Refused(n.lineno, why)
    unknown = object()
    out, done, late = [], [], {}

    def value(x):
        """The value of a constant expression."""
        if isinstance(x, ast.Name):
            return doc if x.id == "__doc__" else value(consts[x.id]) if x.id in consts else unknown
        if isinstance(x, ast.Attribute) and (full(x) or "").startswith("argparse."):
            return getattr(argparse, x.attr)
        if isinstance(x, (ast.List, ast.Tuple, ast.Set)):
            xs = [value(y) for y in x.elts]
            return unknown if unknown in xs else (list if isinstance(x, ast.List) else tuple if isinstance(x, ast.Tuple) else set)(xs)
        if isinstance(x, ast.Dict) and None not in x.keys:
            ks, vs = [value(k) for k in x.keys], [value(v) for v in x.values]
            return unknown if unknown in ks else dict(zip(ks, vs))
        if isinstance(x, ast.JoinedStr):
            xs = [y.value if isinstance(y, ast.Constant) else value(y.value) if y.format_spec is None and y.conversion == -1 else unknown for y in x.values]
            return unknown if unknown in xs else "".join(map(str, xs))
        if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
            a, b = value(x.left), value(x.right)
            return a + b if type(a) is type(b) and isinstance(a, (str, int, list)) else unknown
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("sorted", "list", "tuple", "range") and not x.keywords:
            xs = [value(a) for a in x.args]
            return unknown if unknown in xs else {"sorted": sorted, "list": list, "tuple": tuple, "range": range}[x.func.id](*xs)
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in ("keys", "strip") and not x.args:
            v = value(x.func.value)
            return list(v) if isinstance(v, dict) and x.func.attr == "keys" else v.strip() if isinstance(v, str) and x.func.attr == "strip" else unknown
        try:
            return ast.literal_eval(x)
        except (ValueError, TypeError):
            return unknown

    def known(kws, at, leave=()):
        got = {}
        for k in kws:
            if k.arg is None:
                raise refuse(at)
            v = value(k.value)
            if v is unknown and k.arg not in leave:
                raise refuse(at, f"{k.arg} of this argparse call is not a constant, which is not supported yet")
            got[k.arg] = v
        return got

    def literal(v, at):
        return placed(ast.parse(repr(v), mode="eval").body, at)

    def named(t):
        """The name of the function that a global name stands for: NUMBER = int, or CODE = matching(PATTERN)."""
        made = consts.get(t.id) if isinstance(t, ast.Name) else None
        if isinstance(made, ast.Name):
            return named(made) or made.id
        f = next((f for f in module.body if isinstance(made, ast.Call) and isinstance(f, ast.FunctionDef) and isinstance(made.func, ast.Name) and f.name == made.func.id), None)
        last = f.body[-1] if f is not None else None
        return None if not isinstance(last, ast.Return) else "<lambda>" if isinstance(last.value, ast.Lambda) else last.value.id if isinstance(last.value, ast.Name) else None

    def add(parser, group, call):
        names = [value(a) for a in call.args]
        if any(not isinstance(n, str) for n in names):
            raise refuse(call)
        kws = {k.arg: k.value for k in call.keywords}
        kw = known(call.keywords, call, ("type", "default", "const"))
        a = Action()
        a.kind = kw.get("action", "store")
        if a.kind is argparse.BooleanOptionalAction:
            a.kind = "yesno"
        if a.kind not in ("store", "store_true", "store_false", "store_const", "append", "append_const", "extend", "count", "version", "help", "yesno") or isinstance(kw.get("choices"), range) and len(kw["choices"]) > 200:
            raise refuse(call, "this action of argparse is not supported yet")
        a.type, a.at = kws.get("type"), call
        if a.type is not None:
            text = ast.unparse(a.type)
            name = "<lambda>" if isinstance(a.type, ast.Lambda) else named(a.type) or text.split(".")[-1]
            kw["type"] = type("type", (), {"__call__": lambda self, x: x})()
            kw["type"].__name__ = name
            a.shown = name
        default = kws.get("default")
        for k in ("default", "const"):
            if kw.get(k) is unknown:
                kw[k] = f"<{ast.unparse(kws[k])}>"
        try:
            a.real = group.add_argument(*names, **kw)
        except (ValueError, TypeError) as err:
            raise refuse(call, f"argparse does not accept this: {err}")
        a.default = default if default is not None else literal(a.real.default, call) if isinstance(a.real.default, (bool, int, type(None))) else None
        if isinstance(default, ast.Constant) and isinstance(default.value, str) and a.type is not None:
            a.default = placed(ast.Call(copy.deepcopy(a.type), [copy.deepcopy(default)], []), call)
        if (full(default) if isinstance(default, (ast.Name, ast.Attribute)) else None) == "argparse.SUPPRESS" and a.kind not in ("help", "version"):
            raise refuse(call, "argparse.SUPPRESS as a default is not supported yet")
        a.const = kws.get("const") if "const" in kws else literal(None, call)
        a.choices = kws.get("choices")
        a.version = kw.get("version")
        parser.actions.append(a)

    def scope(body, home):
        """One list of statements: takes out what describes parsers and writes parse_args as a call."""
        parsers, groups, subs = {}, {}, {}
        keep = []

        def parents(call):
            """The parsers in parents=[...], which only lend their options."""
            for k in [k for k in call.keywords if k.arg == "parents"]:
                if not isinstance(k.value, (ast.List, ast.Tuple)) or not all(isinstance(x, ast.Name) and x.id in parsers for x in k.value.elts):
                    raise refuse(call, "parents of this argparse call are not parsers made beside it, which is not supported yet")
                call.keywords.remove(k)
                return [parsers[x.id] for x in k.value.elts]
            return []

        def inherit(p, those):
            for q in those:
                q.lends = True
                mine = {id(a): copy.copy(a) for a in q.actions}
                p.actions += mine.values()
                p.groups += [(required, [mine[id(a)] for a in those]) for required, those in q.groups]
                p.defaults |= q.defaults
        for s in body:
            call = s.value if isinstance(s, (ast.Assign, ast.AnnAssign, ast.Expr)) else None
            target = s.targets[0].id if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) else s.target.id if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) else None
            if not isinstance(call, ast.Call):
                keep.append(s)
                continue
            f = call.func
            on = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else None
            if full(f) == "argparse.ArgumentParser" and target:
                lent = parents(call)
                kw = known(call.keywords, call)
                if call.args or set(kw) - {"prog", "description", "epilog", "usage", "formatter_class", "add_help", "allow_abbrev"}:
                    raise refuse(call, "these options of ArgumentParser are not supported yet")
                kw.setdefault("prog", Path(path).name)
                p = parsers[target] = Parser(argparse.ArgumentParser(**kw, parents=[q.real for q in lent]), call)
                p.abbrev = kw.get("allow_abbrev", True)
                if kw.get("add_help", True):
                    a = Action()
                    a.kind, a.real, a.at = "help", p.real._actions[0], call
                    p.actions.append(a)
                inherit(p, lent)
                p.name = target
                continue
            if on in parsers and f.attr == "add_argument":
                add(parsers[on], parsers[on].real, call)
                continue
            if on in groups and f.attr == "add_argument":
                p, g, mine = groups[on]
                add(p, g, call)
                if mine is not None:
                    mine[1].append(p.actions[-1])
                continue
            if on in parsers and target and f.attr == "add_argument_group":
                groups[target] = parsers[on], parsers[on].real.add_argument_group(*[value(a) for a in call.args], **known(call.keywords, call)), None
                continue
            if on in parsers and target and f.attr == "add_mutually_exclusive_group":
                kw = known(call.keywords, call)
                mine = (kw.get("required", False), [])
                parsers[on].groups.append(mine)
                groups[target] = parsers[on], parsers[on].real.add_mutually_exclusive_group(**kw), mine
                continue
            if on in parsers and target and f.attr == "add_subparsers":
                p, a = parsers[on], Action()
                kw = known(call.keywords, call)
                a.kind, a.real, a.at, a.default = "sub", p.real.add_subparsers(**kw), call, literal(None, call) if "dest" in kw else None
                p.actions.append(a)
                p.sub = a
                subs[target] = p
                continue
            if on in subs and f.attr == "add_parser":
                p = subs[on]
                lent = parents(call)
                kw = known(call.keywords, call)
                q = Parser(p.sub.real.add_parser(value(call.args[0]), **kw, parents=[q.real for q in lent]), call)
                q.abbrev, q.name = kw.get("allow_abbrev", True), target
                if kw.get("add_help", True):
                    a = Action()
                    a.kind, a.real, a.at = "help", q.real._actions[0], call
                    q.actions.append(a)
                inherit(q, lent)
                p.subs[value(call.args[0])] = q
                for x in kw.get("aliases", ()):
                    p.subs[x] = q
                if target:
                    parsers[target] = q
                    groups = {k: g for k, g in groups.items() if k != target}
                continue
            if on in parsers and f.attr == "set_defaults" and not call.args:
                parsers[on].defaults |= {k.arg: k.value for k in call.keywords}
                continue
            keep.append(s)
        body[:] = keep or [placed(ast.Pass(), body[0])]
        for p in parsers.values():
            if any(q is p for r in parsers.values() for q in r.subs.values()):
                continue
            if getattr(p, "lends", False) and not any(isinstance(n, ast.Name) and n.id == p.name for n in ast.walk(home)):
                continue
            for q in [p, *p.subs.values()]:
                if hasattr(q, "sub") and q.sub is not None and not q.subs:
                    raise refuse(q.sub.at, "the subcommands of this parser are added in a way that is not supported yet")
            finish(p, home)

    def last_name(x):
        return x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else x.arg if isinstance(x, ast.arg) else None

    def results(p):
        """The names of all variables, parameters and attributes that may hold what parse_args returns."""
        functions = [f for f in ast.walk(module) if isinstance(f, ast.FunctionDef)]
        found, makers = set(), set()

        def holds(x):
            return isinstance(x, ast.Call) and (isinstance(x.func, ast.Attribute) and x.func.attr == "parse_args" or last_name(x.func) in makers) or last_name(x) in found
        while True:
            before = len(found) + len(makers)
            makers |= {f.name for f in functions if any(isinstance(r, ast.Return) and r.value is not None and any(holds(x) for x in ast.walk(r.value)) for r in ast.walk(f))}
            for n in ast.walk(module):
                if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value is not None and any(holds(x) for x in ast.walk(n.value) if not isinstance(x, ast.Attribute) or x is n.value) and holds(n.value):
                    found |= {last_name(t) for t in (n.targets if isinstance(n, ast.Assign) else [n.target])}
                if isinstance(n, ast.Call) and any(holds(x) for x in [*n.args, *(k.value for k in n.keywords)]):
                    called = [f for f in functions if f.name == last_name(n.func)] or functions
                    for f in called:
                        params = [x.arg for x in f.args.args if x.arg not in ("self", "cls")]
                        found |= {params[i] for i, x in enumerate(n.args) if holds(x) and i < len(params)} | {k.arg for k in n.keywords if holds(k.value)}
            found.discard(None)
            if len(found) + len(makers) == before:
                return found

    def finish(p, home):
        k = len(done) + 1
        done.append(p)
        text = lambda x: ast.unparse(x)
        fields, reprs = {}, []

        none = lambda x: x is None or isinstance(x, ast.Constant) and x.value is None

        def gather(q):
            """Each name in the result, and whether it can be None."""
            for a in q.actions:
                if a.kind not in ("help", "version") and a.real.dest != argparse.SUPPRESS:
                    empty = a.real.nargs in ("?",) and none(a.const if a.real.option_strings else a.default) or a.kind == "store_const" and none(a.const)
                    fields[a.real.dest] = fields.get(a.real.dest, False) or empty or not a.real.required and none(a.default) and a.real.nargs != "*" or not a.real.required and none(a.default) and bool(a.real.option_strings)
            for d, v in q.defaults.items():
                fields[d] = fields.get(d, False) or none(v)
            for r in q.subs.values():
                gather(r)
        gather(p)
        def write(q, top):
            """The function that fills the result for parser q."""
            n = len(out)
            out.append(None)
            old = os.environ.get("COLUMNS")
            os.environ["COLUMNS"] = "80"
            try:
                usage, full_help = q.real.format_usage(), q.real.format_help()
            finally:
                if old is None:
                    del os.environ["COLUMNS"]
                else:
                    os.environ["COLUMNS"] = old
            prog = q.real.prog
            say = lambda message: f"{p.fails or 'args_say_'}({usage!r}, {prog!r}, {message}); raise SystemExit(2)"
            options, kinds, places = {}, [], []
            lines, first, before = [], [], []
            for i, a in enumerate(q.actions):
                r = a.real
                a.name = argparse._get_action_name(r) or ""
                for o in r.option_strings:
                    options[o] = i
                kinds.append("A..." if a.kind == "sub" else "1" if r.nargs is None else "..." if r.nargs == argparse.REMAINDER else str(r.nargs))
                if not r.option_strings:
                    places.append(i)
                field = f"ns.{r.dest}"
                if a.kind in ("help", "version"):
                    shown = full_help if a.kind == "help" else (a.version or q.real.version if a.kind == "version" else "") % {"prog": prog} + "\n"
                    lines.append(f"        if i == {i}: print({shown!r}, end=''); raise SystemExit(0)".replace("\\\\\\\n", "\\\n"))
                    continue
                if a.default is not None and not (none(a.default) and not fields.get(r.dest, True)):
                    first.append(f"    {field} = {text(a.default)}")
                if a.kind == "sub":
                    lines.append(f"        if i == {i}:")
                    if r.dest != argparse.SUPPRESS:
                        lines.append(f"            {field} = got[0]")
                    for j, (word, sub) in enumerate(q.subs.items()):
                        if not hasattr(sub, "number"):
                            sub.number = write(sub, False)
                        lines.append(f"            {'el' if j else ''}if got[0] == {word!r}: args_parse_{sub.number}_(ns, got[1:])")
                    choices = ", ".join(repr(w) for w in q.subs)
                    lines.append("            else: " + say(f"f\"argument {a.name}: invalid choice: {{got[0]!r}} (choose from {choices})\""))
                    continue
                if a.kind in ("store", "append", "extend"):
                    body = [f"def args_value_{n}_{i}_(x):"]
                    if a.type is None or text(a.type) == "str":
                        body.append("    v = x")
                    else:
                        body += [f"    try: v = {'(' + text(a.type) + ')' if isinstance(a.type, ast.Lambda) else text(a.type)}(x)"]
                        if any((full(m) or "") == "argparse.ArgumentTypeError" for m in ast.walk(module) if isinstance(m, (ast.Name, ast.Attribute))):
                            body.append("    except ArgumentTypeError_ as err: " + say(f"'argument {a.name}: ' + str(err)"))
                        body.append("    except (TypeError, ValueError): " + say(f"f\"argument {a.name}: invalid {a.shown} value: {{x!r}}\""))
                    if a.choices is not None:
                        shown = ", ".join(repr(str(c)) for c in a.real.choices)
                        body.append(f"    if v not in {text(a.choices)}: " + say(f"f\"argument {a.name}: invalid choice: {{str(v)!r}} (choose from \" + {shown!r} + ')'"))
                    body.append("    return v")
                    before.append("\n".join(body))
                    one = f"args_value_{n}_{i}_"
                if a.kind in ("store", "append", "extend"):
                    many = f"[{one}(x) for x in got]"
                    if r.nargs is None:
                        v = f"{one}(got[0])"
                    elif r.nargs == "?":
                        v = f"{one}(got[0]) if got else {text(a.const) if r.option_strings else text(a.default) if a.default is not None else None}"
                    elif r.nargs == "*" and not r.option_strings and not (a.default is None or isinstance(a.default, ast.Constant) and a.default.value is None):
                        v = f"{many} if got else {text(a.default)}"
                    else:
                        v = many
                    if a.kind != "store":
                        v = f"[*({field} or []), " + ("*" if a.kind == "extend" else "") + f"({v})]"
                elif a.kind == "store_true":
                    v = "True"
                elif a.kind == "store_false":
                    v = "False"
                elif a.kind == "store_const":
                    v = text(a.const)
                elif a.kind == "append_const":
                    v = f"[*({field} or []), {text(a.const)}]"
                elif a.kind == "count":
                    v = f"({field} or 0) + 1"
                else:
                    v = "not name.startswith('--no-')"
                lines.append(f"        if i == {i}: {field} = {v}")
            for d, v in q.defaults.items():
                first.append(f"    ns.{d} = {text(v)}")
            code = [*before, f"def args_parse_{n}_(ns, argv):", *first]
            numbers = any(o[:1] == "-" and o[1:2].isdigit() for o in options)
            code.append(f"    events, extras, wrong = args_scan_(argv, {options!r}, {kinds!r}, {places!r}, {q.abbrev!r}, {numbers!r})")
            code += ["    seen = set()", "    for i, got, name in events:"]
            for required, mine in q.groups:
                ids = {q.actions.index(a): a.name for a in mine}
                code += [f"        if i in {set(ids)!r} and (name or got):", f"            for j, other in {ids!r}.items():", "                if j != i and j in seen: " + say(f"f\"argument {{ {ids!r}[i] }}: not allowed with argument {{other}}\"")]
            code += ["        if name or got: seen.add(i)", *lines, "    if wrong:"]
            names = [a.name for a in q.actions]
            code += ["        if wrong[0] == '\1': wrong = f\"argument {" + repr(names) + "[int(wrong.split('\1')[1])]}: \" + wrong.split('\1')[2]", "        " + say("wrong")]
            must = [(i, a.name) for i, a in enumerate(q.actions) if a.real.required and not (not a.real.option_strings and a.kind != "sub" and a.real.nargs in ("*", "?"))]
            if must:
                code += [f"    missing = [n for i, n in {must!r} if i not in seen]", "    if missing: " + say("'the following arguments are required: ' + ', '.join(missing)")]
            for required, mine in q.groups:
                if required:
                    code.append(f"    if not seen & {set(q.actions.index(a) for a in mine)!r}: " + say(repr("one of the arguments " + " ".join(a.name for a in mine) + " is required")))
            if top:
                code.append("    extras += ns.extras_")
                code.append("    if extras: " + say("'unrecognized arguments: ' + ' '.join(extras)"))
            else:
                code.append("    ns.extras_ += extras")
            code.append("    return ns")
            out[n] = "\n".join(code)
            q.number, q.usage, q.help = n, usage, full_help
            return n
        write(p, True)
        simple = not p.subs
        if not simple and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("vars", "hasattr", "getattr") and n.args and last_name(n.args[0]) in results(p) and not (len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and n.args[1].value not in fields) for n in ast.walk(module)):
            raise refuse(p.call, "hasattr, getattr or vars next to subcommands of argparse are not supported yet")
        dests = [a.real.dest for a in p.actions if a.kind not in ("help", "version", "sub")] + list(p.defaults)
        p.cls = f"Namespace_{k}_"
        shown = ", ".join(f"{d}={{self.{d}!r}}" for d in dict.fromkeys(dests))
        prints = simple
        late[p.cls] = [d for d, empty in fields.items() if not empty]
        module.option_fields = getattr(module, "option_fields", {}) | {p.cls: tuple(fields)}
        out.append(f"class {p.cls}:\n    def __init__(self):\n        self.extras_ = [''][1:]" + "".join(f"\n        self.{d} = None" for d, empty in fields.items() if empty) + (f"\n    def __repr__(self): return f'Namespace({shown})'" if prints else ""))

        class Use(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                f = n.func
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == p.name:
                    give = lambda t: placed(ast.parse(t, mode="eval").body, n)
                    if f.attr == "parse_args" and len(n.args) + len(n.keywords) <= 1:
                        x = n.args[0] if n.args else n.keywords[0].value if n.keywords else None
                        c = give(f"args_parse_{p.number}_({p.cls}(), sys.argv[1:])")
                        if x is not None:
                            c.args[1] = placed(ast.parse("X if X is not None else sys.argv[1:]", mode="eval").body, n) if isinstance(x, ast.Name) else x
                            if isinstance(x, ast.Name):
                                for m in ast.walk(c.args[1]):
                                    if isinstance(m, ast.Name) and m.id == "X":
                                        m.id = x.id
                        return c
                    if f.attr == "error" and len(n.args) == 1:
                        c = give(f"{p.fails or 'args_error_'}({p.usage!r}, {p.real.prog!r}, X)")
                        c.args[2] = n.args[0]
                        return c
                    if f.attr in ("print_help", "print_usage") and not n.args and not n.keywords:
                        return give(f"print({(p.help if f.attr == 'print_help' else p.usage)!r}, end='')")
                    if f.attr in ("format_help", "format_usage"):
                        return give(repr(p.help if f.attr == "format_help" else p.usage))
                    raise refuse(n, f"{f.attr} of an ArgumentParser is not supported yet")
                return n
        Use().visit(home)

    def split(home):
        """def build_parser(): ... return parser: the parser is described where it is used."""
        makers = {}
        for f in home.body:
            if isinstance(f, ast.FunctionDef) and not ast.unparse(f.args) and isinstance(f.body[-1], ast.Return) and isinstance(f.body[-1].value, ast.Name) and any(isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Call) and full(s.value.func) == "argparse.ArgumentParser" for s in f.body):
                makers[f.name] = f
            elif isinstance(f, ast.FunctionDef) and not ast.unparse(f.args) and isinstance(f.body[-1], ast.Return) and isinstance(f.body[-1].value, ast.Call) and isinstance(f.body[-1].value.func, ast.Attribute) and f.body[-1].value.func.attr == "parse_args":
                pass
        for f in ast.walk(home):
            body = getattr(f, "body", None)
            for s in list(body) if isinstance(body, list) and f not in makers.values() else ():
                call = s.value if isinstance(s, (ast.Assign, ast.Expr, ast.Return, ast.AnnAssign)) else None
                inner = [c for c in ast.walk(call) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in makers] if call is not None else []
                if len(inner) == 1:
                    g = makers[inner[0].func.id]
                    copied = copy.deepcopy(g.body[:-1])
                    name = g.body[-1].value.id
                    if isinstance(s, ast.Assign) and s.value is inner[0]:
                        new = s.targets[0].id
                        for m in [m for x in copied for m in ast.walk(x)]:
                            if isinstance(m, ast.Name) and m.id == name:
                                m.id = new
                        body[body.index(s):body.index(s) + 1] = copied
                    else:
                        inner[0].__class__, inner[0]._fields, inner[0].id, inner[0].ctx = ast.Name, ast.Name._fields, name, ast.Load()
                        i = body.index(s)
                        body[i:i] = copied
        home.body = [f for f in home.body if f not in makers.values()]
    split(module)
    Unfold(module, full, value).run()
    for home in [module, *(f for f in ast.walk(module) if isinstance(f, ast.FunctionDef))]:
        for body in blocks(home):
            if any(isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Call) and full(s.value.func) == "argparse.ArgumentParser" for s in body):
                scope(body, home)
    if not done:
        raise Refused(1, "this use of argparse is not supported yet")
    errors = [n for n in ast.walk(module) if isinstance(n, (ast.Name, ast.Attribute)) and full(n) == "argparse.ArgumentTypeError"]
    for n in ast.walk(module):
        for a in ast.walk(n) if isinstance(n, (ast.arg, ast.FunctionDef)) else ():
            if isinstance(a, ast.arg) and a.annotation is not None and "Namespace" in ast.unparse(a.annotation) or isinstance(a, ast.FunctionDef) and a.returns is not None and "Namespace" in ast.unparse(a.returns):
                if isinstance(a, ast.arg):
                    a.annotation = None
                else:
                    a.returns = None
    for n in errors:
        n.__class__, n._fields, n.id = ast.Name, ast.Name._fields, "ArgumentTypeError_"
    source = "import sys\n" + ("class ArgumentTypeError_(Exception): pass\n" if errors else "") + SCAN + "def args_error_(usage, prog, message):\n    args_say_(usage, prog, message)\n    raise SystemExit(2)\n" + ("def args_exit_(status, message):\n    if message: sys.stderr.write(message)\n    raise SystemExit(status)\n" if any(isinstance(n, ast.Name) and n.id == "args_exit_" for n in ast.walk(module)) else "") + "\n".join(out)
    for s in list(ast.walk(module)):
        for part in ("body", "orelse", "finalbody"):
            if isinstance(getattr(s, part, None), list):
                for x in [x for x in getattr(s, part) if isinstance(x, ast.Import)]:
                    x.names = [a for a in x.names if a.name != "argparse"]
                    if not x.names:
                        getattr(s, part).remove(x)
                for x in [x for x in getattr(s, part) if isinstance(x, ast.ImportFrom) and x.module == "argparse"]:
                    getattr(s, part).remove(x)
    shims.mods["sys"] = "sys"
    at = next((i for i, s in enumerate(module.body) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
    here = module.body[at]
    new = [placed(s, here) for s in ast.parse(source).body]
    for c in new:
        if isinstance(c, ast.ClassDef) and c.name in late:
            c.args_late = late[c.name]
    module.body[at:at] = new
