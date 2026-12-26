"""Classes based on collections.abc.Mapping, Sequence and so on: the methods that these bases add are written out.

The text follows Python's own _collections_abc.py. keys(), values() and items() give lists instead of views.
"""
import ast
import copy

from library import placed

MAPPING = '''
def get(self, key, default=None):
    try: return self[key]
    except KeyError: return default
def __contains__(self, key):
    try: self[key]
    except KeyError: return False
    return True
def keys(self): return [k for k in self]
def items(self): return [(k, self[k]) for k in self]
def values(self): return [self[k] for k in self]
def __eq__(self, other):
    if isinstance(other, CLASS): return dict([(k, self[k]) for k in self]) == dict([(k, other[k]) for k in other])
    if isinstance(other, dict): return dict([(k, self[k]) for k in self]) == other
    return NotImplemented
'''
MUTABLE_MAPPING = MAPPING + '''
def pop(self, key, *default_):
    try: value = self[key]
    except KeyError:
        if default_: return default_[0]
        raise
    del self[key]
    return value
def popitem(self):
    for key in self:
        value = self[key]
        del self[key]
        return key, value
    raise KeyError
def clear(self):
    while True:
        first = [k for k in self][:1]
        if not first: return
        del self[first[0]]
def update(self, other):
    if isinstance(other, CLASS):
        for key in other: self[key] = other[key]
    elif isinstance(other, dict):
        for key in other: self[key] = other[key]
    else:
        for key, value in other: self[key] = value
def setdefault(self, key, default=None):
    try: return self[key]
    except KeyError: self[key] = default
    return default
'''
SEQUENCE = '''
def __iter__(self):
    i = 0
    while True:
        try: v = self[i]
        except IndexError: return
        yield v
        i += 1
def __contains__(self, value):
    for v in self:
        if v == value: return True
    return False
def __reversed__(self):
    for i in reversed(range(len(self))): yield self[i]
def index(self, value):
    i = 0
    while True:
        try: v = self[i]
        except IndexError: break
        if v == value: return i
        i += 1
    raise ValueError
def count(self, value):
    n = 0
    for v in self:
        if v == value: n += 1
    return n
'''
MUTABLE_SEQUENCE = SEQUENCE + '''
def append(self, value): self.insert(len(self), value)
def clear(self):
    while True:
        try: self.pop()
        except IndexError: return
def reverse(self):
    n = len(self)
    for i in range(n // 2): self[i], self[n - i - 1] = self[n - i - 1], self[i]
def extend(self, values):
    for v in list(values): self.append(v)
def pop(self, index=-1):
    v = self[index]
    del self[index]
    return v
def remove(self, value): del self[self.index(value)]
def __iadd__(self, values):
    self.extend(values)
    return self
'''
SET = '''
def __le__(self, other):
    if len(self) > len(other): return False
    for x in self:
        if x not in other: return False
    return True
def __lt__(self, other): return len(self) < len(other) and self.__le__(other)
def __ge__(self, other):
    if len(self) < len(other): return False
    for x in other:
        if x not in self: return False
    return True
def __gt__(self, other): return len(self) > len(other) and self.__ge__(other)
def __eq__(self, other):
    if isinstance(other, CLASS): return len(self) == len(other) and self.__le__(other)
    if isinstance(other, (set, frozenset)): return len(self) == len(other) and self.__le__(other)
    return NotImplemented
def isdisjoint(self, other):
    for x in other:
        if x in self: return False
    return True
def __and__(self, other): return CLASS([x for x in other if x in self])
def __or__(self, other): return CLASS([x for s in (list(self), list(other)) for x in s])
def __sub__(self, other): return CLASS([x for x in self if x not in other])
def __xor__(self, other): return CLASS([x for x in self if x not in other] + [x for x in other if x not in self])
'''
MUTABLE_SET = SET + '''
def remove(self, value):
    if value not in self: raise KeyError(value)
    self.discard(value)
def pop(self):
    for value in self:
        self.discard(value)
        return value
    raise KeyError
def clear(self):
    for x in list(self): self.discard(x)
def __ior__(self, it):
    for x in it: self.add(x)
    return self
def __iand__(self, it):
    for x in [x for x in self if x not in it]: self.discard(x)
    return self
def __isub__(self, it):
    for x in list(it): self.discard(x)
    return self
'''
ITERATOR = "def __iter__(self): return self\n"
KINDS = {"Mapping": MAPPING, "MutableMapping": MUTABLE_MAPPING, "Sequence": SEQUENCE, "MutableSequence": MUTABLE_SEQUENCE, "Set": SET, "MutableSet": MUTABLE_SET, "Iterator": ITERATOR, "Generator": "",
         "Iterable": "", "Collection": "", "Container": "", "Sized": "", "Hashable": "", "Callable": "", "Reversible": ""}
ABOVE = {"MutableMapping": ["Mapping"], "MutableSequence": ["Sequence"], "MutableSet": ["Set"]}


def mixins(module, full):
    """Take the abstract bases off the classes of the program, and add what they bring."""
    names = {n.attr for n in ast.walk(module) if isinstance(n, ast.Attribute)}
    module.abstract = {}
    if any(h[0] == "looking through the items" for h in getattr(module, "hints", ())):  # x in obj, where the class only has __iter__
        contains = next(f for f in ast.parse(SEQUENCE).body if f.name == "__contains__")
        for c in ast.walk(module):
            have = {s.name for s in getattr(c, "body", ()) if isinstance(s, ast.FunctionDef)} if isinstance(c, ast.ClassDef) else ()
            if "__iter__" in have and "__contains__" not in have:
                c.body.append(placed(copy.deepcopy(contains), c))
    classes = {c.name: c for c in ast.walk(module) if isinstance(c, ast.ClassDef)}
    for c in classes.values():
        for b in list(c.bases):
            x = b.value if isinstance(b, ast.Subscript) else b
            kind = (full(x) or "").removeprefix("collections.abc.").removeprefix("typing.")
            if kind == full(x) or kind not in KINDS:
                continue
            c.bases[c.bases.index(b)] = ast.copy_location(ast.Name("object", ast.Load()), b)
            subs, more = [c.name], True
            while more:
                more = [d.name for d in classes.values() if d.name not in subs and any(ast.unparse(q.value if isinstance(q, ast.Subscript) else q) in subs for q in d.bases)]
                subs += more
            for k in (kind, *ABOVE.get(kind, ())):
                module.abstract.setdefault(k, []).extend(subs)
            have = {s.name for s in c.body if isinstance(s, ast.FunctionDef)} | {t.id for s in c.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}
            for f in ast.parse(KINDS[kind].replace("CLASS", c.name)).body:
                if f.name not in have and (f.name.startswith("__") or f.name in names):
                    c.body.append(placed(copy.deepcopy(f), c))
                    names |= {n.attr for n in ast.walk(f) if isinstance(n, ast.Attribute)}
