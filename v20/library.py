"""Library classes written in Python, and classes based on dict or list. Runs first, on the program as it was written."""
import ast
import builtins
import copy

import addresses
import chance
import urls
from types_ import Refused, place

GRAPHLIB = '''
class CycleError(ValueError):
    def __init__(self, message, cycle):
        super().__init__(message, cycle)


class _NodeInfo:
    def __init__(self, node):
        self.node = node
        self.npredecessors = 0
        self.successors = []


class TopologicalSorter:
    def __init__(self, graph=None):
        self._node2info = {}
        self._ready_nodes = []
        self._prepared = False
        self._npassedout = 0
        self._nfinished = 0
        if graph is not None:
            for node, predecessors in graph.items():
                self._link(node, list(predecessors))

    def _info(self, node):
        found = self._node2info.get(node)
        if found is None:
            found = _NodeInfo(node)
            self._node2info[node] = found
        return found

    def _link(self, node, predecessors):
        if self._prepared:
            raise ValueError("Nodes cannot be added after a call to prepare()")
        self._info(node).npredecessors += len(predecessors)
        for p in predecessors:
            self._info(p).successors.append(node)

    def add(self, node, *predecessors):
        self._link(node, list(predecessors))

    def prepare(self):
        if self._prepared:
            raise ValueError("cannot prepare() more than once")
        self._prepared = True
        self._ready_nodes = [i.node for i in self._node2info.values() if i.npredecessors == 0]
        cycle = self._find_cycle()
        if cycle:
            raise CycleError("nodes are in a cycle", cycle)

    def _check(self):
        if not self._prepared:
            raise ValueError("prepare() must be called first")

    def get_ready(self):
        self._check()
        result = tuple(self._ready_nodes)
        for node in result:
            self._node2info[node].npredecessors = -1
        self._ready_nodes.clear()
        self._npassedout += len(result)
        return result

    def is_active(self):
        self._check()
        return self._nfinished < self._npassedout or bool(self._ready_nodes)

    def __bool__(self):
        return self.is_active()

    def _finish(self, nodes):
        self._check()
        for node in nodes:
            info = self._node2info.get(node)
            if info is None:
                raise ValueError(f"node {node!r} was not added using add()")
            if info.npredecessors >= 0:
                raise ValueError(f"node {node!r} was not passed out (still not ready)")
            if info.npredecessors == -2:
                raise ValueError(f"node {node!r} was already marked done")
            info.npredecessors = -2
            for successor in info.successors:
                other = self._node2info[successor]
                other.npredecessors -= 1
                if other.npredecessors == 0:
                    self._ready_nodes.append(successor)
            self._nfinished += 1

    def done(self, *nodes):
        self._finish(list(nodes))

    def _find_cycle(self):
        stack = []
        places = []
        seen = set()
        position = {}
        for first in self._node2info:
            if first in seen:
                continue
            node = first
            while True:
                if node in seen:
                    if node in position:
                        return stack[position[node]:] + [node]
                else:
                    seen.add(node)
                    places.append(0)
                    position[node] = len(stack)
                    stack.append(node)
                moved = False
                while stack:
                    after = self._node2info[stack[-1]].successors
                    if places[-1] < len(after):
                        node = after[places[-1]]
                        places[-1] += 1
                        moved = True
                        break
                    del position[stack.pop()]
                    places.pop()
                if not moved:
                    break
        return []

    def static_order(self):
        self.prepare()
        while self.is_active():
            group = self.get_ready()
            for node in group:
                yield node
            self._finish(list(group))
'''

CHAINMAP = '''
class ChainMap:
    def __init__(self, *maps):
        self.maps = list(maps) or [{}]

    def __getitem__(self, key):
        for m in self.maps:
            if key in m:
                return m[key]
        raise KeyError(key)

    def get(self, key, default=None):
        for m in self.maps:
            if key in m:
                return m[key]
        return default

    def _merged(self):
        out = {}
        for m in reversed(self.maps):
            for k, v in m.items():
                out[k] = v
        return out

    def __len__(self):
        return len(self._merged())

    def __iter__(self):
        for k in list(self._merged()):
            yield k

    def __contains__(self, key):
        return any(key in m for m in self.maps)

    def __bool__(self):
        return any(len(m) > 0 for m in self.maps)

    def keys(self):
        return list(self._merged())

    def values(self):
        return list(self._merged().values())

    def items(self):
        return list(self._merged().items())

    def __repr__(self):
        return "ChainMap(" + ", ".join(repr(m) for m in self.maps) + ")"

    def new_child(self, m=None):
        return ChainMap({} if m is None else m, *self.maps)

    @property
    def parents(self):
        return ChainMap(*self.maps[1:])

    def __setitem__(self, key, value):
        self.maps[0][key] = value

    def __delitem__(self, key):
        if key not in self.maps[0]:
            raise KeyError(f"Key not found in the first mapping: {key!r}")
        del self.maps[0][key]

    def pop(self, key):
        if key not in self.maps[0]:
            raise KeyError(f"Key not found in the first mapping: {key!r}")
        return self.maps[0].pop(key)

    def clear(self):
        self.maps[0].clear()
'''

QUEUE = '''
class Empty(Exception):
    pass


class Full(Exception):
    pass


class Queue:
    def __init__(self, maxsize=0):
        self.maxsize = maxsize
        self._held = []
        self._at = 0

    def put(self, item):
        if self.maxsize > 0 and self.qsize() >= self.maxsize:
            raise Full
        self._held.append(item)

    def put_nowait(self, item):
        self.put(item)

    def get(self):
        if self._at == len(self._held):
            raise Empty
        item = self._held[self._at]
        self._at += 1
        if self._at > 64 and self._at * 2 > len(self._held):
            self._held = self._held[self._at:]
            self._at = 0
        return item

    def get_nowait(self):
        return self.get()

    def qsize(self):
        return len(self._held) - self._at

    def empty(self):
        return self.qsize() == 0

    def full(self):
        return self.maxsize > 0 and self.qsize() >= self.maxsize

    def task_done(self):
        pass


class LifoQueue(Queue):
    def get(self):
        if not self._held:
            raise Empty
        return self._held.pop()


class PriorityQueue(Queue):
    def put(self, item):
        if self.maxsize > 0 and self.qsize() >= self.maxsize:
            raise Full
        heapq.heappush(self._held, item)

    def get(self):
        if not self._held:
            raise Empty
        return heapq.heappop(self._held)
'''

# module: its source, and the classes a program may use from it.
MODULES = {"graphlib": (GRAPHLIB, {"TopologicalSorter", "CycleError"}), "collections": (CHAINMAP, {"ChainMap"}), "queue": (QUEUE, {"Queue", "LifoQueue", "PriorityQueue", "SimpleQueue", "Empty", "Full"}), "ipaddress": (addresses.source, addresses.PUBLIC), "urllib.parse": (urls.source, urls.PUBLIC), "random": (chance.source, chance.PUBLIC)}

DICT = '''
def __init__(self, data=None):
    self.DATA = {}
    if data is not None:
        self.DATA.update(data)
def __getitem__(self, key):
    return self.DATA[key]
def __setitem__(self, key, value):
    self.DATA[key] = value
def __delitem__(self, key):
    del self.DATA[key]
def __contains__(self, key):
    return key in self.DATA
def __len__(self):
    return len(self.DATA)
def __iter__(self):
    return iter(self.DATA)
def __repr__(self):
    return repr(self.DATA)
def __eq__(self, other):
    if isinstance(other, CLASS):
        return self.DATA == other.DATA
    if isinstance(other, dict):
        return self.DATA == other
    return False
def get(self, key, default=None):
    return self.DATA[key] if key in self.DATA else default
def setdefault(self, key, default=None):
    if key not in self.DATA:
        self.DATA[key] = default
    return self.DATA[key]
def update(self, data):
    self.DATA.update(data)
def clear(self):
    self.DATA.clear()
def copy(self):
    return dict(self.DATA)
def popitem(self):
    return self.DATA.popitem()
def pop(self, key, *more):
    if key in self.DATA:
        return self.DATA.pop(key)
    if more:
        return more[0]
    raise KeyError(key)
'''
LIST = '''
def __init__(self, data=None):
    self.DATA = []
    if data is not None:
        self.DATA.extend(data)
def __getitem__(self, key):
    return self.DATA[key]
def __setitem__(self, key, value):
    self.DATA[key] = value
def __delitem__(self, key):
    del self.DATA[key]
def __contains__(self, item):
    return item in self.DATA
def __len__(self):
    return len(self.DATA)
def __iter__(self):
    return iter(self.DATA)
def __repr__(self):
    return repr(self.DATA)
def __eq__(self, other):
    if isinstance(other, CLASS):
        return self.DATA == other.DATA
    if isinstance(other, list):
        return self.DATA == other
    return False
def append(self, item):
    self.DATA.append(item)
def extend(self, items):
    self.DATA.extend(items)
def insert(self, i, item):
    self.DATA.insert(i, item)
def remove(self, item):
    self.DATA.remove(item)
def pop(self, i=-1):
    return self.DATA.pop(i)
def clear(self):
    self.DATA.clear()
def index(self, item):
    return self.DATA.index(item)
def count(self, item):
    return self.DATA.count(item)
def reverse(self):
    self.DATA.reverse()
def copy(self):
    return self.DATA.copy()
'''
BASES = {"dict": (DICT, "data_"), "collections.OrderedDict": (DICT, "data_"), "collections.UserDict": (DICT, "data"), "list": (LIST, "data_"), "collections.UserList": (LIST, "data")}
OPERATORS = {"__getitem__": "{0}[{1}]", "__contains__": "{1} in {0}", "__len__": "len({0})", "__iter__": "iter({0})", "__repr__": "repr({0})", "__str__": "repr({0})", "__setitem__": "{0}.__setitem__({1}, {2})", "__delitem__": "{0}.pop({1})"}


def placed(tree, at):
    """Give new nodes the line of the program that asks for them, and a column that no other node has."""
    for n in ast.walk(tree):
        placed.count += 1
        if hasattr(n, "lineno") or isinstance(n, (ast.stmt, ast.expr, ast.arg, ast.keyword, ast.ExceptHandler)):
            n.lineno, n.col_offset, n.end_lineno, n.end_col_offset = at.lineno, 10000 + placed.count, at.lineno, None
    return tree


class Library:
    def __init__(self, module, generic=False):
        self.module, self.generic = module, generic
        self.mods, self.froms = {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name: a.name for a in s.names})
            elif isinstance(s, ast.ImportFrom):
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})

    def full(self, n):
        if isinstance(n, ast.Name):
            return self.froms.get(n.id, n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.mods:
            return f"{self.mods[n.value.id]}.{n.attr}"
        if isinstance(n, ast.Attribute) and (ast.unparse(n.value) == "urllib.parse" and "urllib.parse" in self.mods or isinstance(n.value, ast.Name) and self.froms.get(n.value.id) == "urllib.parse"):
            return f"urllib.parse.{n.attr}"
        return None

    def run(self):
        self.bases()
        self.raises()
        self.modules()
        self.namespaces()
        self.aliases()
        self.spread()
        self.copies()
        self.stored()

    def aliases(self):
        """Row = tuple: another name for a built-in type."""
        types = {"int", "str", "float", "bool", "list", "dict", "set", "tuple", "frozenset"}
        stored = [n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [n.arg for n in ast.walk(self.module) if isinstance(n, ast.arg)] + [n.name for n in ast.walk(self.module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        for s in list(self.module.body):
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Name) and s.value.id in types - set(stored) and stored.count(s.targets[0].id) == 1:
                for n in ast.walk(self.module):
                    if isinstance(n, ast.Name) and n.id == s.targets[0].id and isinstance(n.ctx, ast.Load):
                        n.id = s.value.id
                self.module.body[self.module.body.index(s)] = ast.copy_location(ast.Pass(), s)

    def spread(self):
        """math.gcd(*xs) and math.lcm(*xs), of any number of values."""
        used = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and self.full(n.func) in ("math.gcd", "math.lcm") and any(isinstance(a, ast.Starred) for a in n.args) and not n.keywords:
                f = self.full(n.func)[5:]
                used[f] = n
                xs = n.args[0].value if len(n.args) == 1 else ast.copy_location(ast.List(n.args, ast.Load()), n)
                n.func, n.args = ast.copy_location(ast.Name(f + "_of_all", ast.Load()), n), [xs]
        for f, n in used.items():
            text = f"import math as math_\ndef {f}_of_all(xs):\n r = {0 if f == 'gcd' else 1}\n for x in xs:\n  r = math_.{f}(r, x)\n return r\n"
            at = self.start()
            self.module.body[at:at] = [placed(x, n) for x in ast.parse(text).body]

    def copies(self):
        """def items(self, parse): a copy for each function it is given, since each one may make lists of another type."""
        made, done = 0, set()
        while made < 60:
            defs, homes, inside = {}, {}, {}
            for n in ast.walk(self.module):
                for s in getattr(n, "body", []) if isinstance(n, (ast.Module, ast.ClassDef, *([ast.FunctionDef] if self.generic else []))) else ():
                    if isinstance(s, ast.FunctionDef):
                        defs.setdefault(s.name, []).append(s)
                        homes[s.name] = n
                        for x in ast.walk(s):
                            inside[x] = s
            every = [n.name for n in ast.walk(self.module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
            one = {k: v[0] for k, v in defs.items() if len(v) == 1 and every.count(k) == 1 and not k.startswith("__") and not v[0].decorator_list and not v[0].args.vararg and not v[0].args.kwarg}
            calls, uses = {}, {}
            for n in ast.walk(self.module):
                x = n.func if isinstance(n, ast.Call) else n
                k = x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else None
                if k in one and isinstance(x, ast.Attribute) == isinstance(homes[k], ast.ClassDef):
                    (calls if isinstance(n, ast.Call) else uses).setdefault(k, []).append(n)
            for k in [k for k in calls if isinstance(homes[k], ast.ClassDef) and any(hasattr(t, k) for t in (str, list, dict, set, tuple, bytes))]:
                # x.items() without the parameters of the method is a call on a value of a built-in type.
                a = one[k].args
                if any(len(n.args) + len(n.keywords) < len(a.args) - len(a.defaults) - 1 for n in calls[k]):
                    del one[k], calls[k]
            # The parameters that are called, there or in a function they are passed on to.
            called = {k: {a.arg for a in f.args.args} & {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)} for k, f in one.items()}

            def given(k, call):
                ps = [a.arg for a in one[k].args.args]
                ps = ps[1:] if isinstance(homes[k], ast.ClassDef) else ps
                return {**dict(zip(ps, call.args)), **{w.arg: w.value for w in call.keywords}}
            small = {k for k, f in one.items() if self.generic and f.args.args and len(calls.get(k, ())) <= 6 and f.end_lineno - f.lineno < 12 and k not in done and not any(isinstance(n, (ast.Nonlocal, ast.Yield, ast.YieldFrom)) for n in ast.walk(f))}
            grew = True
            while grew:
                grew = False
                for k, ns in calls.items():
                    for n in ns:
                        f = inside.get(n)
                        for p, a in given(k, n).items() if f is not None and f.name in one else ():
                            if p in called[k] and isinstance(a, ast.Name) and a.id in {x.arg for x in f.args.args} - called[f.name]:
                                called[f.name].add(a.id)
                                grew = True

            def key(k, n):
                """What call n gives to the parameters that are called, or None if that depends on who calls."""
                f, out = inside.get(n), []
                for p, a in sorted(given(k, n).items()):
                    if p in called[k]:
                        mine = isinstance(a, ast.Name) and f is not None and a.id in called.get(f.name, ())
                        if mine and not settled(f.name):
                            return None
                        out.append((p, ast.unparse(a), f.name if mine else ""))
                return tuple(out)

            def settled(k, busy=set()):
                if k in busy or len(uses.get(k, ())) != len(calls.get(k, ())):
                    return False
                busy.add(k)
                try:
                    ks = {key(k, n) for n in calls.get(k, ())}
                    return len(ks) == 1 and None not in ks
                finally:
                    busy.discard(k)
            for k, ns in calls.items():
                if not called[k] and k not in small or len(uses.get(k, ())) != len(ns) or any(isinstance(a, ast.Starred) for n in ns for a in n.args) or any(w.arg is None for n in ns for w in n.keywords) or any(inside.get(n) is one[k] for n in ns):
                    continue
                groups = {}
                for n in ns:
                    groups.setdefault(key(k, n) if k not in small else len(groups), []).append(n)
                if None in groups or not 1 < len(groups) < 12:
                    continue
                body = homes[k].body
                at = body.index(one[k])
                for i, group in enumerate(list(groups.values())[1:], 1):
                    made += 1
                    g = copy.deepcopy(one[k])
                    g.name = f"{k}_{i}_"
                    done |= {k, g.name}
                    for x in ast.walk(g):
                        if hasattr(x, "col_offset"):
                            x.col_offset += 1000000 * made
                    body.insert(at + 1, g)
                    for n in group:
                        if isinstance(n.func, ast.Name):
                            n.func.id = g.name
                        else:
                            n.func.attr = g.name
                break
            else:
                break

    def stored(self):
        hints = {h[1:]: h[0][8:] for h in self.module.hints if h[0].startswith("storage:")}

        class Do(ast.NodeTransformer):
            def visit(self, n):
                self.generic_visit(n)
                if isinstance(n, ast.expr) and place(n) in hints:
                    return ast.copy_location(ast.Attribute(n, hints[place(n)], ast.Load()), n)
                return n
        if hints:
            Do().visit(self.module)

    def raises(self):
        """Exceptions made with several values: their text is that of a tuple."""
        errors = {n for n in dir(builtins) if isinstance(getattr(builtins, n), type) and issubclass(getattr(builtins, n), Exception)}
        classes = {c.name: c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)}
        sizes = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in classes:
                sizes.setdefault(n.func.id, set()).add(None if n.keywords or any(isinstance(a, ast.Starred) for a in n.args) else len(n.args))
        for name, ks in sizes.items():
            c, k = classes[name], next(iter(ks))
            if len(ks) == 1 and k is not None and k > 1 and len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) and c.bases[0].id in errors and all(isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for s in c.body):
                ps = ", ".join(f"a{i}" for i in range(k))
                c.body = [placed(ast.parse(f"def __init__(self, {ps}):\n super().__init__({ps})").body[0], c)]
        if not any(isinstance(n, ast.Attribute) and n.attr == "args" for n in ast.walk(self.module)):
            for n in ast.walk(self.module):
                x = n.exc if isinstance(n, ast.Raise) else None
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in errors - {"KeyError"} - set(classes) and len(x.args) > 1 and not x.keywords:
                    text = ast.copy_location(ast.Call(ast.copy_location(ast.Name("str", ast.Load()), x), [ast.copy_location(ast.Tuple(x.args, ast.Load()), x)], []), x)
                    x.args = [text]

    def start(self):
        """Where the program's own statements begin."""
        return next((i for i, s in enumerate(self.module.body) if not (isinstance(s, (ast.Import, ast.ImportFrom)) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), len(self.module.body))

    # ----- classes from the library -----
    def modules(self, early=False):
        """Put the classes used from library modules in the program. Those that work with bytes come before Octets."""
        for m, (source, public) in MODULES.items():
            if early != callable(source):
                continue
            used = {n: self.full(n).split(".")[-1] for n in ast.walk(self.module) if isinstance(n, (ast.Name, ast.Attribute)) and (self.full(n) or "").rpartition(".")[::2] in {(m, x) for x in public}}
            imported = [s for s in ast.walk(self.module) if isinstance(s, ast.ImportFrom) and s.module == m and any(a.name in public for a in s.names)]
            if not used and not imported:
                continue
            if callable(source):
                tree = source(set(used.values()) | {a.name for s in imported for a in s.names}, any(isinstance(n, ast.Attribute) and n.attr in ("packed", "to_bytes", "encode") or isinstance(n, ast.Name) and n.id in ("bytes", "bytearray") or isinstance(n, ast.Constant) and isinstance(n.value, bytes) for n in ast.walk(self.module)))
            else:
                tree = ast.parse(source.replace("SimpleQueue", "Queue"))
            named = lambda d: d.targets[0].id if isinstance(d, ast.Assign) else getattr(d, "name", None)
            names = {named(c): named(c) for c in tree.body if named(c)}
            if m == "random":
                self.module.has_random = True
                names |= {f: chance.name_of(f) for f in public}
            names["SimpleQueue"] = "Queue"
            taken = {n.name for n in ast.walk(self.module) if isinstance(n, (ast.ClassDef, ast.FunctionDef))} | {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            taken -= {d.name for d in self.module.body if getattr(d, "from_library", False)}
            if taken & {named(c) for c in tree.body}:
                raise Refused(self.module.body[0].lineno, f"a class with the name of one in {m} is not supported yet")

            class Do(ast.NodeTransformer):
                def visit(self, n):
                    if n in used:
                        new = ast.copy_location(ast.parse(names[used[n]], mode="eval").body, n)
                        for x in ast.walk(new):
                            ast.copy_location(x, n)
                        return new
                    return self.generic_visit(n)
            Do().visit(self.module)
            where = imported[0] if imported else next(iter(used))
            for s in imported:
                s.names = [a for a in s.names if a.name not in public]
            if m != "collections":
                for s in ast.walk(self.module):
                    if isinstance(s, ast.Import):
                        s.names = [a for a in s.names if a.name != m]
                    if isinstance(s, ast.ImportFrom) and "." in m and s.module == m.rpartition(".")[0]:
                        s.names = [a for a in s.names if a.name != m.rpartition(".")[2]]
            self.drop_empty()
            at = self.start()
            have = {d.name for d in self.module.body if getattr(d, "from_library", False)}
            tree.body = [d for d in tree.body if named(d) not in have]
            body = [placed(s, where) for s in tree.body]
            for d in body:
                d.from_library = True
            if any(isinstance(c, ast.ClassDef) and c.bases and ast.unparse(c.bases[0]) == "NamedTuple" for c in tree.body):
                body.insert(0, placed(ast.parse("from typing import NamedTuple").body[0], where))
            if m == "queue":
                body.insert(0, placed(ast.parse("import heapq").body[0], where))
            self.module.body[at:at] = body

    def drop_empty(self):
        class Do(ast.NodeTransformer):
            def visit_Import(self, s):
                return s if s.names else None
            visit_ImportFrom = visit_Import
        Do().visit(self.module)
        for n in ast.walk(self.module):
            if isinstance(getattr(n, "body", None), list) and not n.body and not isinstance(n, ast.Module):
                n.body = [ast.Pass(lineno=1, col_offset=0)]

    def namespaces(self):
        """types.SimpleNamespace(a=1, b=2): one class for each set of names."""
        made = {}
        for n in [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and self.full(n.func) == "types.SimpleNamespace"]:
            ks = tuple(k.arg for k in n.keywords)
            if n.args or None in ks:
                raise Refused(n.lineno, "this use of SimpleNamespace is not supported yet")
            if ks not in made:
                made[ks] = f"SimpleNamespace_{len(made)}"
                text = f"class {made[ks]}:\n def __init__(self, {'*, ' if ks else ''}{', '.join(ks)}):\n  pass\n" + "".join(f"  self.{k} = {k}\n" for k in ks)
                text += " def __repr__(self):\n  return 'namespace(' + " + (" + ', ' + ".join(f"'{k}=' + repr(self.{k})" for k in ks) or "''") + " + ')'\n"
                text += f" def __eq__(self, other):\n  return isinstance(other, {made[ks]})" + "".join(f" and self.{k} == other.{k}" for k in ks) + "\n"
                self.module.body.insert(self.start(), placed(ast.parse(text).body[0], n))
            n.func = ast.copy_location(ast.Name(made[ks], ast.Load()), n.func)
        if made:
            for s in ast.walk(self.module):
                if isinstance(s, ast.ImportFrom) and s.module == "types":
                    s.names = [a for a in s.names if a.name != "SimpleNamespace"]
                elif isinstance(s, ast.Import) and not any(isinstance(n, ast.Attribute) and self.full(n.value) == "types" for n in ast.walk(self.module)):
                    s.names = [a for a in s.names if a.name != "types"]
            self.drop_empty()

    # ----- classes based on dict or list -----
    def bases(self):
        found = {"dict": [], "list": []}
        for c in [c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]:
            for i, b in enumerate(c.bases):
                b = b.value if isinstance(b, ast.Subscript) else b
                k = self.full(b)
                if k in BASES:
                    self.based(c, *BASES[k])
                    del c.bases[i]
                    found["dict" if BASES[k][0] is DICT else "list"].append(c.name)
                    break
        for n in ast.walk(self.module):
            # An object of such a class is a dict too.
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "isinstance" and len(n.args) == 2 and not hasattr(n, "whole_test"):
                k = n.args[1]
                ks = k.elts if isinstance(k, ast.Tuple) else [k]
                more = [x for y in ks if isinstance(y, ast.Name) for x in found.get(y.id, ())]
                if more:
                    n.args[1] = ast.copy_location(ast.Tuple([*ks, *[ast.copy_location(ast.Name(x, ast.Load()), k) for x in more]], ast.Load()), k)

    def based(self, c, source, data):
        kind = "dict" if source is DICT else "list"
        have = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
        given = ast.parse(source.replace("DATA", data).replace("CLASS", c.name)).body
        made = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in (c.name, "cls") and n.args for n in ast.walk(self.module))
        for f in given:
            placed(f, c)
            for n in ast.walk(f):
                n.whole_test = True
            if f.name == "__init__" and not made:
                f.args.args, f.args.defaults, f.body = f.args.args[:1], [], f.body[:1]
            if f.name == "__getitem__" and "__missing__" in have:
                f.body = [placed(ast.parse(f"if key not in self.{data}:\n return self.missing_(key)").body[0], c), *f.body]

        class Do(ast.NodeTransformer):
            def visit_FunctionDef(self, f):
                old, self.me = getattr(self, "me", None), f.args.args[0].arg if f.args.args else None
                self.generic_visit(f)
                self.me = old
                return f

            def visit_Call(self, n):
                self.generic_visit(n)
                f = n.func
                if not isinstance(f, ast.Attribute):
                    return n
                up = isinstance(f.value, ast.Call) and ast.unparse(f.value.func) == "super"
                args = n.args
                if isinstance(f.value, ast.Name) and f.value.id == kind and args and isinstance(args[0], ast.Name) and args[0].id == self.me:
                    up, args = True, args[1:]
                if not up:
                    return n
                store = f"{self.me}.{data}"
                if f.attr == "__init__":
                    if not args and not n.keywords:
                        return placed(ast.parse("None", mode="eval").body, n)
                    text = f"{store}.{'update' if kind == 'dict' else 'extend'}()"
                elif f.attr in OPERATORS:
                    text = OPERATORS[f.attr].format(store, *(f"a{i}_" for i in range(len(args))))
                else:
                    text = f"{store}.{f.attr}()"
                new = placed(ast.parse(text, mode="eval").body, n)
                if text.endswith("()"):
                    new.args, new.keywords = args, n.keywords
                    return new
                put = {f"a{i}_": a for i, a in enumerate(args)}

                class Put(ast.NodeTransformer):
                    def visit_Name(self, x):
                        return put.get(x.id, x)
                return Put().visit(new)
        for s in c.body:
            if isinstance(s, ast.FunctionDef):
                s.name = "missing_" if s.name == "__missing__" else s.name
                Do().visit(s)
                if s.name == "__init__":
                    s.body.insert(0, placed(ast.parse(f"{s.args.args[0].arg}.{data} = {'{}' if kind == 'dict' else '[]'}").body[0], s))
        for n in ast.walk(c):
            # self.x["k"] = v written as a call.
            if isinstance(getattr(n, "body", None), list):
                for i, s in enumerate(n.body):
                    v = s.value if isinstance(s, ast.Expr) else None
                    if isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "__setitem__" and len(v.args) == 2:
                        n.body[i] = ast.copy_location(ast.Assign([ast.copy_location(ast.Subscript(v.func.value, v.args[0], ast.Store()), v)], v.args[1]), s)
        c.storage = data if kind == "dict" else None
        c.body = [s for s in c.body if not isinstance(s, ast.Pass)] + [f for f in given if f.name not in have]
