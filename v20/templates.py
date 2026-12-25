"""Library functions written in Python. Each use in a program gets its own copy, compiled like user code."""

from chance import TEMPLATES as RANDOM

MORE = RANDOM + r'''
def heap_merge(xss, f):
    pools = [iter(xs) for xs in xss]
    heads = []
    for xs in pools:
        head = []
        for x in xs:
            head.append(x)
            break
        heads.append(head)
    while True:
        best = -1
        for i in range(len(heads)):
            if heads[i] and (best < 0 or f(heads[i][0]) < f(heads[best][0])):
                best = i
        if best < 0:
            break
        yield heads[best][0]
        heads[best] = []
        for x in pools[best]:
            heads[best].append(x)
            break

def heap_merge_down(xss, f):
    pools = [list(xs) for xs in xss]
    at = [0] * len(pools)
    while True:
        best = -1
        for i in range(len(pools)):
            if at[i] < len(pools[i]) and (best < 0 or f(pools[i][at[i]]) > f(pools[best][at[best]])):
                best = i
        if best < 0:
            break
        yield pools[best][at[best]]
        at[best] += 1

def iter_until(f, end):
    while (x := f()) != end:
        yield x

def combinations_n(xs, r):
    p = list(xs)
    n = len(p)
    if r < 0:
        raise ValueError('r must be non-negative')
    if r <= n:
        at = list(range(r))
        while True:
            yield tuple([p[i] for i in at])
            k = r - 1
            while k >= 0 and at[k] == k + n - r:
                k -= 1
            if k < 0:
                break
            at[k] += 1
            for j in range(k + 1, r):
                at[j] = at[j - 1] + 1

def combinations_with_replacement_n(xs, r):
    p = list(xs)
    n = len(p)
    if r < 0:
        raise ValueError('r must be non-negative')
    if n or not r:
        at = [0] * r
        while True:
            yield tuple([p[i] for i in at])
            k = r - 1
            while k >= 0 and at[k] == n - 1:
                k -= 1
            if k < 0:
                break
            v = at[k] + 1
            for j in range(k, r):
                at[j] = v

def permutations_n(xs, r):
    p = list(xs)
    n = len(p)
    if r < 0:
        raise ValueError('r must be non-negative')
    if r <= n:
        at = list(range(n))
        left = list(range(n, n - r, -1))
        yield tuple([p[i] for i in at[:r]])
        while n:
            k = r - 1
            while k >= 0:
                left[k] -= 1
                if left[k]:
                    j = n - left[k]
                    at[k], at[j] = at[j], at[k]
                    yield tuple([p[i] for i in at[:r]])
                    break
                at.append(at.pop(k))
                left[k] = n - k
                k -= 1
            if k < 0:
                break

def isclose(a, b, rel, tol):
    if rel < 0 or tol < 0:
        raise ValueError('tolerances must be non-negative')
    if a == b:
        return True
    if abs(a) == float('inf') or abs(b) == float('inf'):
        return False
    d = abs(b - a)
    return d <= abs(rel * b) or d <= abs(rel * a) or d <= tol

def compress(xs, ys):
    for x, y in zip(xs, ys):
        if y:
            yield x

def sorted_cmp(xs, f):
    xs = list(xs)
    width = 1
    while width < len(xs):
        out = []
        for i in range(0, len(xs), 2 * width):
            a, b = xs[i:i + width], xs[i + width:i + 2 * width]
            j = k = 0
            while j < len(a) and k < len(b):
                if f(b[k], a[j]) < 0:
                    out.append(b[k])
                    k += 1
                else:
                    out.append(a[j])
                    j += 1
            out.extend(a[j:])
            out.extend(b[k:])
        xs = out
        width *= 2
    return xs

def sorted_cmp_reverse(xs, f, back):
    xs = list(xs)
    if back:
        xs.reverse()
    width = 1
    while width < len(xs):
        out = []
        for i in range(0, len(xs), 2 * width):
            a, b = xs[i:i + width], xs[i + width:i + 2 * width]
            j = k = 0
            while j < len(a) and k < len(b):
                if f(b[k], a[j]) < 0:
                    out.append(b[k])
                    k += 1
                else:
                    out.append(a[j])
                    j += 1
            out.extend(a[j:])
            out.extend(b[k:])
        xs = out
        width *= 2
    if back:
        xs.reverse()
    return xs

def bisect_left_key(xs, x, f):
    lo, hi = 0, len(xs)
    while lo < hi:
        mid = (lo + hi) // 2
        if f(xs[mid]) < x:
            lo = mid + 1
        else:
            hi = mid
    return lo

def bisect_right_key(xs, x, f):
    lo, hi = 0, len(xs)
    while lo < hi:
        mid = (lo + hi) // 2
        if x < f(xs[mid]):
            hi = mid
        else:
            lo = mid + 1
    return lo

def insort_key(xs, x, f):
    key = f(x)
    lo, hi = 0, len(xs)
    while lo < hi:
        mid = (lo + hi) // 2
        if key < f(xs[mid]):
            hi = mid
        else:
            lo = mid + 1
    xs.insert(lo, x)

def union(xs, xss):
    out = set(xs)
    for ys in xss:
        out.update(ys)
    return out

def union_like(xs, xss):
    out = set(xs)
    for ys in xss:
        out.update(ys)
    return native_like(out, xs)

def intersection_like(xs, xss):
    out = set(xs)
    for ys in xss:
        out = out & set(ys)
    return native_like(out, xs)

def difference_like(xs, xss):
    out = set(xs)
    for ys in xss:
        out.difference_update(ys)
    return native_like(out, xs)

def each_update(xs, xss):
    for ys in xss:
        xs.update(ys)

def each_difference_update(xs, xss):
    for ys in xss:
        xs.difference_update(ys)

def each_intersection_update(xs, xss):
    for ys in xss:
        keep = set(ys)
        for x in list(xs):
            if x not in keep:
                xs.discard(x)

def intersection(xss):
    out = None
    for xs in xss:
        out = set(xs) if out is None else out & set(xs)
    if out is None:
        raise TypeError("descriptor 'intersection' of 'set' object needs an argument")
    return out

def elements(c):
    for x, n in c.items():
        for _ in range(n):
            yield x

def subtract(c, xs):
    if isinstance(xs, dict):
        for x, n in xs.items():
            c[x] -= n
    else:
        for x in xs:
            c[x] -= 1

def monthrange(y, m):
    if m < 1 or m > 12:
        raise ValueError(f'bad month number {m}; must be 1-12')
    return (native_weekday(y, m), native_monthlen(y, m))

def monthcalendar(y, m):
    first, size = native_weekday(y, m), native_monthlen(y, m)
    days = [0] * first + list(range(1, size + 1))
    days += [0] * (-len(days) % 7)
    return [days[i:i + 7] for i in range(0, len(days), 7)]

def weekday(y, m, d):
    if not 1 <= d <= native_monthlen(y, m):
        raise ValueError('day is out of range for month')
    return (native_weekday(y, m) + d - 1) % 7

def quantiles_inclusive(xs, n):
    if n < 1:
        raise StatisticsError('n must be at least 1')
    xs = sorted(xs)
    if len(xs) < 2:
        if not xs:
            raise StatisticsError('must have at least one data point')
        return [xs[0]] * (n - 1)
    out = []
    for i in range(1, n):
        j, k = divmod(i * (len(xs) - 1), n)
        out.append((xs[j] * (n - k) + xs[j + 1] * k) / n)
    return out

def quantiles_exclusive(xs, n):
    if n < 1:
        raise StatisticsError('n must be at least 1')
    xs = sorted(xs)
    if len(xs) < 2:
        if not xs:
            raise StatisticsError('must have at least one data point')
        return [xs[0]] * (n - 1)
    out = []
    for i in range(1, n):
        j = min(max(i * (len(xs) + 1) // n, 1), len(xs) - 1)
        k = i * (len(xs) + 1) - j * n
        out.append((xs[j - 1] * (n - k) + xs[j] * k) / n)
    return out

def isleap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)

def maketrans_dict(d):
    return {(ord(k) if isinstance(k, str) else k): v for k, v in d.items()}

def wrap(text, width, first, later, breaks, hyphens):
    chunks = native_chunks(text, hyphens)
    lines = []
    if width <= 0:
        raise ValueError(f'invalid width {width} (must be > 0)')
    chunks.reverse()
    while chunks:
        cur = []
        size = 0
        indent = later if lines else first
        w = width - len(indent)
        if chunks[-1].strip() == '' and lines:
            del chunks[-1]
        while chunks:
            n = len(chunks[-1])
            if size + n > w:
                break
            cur.append(chunks.pop())
            size += n
        if chunks and len(chunks[-1]) > w:
            space = 1 if w < 1 else w - size
            if breaks and space > 0:
                end = space
                chunk = chunks[-1]
                if hyphens and len(chunk) > space:
                    h = chunk[:space].rfind('-')
                    if h > 0 and any(c != '-' for c in chunk[:h]):
                        end = h + 1
                cur.append(chunk[:end])
                chunks[-1] = chunk[end:]
            elif not cur:
                cur.append(chunks.pop())
            size = sum(len(c) for c in cur)
        if cur and cur[-1].strip() == '':
            cur.pop()
        if cur:
            lines.append(indent + ''.join(cur))
    return lines

def shorten(text, width, mark):
    if len(mark.lstrip()) > width:
        raise ValueError('placeholder too large for max width')
    text = ' '.join(text.split())
    chunks = native_chunks(text, True)
    if width <= 0:
        raise ValueError(f'invalid width {width} (must be > 0)')
    if len(text) <= width:
        return text
    cur = []
    size = 0
    for c in chunks:
        if size + len(c) > width:
            if len(c) > width and width - size > 0:
                end = width - size
                h = c[:end].rfind('-')
                if h > 0 and any(x != '-' for x in c[:h]):
                    end = h + 1
                cur.append(c[:end])
                size += end
            break
        cur.append(c)
        size += len(c)
    if cur and cur[-1].strip() == '':
        size -= len(cur[-1])
        cur.pop()
    while cur:
        if cur[-1].strip() and size + len(mark) <= width:
            cur.append(mark)
            return ''.join(cur)
        size -= len(cur[-1])
        cur.pop()
    return mark.lstrip()

def dedent(text):
    lines = text.split('\n')
    margin = None
    for line in lines:
        rest = line.lstrip(' \t')
        if not rest:
            continue
        lead = line[:len(line) - len(rest)]
        if margin is None:
            margin = lead
        else:
            n = 0
            while n < len(margin) and n < len(lead) and margin[n] == lead[n]:
                n += 1
            margin = margin[:n]
    cut = len(margin) if margin is not None else 0
    return '\n'.join([line[cut:] if line.strip(' \t') else '' for line in lines])

def indent(text, prefix):
    return ''.join([prefix + line if line.strip() else line for line in text.splitlines(True)])

def shell_split(s, comments):
    out = []
    word = ''
    some = False
    quote = ''
    i = 0
    while i < len(s):
        c = s[i]
        i += 1
        if quote == "'":
            if c == "'":
                quote = ''
            else:
                word += c
        elif quote == '"':
            if c == '"':
                quote = ''
            elif c == '\\':
                if i >= len(s):
                    raise ValueError('No escaped character')
                if s[i] not in '"\\':
                    word += c
                word += s[i]
                i += 1
            else:
                word += c
        elif c in ' \t\r\n':
            if some:
                out.append(word)
            word = ''
            some = False
        elif c == '#' and comments:
            while i < len(s) and s[i] != '\n':
                i += 1
        elif c in '"\'':
            quote = c
            some = True
        elif c == '\\':
            if i >= len(s):
                raise ValueError('No escaped character')
            word += s[i]
            some = True
            i += 1
        else:
            word += c
            some = True
    if quote:
        raise ValueError('No closing quotation')
    if some:
        out.append(word)
    return out

def shell_quote(s):
    if not s:
        return "''"
    if all(c.isascii() and c.isalnum() or c in '_@%+=:,./-' for c in s):
        return s
    return "'" + s.replace("'", "'\"'\"'") + "'"

def dict_row_any(d, fields, fill): return [d.get(f, fill) for f in fields]
def dict_row(d, fields, fill):
    for k in d:
        if k not in fields:
            raise ValueError('dict contains fields not in fieldnames: ' + ', '.join([repr(x) for x in d if x not in fields]))
    return [d.get(f, fill) for f in fields]
'''

# io.StringIO used for writing.
BUFFER = '''
class C:
    def __init__(self):
        self.parts = []
    def write(self, s):
        self.parts.append(s)
        return len(s)
    def getvalue(self):
        return ''.join(self.parts)
    def writelines(self, xs):
        for x in xs:
            self.parts.append(x)
    def flush(self):
        pass
    def close(self):
        pass
'''
