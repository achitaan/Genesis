"""Methods and functions of the standard library written in Python, for the uses that the runtime has no code for."""

BOUNDS = """
    n = len(s)
    if a is None:
        a = 0
    if b is None or b > n:
        b = n
    if a < 0:
        a = max(0, a + n)
    if b < 0:
        b = max(0, b + n)
"""

METHODS = {
    "Counter.elements": "def elements(c):\n    for k, n in c.items():\n        for i in range(n):\n            yield k",
    "str.startswith": "def startswith(s, p, a=None, b=None):" + BOUNDS + "    return a <= b and s[a:b].startswith(p)",
    "str.endswith": "def endswith(s, p, a=None, b=None):" + BOUNDS + "    return a <= b and s[a:b].endswith(p)",
    "str.find": "def find(s, p, a=None, b=None):" + BOUNDS + "    k = s[a:b].find(p) if a <= b else -1\n    return k if k < 0 else k + a",
    "str.rfind": "def rfind(s, p, a=None, b=None):" + BOUNDS + "    k = s[a:b].rfind(p) if a <= b else -1\n    return k if k < 0 else k + a",
    "str.index": "def index(s, p, a=None, b=None):" + BOUNDS + "    k = s[a:b].find(p) if a <= b else -1\n    if k < 0:\n        raise ValueError('substring not found')\n    return k + a",
    "str.rindex": "def rindex(s, p, a=None, b=None):" + BOUNDS + "    k = s[a:b].rfind(p) if a <= b else -1\n    if k < 0:\n        raise ValueError('substring not found')\n    return k + a",
    "str.count": "def count(s, p, a=None, b=None):" + BOUNDS + "    return s[a:b].count(p) if a <= b else 0",
    "str.replace": """
def replace(s, a, b, count):
    if count < 0:
        return s.replace(a, b)
    out = []
    if a == '':
        for c in s:
            if count > 0:
                out.append(b)
                count -= 1
            out.append(c)
        if count > 0:
            out.append(b)
        return ''.join(out)
    start = 0
    while count > 0:
        k = s.find(a, start)
        if k < 0:
            break
        out.append(s[start:k])
        out.append(b)
        start = k + len(a)
        count -= 1
    out.append(s[start:])
    return ''.join(out)""",
    "str.rsplit": """
def rsplit(s, sep, limit):
    s = s.rstrip()
    out = []
    while limit != 0 and s:
        i = len(s)
        while i > 0 and not s[i - 1].isspace():
            i -= 1
        if i == 0:
            break
        out.append(s[i:])
        s = s[:i].rstrip()
        limit -= 1
    if s:
        out.append(s)
    return out[::-1]""",
    "str.istitle": """
def istitle(s):
    cased = last = False
    for c in s:
        if c.isupper():
            if last:
                return False
            cased = last = True
        elif c.islower():
            if not last:
                return False
            cased = last = True
        else:
            last = False
    return cased""",
    "str.isprintable": "def isprintable(s):\n    return all(c == ' ' or repr(c)[1:-1] in (c, '\\\\', \"\\'\") for c in s)",
    "list.index": """
def index(x, v, a=0, b=None):
    n = len(x)
    if b is None or b > n:
        b = n
    if a < 0:
        a = max(0, a + n)
    if b < 0:
        b += n
    for i in range(a, b):
        if x[i] == v:
            return i
    raise ValueError(f'{v!r} is not in list')""",
    "tuple.index": """
def index(x, v):
    i = 0
    for y in x:
        if y == v:
            return i
        i += 1
    raise ValueError('tuple.index(x): x not in tuple')""",
    "tuple.count": "def count(x, v):\n    n = 0\n    for y in x:\n        if y == v:\n            n += 1\n    return n",
    "deque.insert": """
def insert(q, i, v):
    n = len(q)
    if i < 0:
        i = max(0, i + n)
    i = min(i, n)
    q.rotate(-i)
    q.appendleft(v)
    q.rotate(i)""",
    "set.intersection_update": "def intersection_update(s, o):\n    keep = set(o)\n    for x in list(s):\n        if x not in keep:\n            s.discard(x)",
    "set.symmetric_difference_update": "def symmetric_difference_update(s, o):\n    for x in set(o):\n        if x in s:\n            s.remove(x)\n        else:\n            s.add(x)",
    "int.is_integer": "def is_integer(x):\n    return True",
    "int.as_integer_ratio": "def as_integer_ratio(x):\n    return (x, 1)",
    "float.as_integer_ratio": """
def as_integer_ratio(x):
    if x != x:
        raise ValueError('cannot convert NaN to integer ratio')
    if x - x != 0:
        raise OverflowError('cannot convert Infinity to integer ratio')
    d = 1
    while x != int(x):
        x *= 2
        d *= 2
    return (int(x), d)""",
}

FUNCTIONS = {
    "html.escape": """
def escape(s, quote=True):
    s = s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    if quote:
        s = s.replace('"', '&quot;').replace("'", '&#x27;')
    return s""",
    "math.dist": "def dist(a, b):\n    if len(a) != len(b):\n        raise ValueError('both points must have the same number of dimensions')\n    return native_vnorm([float(x) - float(y) for x, y in zip(a, b)])",
    "math.pow": "def pow_(x, y):\n    a, b = float(x), float(y)\n    if a < 0 and b % 1 != 0 or a == 0 and b < 0:\n        raise ValueError('math domain error')\n    try:\n        return a ** b\n    except OverflowError:\n        raise OverflowError('math range error') from None",
    "math.modf": "def modf(x):\n    if x - x != 0:\n        return (math.copysign(0.0, x), float(x)) if x == x else (x, x)\n    w = float(int(x))\n    return (math.copysign(x - w, x), math.copysign(w, x))",
    "math.remainder": "def remainder(x, y):\n    q = x / y\n    n = round(q)\n    return float(x - n * y)",
    "math.exp2": "def exp2(x):\n    return 2.0 ** x",
    "math.sumprod": "def sumprod(a, b):\n    return native_sumprod(a, b)",
    "statistics.covariance": """
def covariance(x, y):
    n = len(x)
    if len(y) != n:
        raise StatisticsError('covariance requires that both inputs have same number of data points')
    if n < 2:
        raise StatisticsError('covariance requires at least two data points')
    xbar, ybar = math.fsum(x) / n, math.fsum(y) / n
    return native_sumprod([a - xbar for a in x], [b - ybar for b in y]) / (n - 1)""",
    "statistics.correlation": """
def correlation(x, y):
    n = len(x)
    if len(y) != n:
        raise StatisticsError('correlation requires that both inputs have same number of data points')
    if n < 2:
        raise StatisticsError('correlation requires at least two data points')
    xbar, ybar = math.fsum(x) / n, math.fsum(y) / n
    xs, ys = [a - xbar for a in x], [b - ybar for b in y]
    sxy, sxx, syy = native_sumprod(xs, ys), native_sumprod(xs, xs), native_sumprod(ys, ys)
    scale = 1.0
    h = math.sqrt(sxx * syy)
    if math.isinf(h) or not h and sxx and syy:
        scale = 2.0 ** -512 if h else 2.0 ** 537
        sxx, syy = scale * sxx, scale * syy
        h = math.sqrt(sxx * syy)
    if not h:
        raise StatisticsError('at least one of the inputs is constant')
    return sxy / ((h + native_sumprod([sxx, h], [syy, -h]) / (2.0 * h)) / scale)""",
    "math.frexp": """
def frexp(x):
    if x == 0 or x - x != 0:
        return (float(x), 0)
    m, k = float(x), 0
    while abs(m) >= 1:
        m /= 2
        k += 1
    while abs(m) < 0.5:
        m *= 2
        k -= 1
    return (m, k)""",
    "ascii": """
def ascii_(x):
    out = []
    for c in repr(x):
        k = ord(c)
        out.append(c if k < 128 else f'\\\\x{k:02x}' if k < 256 else f'\\\\u{k:04x}' if k < 65536 else f'\\\\U{k:08x}')
    return ''.join(out)""",
}

# text.format(...) where text is only known when the program runs.
TEMPLATE = """
def format_text(s, args):
    names = [k for k, _ in args]
    out = []
    i = auto = 0
    while i < len(s):
        c = s[i]
        i += 1
        if c == '}':
            if s[i:i + 1] != '}':
                raise ValueError("Single '}' encountered in format string")
            i += 1
        elif c == '{':
            if i == len(s):
                raise ValueError("Single '{' encountered in format string")
            if s[i] != '{':
                j = s.find('}', i)
                if j < 0:
                    raise ValueError("expected '}' before end of string")
                field = s[i:j]
                i = j + 1
                name, _, spec = field.partition(':')
                name, _, how = name.partition('!')
                if '{' in field or '.' in name or '[' in name:
                    raise NotImplementedError('this format string is not supported yet')
                if not name:
                    name = str(auto)
                    auto += 1
                if name not in names:
                    if name.isdigit():
                        raise IndexError(f'Replacement index {name} out of range for positional args tuple')
                    raise KeyError(name)
                x = args[names.index(name)][1]
                out.append(format(repr(x), spec) if how == 'r' else format(str(x), spec) if how == 's' else format(x, spec))
                continue
            i += 1
        out.append(c)
    return ''.join(out)"""
