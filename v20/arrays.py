"""array.array, written in Python: one class for each type code that the program uses."""
import ast

from library import placed
from types_ import Refused

SIZES = {"b": 1, "h": 2, "i": 4, "l": 8, "q": 8, "B": 1, "H": 2, "I": 4, "L": 8, "Q": 8, "f": 4, "d": 8}
NAMES = {"b": "signed char", "h": "signed short", "i": "signed int", "B": "unsigned byte", "H": "unsigned short"}
TEXT = '''
class Array_CODE_:
    def __init__(self, xs=()):
        self.xs = [Array_CODE_.fit_(x) for x in xs]
        self.typecode, self.itemsize = 'CODE', SIZE
    @staticmethod
    def fit_(x):
        FIT
    def slice_(self, a, b, c):
        out = Array_CODE_()
        out.xs = self.xs[a:b:c]
        return out
    def __getitem__(self, i):
        if not -len(self.xs) <= i < len(self.xs): raise IndexError('array index out of range')
        return self.xs[i]
    def __setitem__(self, i, x):
        if not -len(self.xs) <= i < len(self.xs): raise IndexError('array assignment index out of range')
        self.xs[i] = Array_CODE_.fit_(x)
    def __len__(self): return len(self.xs)
    def __iter__(self): return iter(self.xs)
    def __contains__(self, x): return x in self.xs
    def __bool__(self): return len(self.xs) > 0
    def __eq__(self, o): return isinstance(o, Array_CODE_) and self.xs == o.xs
    def __lt__(self, o): return self.xs < o.xs
    def __add__(self, o): return Array_CODE_(self.xs + o.xs)
    def __iadd__(self, o):
        self.xs += o.xs
        return self
    def __mul__(self, n): return Array_CODE_(self.xs * n)
    def __rmul__(self, n): return Array_CODE_(self.xs * n)
    def __repr__(self): return f"array('CODE', {self.xs!r})" if self.xs else "array('CODE')"
    def append(self, x): self.xs.append(Array_CODE_.fit_(x))
    def extend(self, xs):
        for x in xs: self.xs.append(Array_CODE_.fit_(x))
    def fromlist(self, xs): self.extend(xs)
    def insert(self, i, x): self.xs.insert(i, Array_CODE_.fit_(x))
    def pop(self, i=-1):
        if not self.xs: raise IndexError('pop from empty array')
        if not -len(self.xs) <= i < len(self.xs): raise IndexError('pop index out of range')
        return self.xs.pop(i)
    def remove(self, x):
        if x not in self.xs: raise ValueError('array.remove(x): x not in array')
        self.xs.remove(x)
    def index(self, x):
        if x not in self.xs: raise ValueError('array.index(x): x not in array')
        return self.xs.index(x)
    def count(self, x): return self.xs.count(x)
    def reverse(self): self.xs.reverse()
    def tolist(self): return self.xs[:]
'''


def text(code):
    size = SIZES[code]
    if code == "d":
        fit = "return float(x)"
    else:
        low, high = (0, 2 ** (8 * size) - 1) if code.isupper() else (-2 ** (8 * size - 1), 2 ** (8 * size - 1) - 1)
        # Python words this error differently for each type, so it is not imitated.
        fit = f"if not {low} <= x <= {high}: native_stop('a number that does not fit into an array is not supported by the experiment')\n        return x"
    return TEXT.replace("CODE", code).replace("SIZE", str(size)).replace("FIT", fit)


def arrays(shims):
    """array("I", xs) and the bare name in annotations and isinstance."""
    this, used = shims, set()
    every = [n for n in ast.walk(shims.module) if isinstance(n, ast.Call) and shims.full(n.func) == "array.array"]
    if not every:
        return
    for n in every:
        code = n.args[0].value if n.args and isinstance(n.args[0], ast.Constant) else None
        if code not in SIZES or code == "f" or n.keywords or len(n.args) > 2:
            raise Refused(n.lineno, "this use of array is not supported yet")
        used.add(code)
        n.func, n.args = placed(ast.Name(f"Array_{code}_", ast.Load()), n), n.args[1:]
        this.add(text(code), n)

    class Do(ast.NodeTransformer):
        def visit_Name(self, n):
            return self.kind(n)

        def visit_Attribute(self, n):
            self.generic_visit(n)
            return self.kind(n)

        def kind(self, n):
            if this.full(n) != "array.array" or not isinstance(n.ctx, ast.Load):
                return n
            names = ", ".join(f"Array_{c}_" for c in sorted(used))
            return placed(ast.parse(names if len(used) == 1 else f"({names})", mode="eval").body, n)
    Do().visit(shims.module)
    for s in list(shims.module.body):
        if isinstance(s, ast.ImportFrom) and s.module == "array":
            shims.module.body.remove(s)
        elif isinstance(s, ast.Import):
            s.names = [a for a in s.names if a.name != "array"]
            if not s.names:
                shims.module.body.remove(s)
