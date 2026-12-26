"""bytes, bytearray, hashlib, zlib.crc32 and base64, written in Python over lists of numbers.

A program that uses them gets these classes and functions as its own, and they are compiled with it.
"""
import ast

from classes import at
from library import placed
from types_ import Refused, place

COMMON = '''
def __init__(self, xs): self.xs = xs
def __len__(self): return len(self.xs)
def __iter__(self): return iter(self.xs)
def __bool__(self): return len(self.xs) > 0
def slice_(self, a, b, c): return KIND(self.xs[a:b:c])
def __add__(self, o): return KIND(self.xs + o.xs)
def __mul__(self, n): return KIND(self.xs * n)
def __rmul__(self, n): return KIND(self.xs * n)
def __contains__(self, x):
    if isinstance(x, int):
        if not 0 <= x < 256: raise ValueError('byte must be in range(0, 256)')
        return x in self.xs
    return self.find(x) >= 0
def hex(self, sep=''): return sep.join([f'{b:02x}' for b in self.xs])
def decode(self, encoding='utf-8', errors='strict'): return octets_text(self.xs, encoding, errors)
def find(self, x, start=0, end=None):
    xs = [x] if isinstance(x, int) else x.xs
    n = len(self.xs) if end is None else min(end, len(self.xs)) if end >= 0 else len(self.xs) + end
    if start < 0: start = max(0, start + len(self.xs))
    return native_ofind(self.xs, xs, start, n)
def index(self, x, start=0):
    i = self.find(x, start)
    if i < 0: raise ValueError('subsection not found')
    return i
def rfind(self, x, start=0, end=None):
    xs = [x] if isinstance(x, int) else x.xs
    n = len(self.xs) if end is None else min(end, len(self.xs)) if end >= 0 else len(self.xs) + end
    if start < 0: start = max(0, start + len(self.xs))
    i = n - len(xs)
    while i >= start:
        if native_ofind(self.xs, xs, i, i + len(xs)) == i: return i
        i -= 1
    return -1
def rindex(self, x):
    i = self.rfind(x)
    if i < 0: raise ValueError('subsection not found')
    return i
def partition(self, sep):
    i = self.find(sep)
    if i < 0: return KIND(self.xs[:]), KIND([]), KIND([])
    return KIND(self.xs[:i]), KIND(sep.xs[:]), KIND(self.xs[i + len(sep.xs):])
def rpartition(self, sep):
    i = self.rfind(sep)
    if i < 0: return KIND([]), KIND([]), KIND(self.xs[:])
    return KIND(self.xs[:i]), KIND(sep.xs[:]), KIND(self.xs[i + len(sep.xs):])
def splitlines(self, keepends=False):
    out = []
    i = last = 0
    n = len(self.xs)
    while i < n:
        b = self.xs[i]
        i += 1
        if b != 10 and b != 13: continue
        end = i - 1
        if b == 13 and i < n and self.xs[i] == 10: i += 1
        out.append(KIND(self.xs[last:i if keepends else end]))
        last = i
    if last < n: out.append(KIND(self.xs[last:]))
    return out
def isdigit(self): return len(self.xs) > 0 and all([48 <= b <= 57 for b in self.xs])
def isspace(self): return len(self.xs) > 0 and all([b == 32 or 9 <= b <= 13 for b in self.xs])
def isalpha(self): return len(self.xs) > 0 and all([65 <= b <= 90 or 97 <= b <= 122 for b in self.xs])
def isalnum(self): return len(self.xs) > 0 and all([48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122 for b in self.xs])
def removeprefix(self, x): return KIND(self.xs[len(x.xs):] if self.startswith(x) else self.xs[:])
def removesuffix(self, x): return KIND(self.xs[:len(self.xs) - len(x.xs)] if self.endswith(x) else self.xs[:])
def count(self, x):
    xs = [x] if isinstance(x, int) else x.xs
    if not xs: return len(self.xs) + 1
    n, i = 0, native_ofind(self.xs, xs, 0, len(self.xs))
    while i >= 0:
        n += 1
        i = native_ofind(self.xs, xs, i + len(xs), len(self.xs))
    return n
def startswith(self, x): return self.xs[:len(x.xs)] == x.xs
def endswith(self, x): return len(x.xs) <= len(self.xs) and self.xs[len(self.xs) - len(x.xs):] == x.xs
def join(self, parts):
    out = []
    first = True
    for p in parts:
        if not first: out.extend(self.xs)
        first = False
        out.extend(p.xs)
    return KIND(out)
def split(self, sep=None, maxsplit=-1):
    if sep is None: return self.words_(maxsplit)
    if not sep.xs: raise ValueError('empty separator')
    out = []
    last = 0
    i = native_ofind(self.xs, sep.xs, 0, len(self.xs))
    while i >= 0 and (maxsplit < 0 or len(out) < maxsplit):
        out.append(KIND(self.xs[last:i]))
        last = i + len(sep.xs)
        i = native_ofind(self.xs, sep.xs, last, len(self.xs))
    out.append(KIND(self.xs[last:]))
    return out
def words_(self, most):
    out = []
    i, n = 0, len(self.xs)
    while True:
        while i < n and (self.xs[i] == 32 or 9 <= self.xs[i] <= 13): i += 1
        if i >= n: return out
        if most >= 0 and len(out) >= most:
            out.append(KIND(self.xs[i:]))
            return out
        last = i
        while i < n and not (self.xs[i] == 32 or 9 <= self.xs[i] <= 13): i += 1
        out.append(KIND(self.xs[last:i]))
def replace(self, a, b): return KIND(octets_replace(self.xs, a.xs, b.xs))
def rjust(self, n, fill): return KIND(fill.xs * max(0, n - len(self.xs)) + self.xs)
def ljust(self, n, fill): return KIND(self.xs + fill.xs * max(0, n - len(self.xs)))
def upper(self): return KIND([b - 32 if 97 <= b <= 122 else b for b in self.xs])
def lower(self): return KIND([b + 32 if 65 <= b <= 90 else b for b in self.xs])
def strip(self, x=None): return KIND(octets_strip(self.xs, True, True) if x is None else octets_strip_these(self.xs, x.xs, True, True))
def lstrip(self, x=None): return KIND(octets_strip(self.xs, True, False) if x is None else octets_strip_these(self.xs, x.xs, True, False))
def rstrip(self, x=None): return KIND(octets_strip(self.xs, False, True) if x is None else octets_strip_these(self.xs, x.xs, False, True))
def __eq__(self, o): return isinstance(o, (bytes, bytearray)) and self.xs == o.xs
def __lt__(self, o): return self.xs < o.xs
def __le__(self, o): return self.xs <= o.xs
def __gt__(self, o): return self.xs > o.xs
def __ge__(self, o): return self.xs >= o.xs
'''

FIXED = '''
def __hash__(self): return hash(tuple(self.xs))
def __getitem__(self, i):
    if not -len(self.xs) <= i < len(self.xs): raise IndexError('index out of range')
    return self.xs[i]
def __repr__(self): return octets_repr(self.xs)
'''

ARRAY = '''
def __getitem__(self, i):
    if not -len(self.xs) <= i < len(self.xs): raise IndexError('bytearray index out of range')
    return self.xs[i]
def __setitem__(self, i, b):
    if not -len(self.xs) <= i < len(self.xs): raise IndexError('bytearray index out of range')
    if not 0 <= b < 256: raise ValueError('byte must be in range(0, 256)')
    self.xs[i] = b
def del_slice_(self, a, b, c): del self.xs[a:b:c]
def __delitem__(self, i):
    if not -len(self.xs) <= i < len(self.xs): raise IndexError('bytearray index out of range')
    del self.xs[i]
def set_slice_(self, a, b, c, xs): self.xs[a:b:c] = octets_of(xs)
def __repr__(self): return f'bytearray({octets_repr(self.xs)})'
def append(self, b):
    if not 0 <= b < 256: raise ValueError('byte must be in range(0, 256)')
    self.xs.append(b)
def extend(self, more): self.xs.extend(octets_of(more))
def __iadd__(self, more):
    self.xs.extend(octets_of(more))
    return self
def pop(self, i=-1):
    if not self.xs: raise IndexError('pop from empty bytearray')
    if not -len(self.xs) <= i < len(self.xs): raise IndexError('pop index out of range')
    return self.xs.pop(i)
def insert(self, i, b):
    if not 0 <= b < 256: raise ValueError('byte must be in range(0, 256)')
    self.xs.insert(i, b)
def reverse(self): self.xs.reverse()
def clear(self): self.xs.clear()
def copy(self): return bytearray(self.xs[:])
'''

# name -> (source, names it needs)
PARTS = {
    "bytes": (None, ["octets_text", "octets_repr", "octets_replace", "octets_strip", "bytearray", "octets_of"]),
    "bytearray": (None, ["bytes"]),
    "octets_of": ('''
def octets_of(x):
    if isinstance(x, (bytes, bytearray)): return x.xs[:]
    out = []
    for b in x:
        if not 0 <= b < 256: raise ValueError('bytes must be in range(0, 256)' if KIND else 'byte must be in range(0, 256)')
        out.append(b)
    return out
'''.replace(" if KIND else 'byte must be in range(0, 256)'", ""), ["bytes"]),
    "octets_from": ('''
def octets_from(x):
    if isinstance(x, int):
        if x < 0: raise ValueError('negative count')
        return [0] * x
    return octets_of(x)
''', ["octets_of"]),
    "octets_repr": ('''
def octets_repr(xs):
    q = '"' if 39 in xs and 34 not in xs else "'"
    out = ['b', q]
    for b in xs:
        if b == 92: out.append('\\\\\\\\')
        elif b == 9: out.append('\\\\t')
        elif b == 10: out.append('\\\\n')
        elif b == 13: out.append('\\\\r')
        elif chr(b) == q: out.append('\\\\' + q)
        elif 32 <= b < 127: out.append(chr(b))
        else: out.append(f'\\\\x{b:02x}')
    out.append(q)
    return ''.join(out)
''', []),
    "octets_replace": ('''
def octets_replace(xs, a, b):
    out = []
    if not a:
        for x in xs:
            out.extend(b)
            out.append(x)
        out.extend(b)
        return out
    last, i = 0, native_ofind(xs, a, 0, len(xs))
    while i >= 0:
        out.extend(xs[last:i])
        out.extend(b)
        last = i + len(a)
        i = native_ofind(xs, a, last, len(xs))
    out.extend(xs[last:])
    return out
''', []),
    "octets_strip": ('''
def octets_strip(xs, left, right):
    i, j = 0, len(xs)
    while left and i < j and (xs[i] == 32 or 9 <= xs[i] <= 13): i += 1
    while right and i < j and (xs[j - 1] == 32 or 9 <= xs[j - 1] <= 13): j -= 1
    return xs[i:j]
def octets_strip_these(xs, these, left, right):
    i, j = 0, len(xs)
    while left and i < j and xs[i] in these: i += 1
    while right and i < j and xs[j - 1] in these: j -= 1
    return xs[i:j]
''', []),
    "octets_name": ('''
def octets_name(encoding):
    e = encoding.lower().replace('_', '-')
    if e in ('utf-8', 'utf8'): return 'utf-8'
    if e in ('ascii', 'us-ascii'): return 'ascii'
    if e in ('latin-1', 'latin1', 'iso-8859-1'): return 'latin-1'
    if e in ('unicode-escape', 'unicodeescape'): return 'unicode_escape'
    if e[:2] in ('ut', 'cp', 'is', 'wi', 'ma', 'bi', 'gb', 'eu', 'sh', 'ko', 'ra', 'hz', 'jo', 'pt', 'ti', 'id', 'pu', 'mb', 'oe', 'ib', 'cs', '43', '64', 'he', 'ba', 'ro', 'qu', 'uu', 'zl', 'bz', 'l1', 'la', 'gr', 'ar', 'cy', 'u8', 'sj', 'ks', 'an', 'as'): native_stop('this text encoding is not supported by the experiment')
    raise LookupError(f'unknown encoding: {encoding}')
''', []),
    "octets_encode": ('''
def octets_encode(text, encoding='utf-8', errors='strict'):
    e = octets_name(encoding)
    out = []
    if e == 'unicode_escape': native_stop('this text encoding is not supported by the experiment')
    if native_ofits(text, e): return bytes(native_obytes(text, e))
    top = 128 if e == 'ascii' else 256
    for i, ch in enumerate(text):
        c = ord(ch)
        if c < 128: out.append(c)
        elif e != 'utf-8':
            if c < top: out.append(c)
            elif errors == 'ignore': pass
            elif errors == 'replace': out.append(63)
            elif errors in ('backslashreplace', 'xmlcharrefreplace'):
                esc = f'&#{c};' if errors[0] == 'x' else f'\\\\x{c:02x}' if c < 256 else f'\\\\u{c:04x}' if c < 65536 else f'\\\\U{c:08x}'
                out += [ord(y) for y in esc]
            elif errors != 'strict': native_stop('this way to handle encoding errors is not supported by the experiment')
            else:
                j = i + 1
                while j < len(text) and ord(text[j]) >= top: j += 1
                esc = f'\\\\x{c:02x}' if c < 256 else f'\\\\u{c:04x}' if c < 65536 else f'\\\\U{c:08x}'
                if j == i + 1: raise UnicodeEncodeError(f"'{e}' codec can't encode character '{esc}' in position {i}: ordinal not in range({top})")
                raise UnicodeEncodeError(f"'{e}' codec can't encode characters in position {i}-{j - 1}: ordinal not in range({top})")
        elif c < 2048: out += [192 + c // 64, 128 + c % 64]
        elif c < 65536: out += [224 + c // 4096, 128 + c // 64 % 64, 128 + c % 64]
        else: out += [240 + c // 262144, 128 + c // 4096 % 64, 128 + c // 64 % 64, 128 + c % 64]
    return bytes(out)
''', ["octets_name", "bytes"]),
    "octets_text": ('''
def octets_text(xs, encoding, errors):
    e = octets_name(encoding)
    if e != 'unicode_escape':
        whole = native_otext(xs, e)
        if whole is not None: return whole
    out = []
    i, n = 0, len(xs)
    if e == 'unicode_escape':
        plain = {92: '\\\\', 39: "'", 34: '"', 97: '\\x07', 98: '\\x08', 102: '\\x0c', 110: '\\n', 114: '\\r', 116: '\\t', 118: '\\x0b', 10: ''}
        while i < n:
            b = xs[i]
            i += 1
            if b != 92:
                out.append(chr(b))
                continue
            if i == n:
                if errors != 'strict': native_stop('this way to handle decoding errors is not supported by the experiment')
                raise UnicodeDecodeError(f"'unicodeescape' codec can't decode byte 0x5c in position {i - 1}: \\\\ at end of string")
            b = xs[i]
            i += 1
            if b in plain:
                out.append(plain[b])
            elif 48 <= b < 56:
                c, k = b - 48, 1
                while k < 3 and i < n and 48 <= xs[i] < 56:
                    c, k, i = c * 8 + xs[i] - 48, k + 1, i + 1
                out.append(chr(c))
            elif b in (120, 117, 85):
                size = 2 if b == 120 else 4 if b == 117 else 8
                c, k = 0, 0
                while k < size and i + k < n and chr(xs[i + k]) in '0123456789abcdefABCDEF':
                    c, k = c * 16 + int(chr(xs[i + k]), 16), k + 1
                if k < size or c > 1114111:
                    if errors != 'strict': native_stop('this way to handle decoding errors is not supported by the experiment')
                    why = 'illegal Unicode character' if k == size else f"truncated \\\\{chr(b)}{'X' * size} escape"
                    raise UnicodeDecodeError(f"'unicodeescape' codec can't decode bytes in position {i - 2}-{i + k - 1}: {why}")
                out.append(chr(c))
                i += size
            elif b == 78:
                native_stop('named characters in unicode_escape are not supported by the experiment')
            else:
                out.append('\\\\' + chr(b))
        return ''.join(out)
    while i < n:
        b = xs[i]
        if b < 128 or e == 'latin-1':
            out.append(chr(b))
            i += 1
            continue
        why = 'ordinal not in range(128)'
        size = 1
        if e == 'utf-8':
            need = 1 if 194 <= b < 224 else 2 if 224 <= b < 240 else 3 if 240 <= b < 245 else 0
            why = 'invalid start byte'
            if need:
                low = 160 if b == 224 else 144 if b == 240 else 128
                high = 159 if b == 237 else 143 if b == 244 else 191
                c = b - (192 if need == 1 else 224 if need == 2 else 240)
                k = 1
                while k <= need and i + k < n and low <= xs[i + k] <= high:
                    c = c * 64 + xs[i + k] - 128
                    low, high = 128, 191
                    k += 1
                if k > need:
                    out.append(chr(c))
                    i += k
                    continue
                size = k
                why = 'unexpected end of data' if i + k >= n else 'invalid continuation byte'
        if errors == 'strict':
            if size == 1: raise UnicodeDecodeError(f"'{e}' codec can't decode byte 0x{b:02x} in position {i}: {why}")
            raise UnicodeDecodeError(f"'{e}' codec can't decode bytes in position {i}-{i + size - 1}: {why}")
        if errors == 'backslashreplace': out.append(''.join([f'\\\\x{y:02x}' for y in xs[i:i + size]]))
        elif errors not in ('replace', 'ignore'): native_stop('this way to handle decoding errors is not supported by the experiment')
        if errors == 'replace': out.append('\\ufffd')
        i += size
    return ''.join(out)
''', ["octets_name"]),
    "octets_fromhex": ('''
def octets_fromhex(text):
    out = []
    i = 0
    while i < len(text):
        if text[i] in ' \\t\\n\\r\\x0b\\x0c':
            i += 1
            continue
        a = '0123456789abcdef'.find(text[i].lower())
        if a < 0: raise ValueError(f'non-hexadecimal number found in fromhex() arg at position {i}')
        b = '0123456789abcdef'.find(text[i + 1].lower()) if i + 1 < len(text) else -1
        if b < 0: raise ValueError(ODD if i + 1 >= len(text) else f'non-hexadecimal number found in fromhex() arg at position {i + 1}')
        out.append(a * 16 + b)
        i += 2
    return out
''', []),
    "octets_number": ('''
def octets_number(xs, order='big', signed=False):
    if order != 'big' and order != 'little': raise ValueError("byteorder must be either 'little' or 'big'")
    n = 0
    if len(xs) > 16: n = int(''.join([f'{b:02x}' for b in (xs if order == 'big' else xs[::-1])]), 16)
    else:
        for b in (xs if order == 'big' else xs[::-1]): n = n * 256 + b
    if signed and xs and n >= 256 ** len(xs) // 2: n -= 256 ** len(xs)
    return n
''', []),
    "octets_slice": ('''
def octets_slice(x, a, b, c):
    if isinstance(x, (bytes, bytearray)): return x[a:b:c]
    return x[a:b:c]
''', ["bytes", "bytearray"]),
    "octets_item": ('''
def octets_item(x, i):
    if isinstance(x, (bytes, bytearray)): return x[i]
    return x[i]
''', ["bytes", "bytearray"]),
    "octets_io": ('''
class OctetsIO:
    def __init__(self, data=None):
        self.xs_, self.at_, self.closed = data.xs[:] if data is not None else [], 0, False
    def read(self, size=-1):
        n = len(self.xs_) if size is None or size < 0 else self.at_ + size
        part = self.xs_[self.at_:n]
        self.at_ += len(part)
        return bytes(part)
    def readline(self):
        i = self.at_
        while i < len(self.xs_) and self.xs_[i] != 10: i += 1
        return self.read(i + 1 - self.at_)
    def write(self, data):
        if self.at_ > len(self.xs_): self.xs_ += [0] * (self.at_ - len(self.xs_))
        if self.at_ == len(self.xs_): self.xs_ += data.xs
        else: self.xs_[self.at_:self.at_ + len(data)] = data.xs
        self.at_ += len(data)
        return len(data)
    def getvalue(self): return bytes(self.xs_[:])
    def tell(self): return self.at_
    def seek(self, at, whence=0):
        if whence == 0 and at < 0: raise ValueError(f'negative seek value {at}')
        self.at_ = max(0, at if whence == 0 else self.at_ + at if whence == 1 else len(self.xs_) + at)
        return self.at_
    def truncate(self, size=None):
        n = self.at_ if size is None else size
        self.xs_ = self.xs_[:n]
        return n
    def close(self): self.closed = True
    def __enter__(self): return self
    def __exit__(self, a, b, c): self.closed = True
''', ["bytes"]),
    "octets_whole": ('''
def octets_whole(x, base=10):
    if not isinstance(x, (bytes, bytearray)): return int(x, base) if isinstance(x, str) else int(x)
    try: return int(''.join([chr(b) if b < 128 else '?' for b in x.xs]), base)
    except ValueError: raise ValueError(f"invalid literal for int() with base {base}: {bytes(x.xs)!r}") from None
''', ["bytes", "bytearray"]),
    "octets_int": ('''
def octets_int(n, size=1, order='big', signed=False):
    if order != 'big' and order != 'little': raise ValueError("byteorder must be either 'little' or 'big'")
    if size < 0: raise ValueError('length argument must be non-negative')
    top = 256 ** size
    if n < 0 and not signed: raise OverflowError("can't convert negative int to unsigned")
    if n >= top or signed and not -(top // 2) <= n < max(1, top // 2): raise OverflowError('int too big to convert')
    out = []
    n %= top
    if size > 16:
        digits = [ord(c) - 48 if c < 'a' else ord(c) - 87 for c in f'{n:0{2 * size}x}']
        out = [digits[i] * 16 + digits[i + 1] for i in range(0, 2 * size, 2)]
        return bytes(out if order == 'big' else out[::-1])
    for _ in range(size):
        out.append(n % 256)
        n //= 256
    return bytes(out if order == 'little' else out[::-1])
''', ["bytes"]),
    "octets_crc32": ('''
OCTETS_CRC = []
def octets_crc32(data, crc=0):
    if not OCTETS_CRC:
        for i in range(256):
            c = i
            for _ in range(8): c = c >> 1 ^ 0xEDB88320 if c & 1 else c >> 1
            OCTETS_CRC.append(c)
    crc ^= 0xFFFFFFFF
    for b in data.xs: crc = OCTETS_CRC[(crc ^ b) & 255] ^ crc >> 8
    return crc ^ 0xFFFFFFFF
''', ["bytes"]),
    "octets_adler32": ('''
def octets_adler32(data, value=1):
    a, b = value & 65535, value >> 16
    for x in data.xs:
        a = (a + x) % 65521
        b = (b + a) % 65521
    return b << 16 | a
''', ["bytes"]),
    "octets_b64": ('''
def octets_b64(data, url=False):
    table = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789' + ('-_' if url else '+/')
    out = []
    xs = data.xs
    for i in range(0, len(xs), 3):
        part = xs[i:i + 3]
        n = 0
        for b in part + [0] * (3 - len(part)): n = n * 256 + b
        for k in range(4): out.append(61 if k > len(part) else ord(table[n >> 18 - 6 * k & 63]))
    return bytes(out)
''', ["bytes"]),
    "octets_unb64": ('''
def octets_unb64(data, url=False):
    table = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
    xs = [ord(c) for c in data] if isinstance(data, str) else data.xs
    out = []
    n = have = pads = 0
    for x in xs:
        if x == 61:
            if have >= 2 and have + pads + 1 >= 4: return bytes(octets_last64(out, n, have))
            pads += 1
            continue
        c = '/' if url and x == 95 else '+' if url and x == 45 else chr(x)
        v = table.find(c)
        if v < 0: continue
        pads = 0
        n = n * 64 + v
        have += 1
        if have == 4:
            out += [n >> 16, n >> 8 & 255, n & 255]
            n = have = 0
    if have == 1: raise ValueError(f'Invalid base64-encoded string: number of data characters ({len(out) // 3 * 4 + 1}) cannot be 1 more than a multiple of 4')
    if have: raise ValueError('Incorrect padding')
    return bytes(out)
def octets_last64(out, n, have):
    if have == 2: return out + [n >> 4]
    return out + [n >> 10, n >> 2 & 255]
''', ["bytes"]),
    "octets_hash": ('''
class OctetsHash:
    def __init__(self, name, data):
        self.name = name
        self.xs = data.xs[:]
        self.digest_size = {'md5': 16, 'sha1': 20, 'sha224': 28, 'sha256': 32, 'sha384': 48, 'sha512': 64}[name]
        self.block_size = 128 if self.digest_size > 32 else 64
    def update(self, data): self.xs.extend(data.xs)
    def copy(self): return OctetsHash(self.name, self)
    def digest(self):
        if self.name == 'md5': return bytes(octets_md5(self.xs))
        if self.name == 'sha1': return bytes(octets_sha1(self.xs))
        return bytes(octets_sha2(self.xs, 64 if self.block_size == 128 else 32, self.digest_size))
    def hexdigest(self): return self.digest().hex()
def octets_padded(xs, block, order):
    size = 8 if block == 64 else 16
    return xs + [128] + [0] * ((-len(xs) - 1 - size) % block) + octets_int(len(xs) * 8, size, order).xs
def octets_md5(xs):
    M = 0xFFFFFFFF
    turns = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
    keys = [KEYS]
    h = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476]
    p = octets_padded(xs, 64, 'little')
    for at in range(0, len(p), 64):
        w = [p[i] | p[i + 1] << 8 | p[i + 2] << 16 | p[i + 3] << 24 for i in range(at, at + 64, 4)]
        a, b, c, d = h
        for i in range(64):
            if i < 16: f, g = b & c | (b ^ M) & d, i
            elif i < 32: f, g = d & b | (d ^ M) & c, (5 * i + 1) % 16
            elif i < 48: f, g = b ^ c ^ d, (3 * i + 5) % 16
            else: f, g = c ^ (b | d ^ M), 7 * i % 16
            f = f + a + keys[i] + w[g] & M
            a, d, c, b = d, c, b, b + (f << turns[i] | f >> 32 - turns[i]) & M
        h = [h[0] + a & M, h[1] + b & M, h[2] + c & M, h[3] + d & M]
    return [x >> s & 255 for x in h for s in (0, 8, 16, 24)]
def octets_sha1(xs):
    M = 0xFFFFFFFF
    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
    p = octets_padded(xs, 64, 'big')
    for at in range(0, len(p), 64):
        w = [p[i] << 24 | p[i + 1] << 16 | p[i + 2] << 8 | p[i + 3] for i in range(at, at + 64, 4)]
        for i in range(16, 80):
            x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]
            w.append((x << 1 | x >> 31) & M)
        a, b, c, d, e = h
        for i in range(80):
            if i < 20: f, k = b & c | (b ^ M) & d, 0x5A827999
            elif i < 40: f, k = b ^ c ^ d, 0x6ED9EBA1
            elif i < 60: f, k = b & c | b & d | c & d, 0x8F1BBCDC
            else: f, k = b ^ c ^ d, 0xCA62C1D6
            a, b, c, d, e = (a << 5 | a >> 27) + f + e + k + w[i] & M, a, (b << 30 | b >> 2) & M, c, d
        h = [h[0] + a & M, h[1] + b & M, h[2] + c & M, h[3] + d & M, h[4] + e & M]
    return [x >> s & 255 for x in h for s in (24, 16, 8, 0)]
def octets_primes(n):
    out = []
    k = 2
    while len(out) < n:
        if all(k % p for p in out): out.append(k)
        k += 1
    return out
def octets_root(n, k):
    lo, hi = 0, 1 << n.bit_length() // k + 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if mid ** k <= n: lo = mid
        else: hi = mid - 1
    return lo
def octets_sha2(xs, bits, size):
    M = (1 << bits) - 1
    rounds = 64 if bits == 32 else 80
    ps = octets_primes(rounds)
    keys = [octets_root(p << 3 * bits, 3) & M for p in ps]
    h = [octets_root(p << 2 * bits, 2) & M for p in ps[:8]]
    if size == 28: h = [octets_root(p << 128, 2) & M for p in ps[8:16]]
    if size == 48: h = [octets_root(p << 128, 2) & M for p in ps[8:16]]
    s = [7, 18, 3, 17, 19, 10, 6, 11, 25, 2, 13, 22] if bits == 32 else [1, 8, 7, 19, 61, 6, 14, 18, 41, 28, 34, 39]
    step = bits // 8
    p = octets_padded(xs, bits * 2, 'big')
    for at in range(0, len(p), bits * 2):
        w = [octets_number(p[i:i + step]) for i in range(at, at + bits * 2, step)]
        for i in range(16, rounds):
            x, y = w[i - 15], w[i - 2]
            p0 = (x >> s[0] | x << bits - s[0]) ^ (x >> s[1] | x << bits - s[1]) ^ x >> s[2]
            p1 = (y >> s[3] | y << bits - s[3]) ^ (y >> s[4] | y << bits - s[4]) ^ y >> s[5]
            w.append(w[i - 16] + (p0 & M) + w[i - 7] + (p1 & M) & M)
        a, b, c, d, e, f, g, q = h
        for i in range(rounds):
            r1 = ((e >> s[6] | e << bits - s[6]) ^ (e >> s[7] | e << bits - s[7]) ^ (e >> s[8] | e << bits - s[8])) & M
            r0 = ((a >> s[9] | a << bits - s[9]) ^ (a >> s[10] | a << bits - s[10]) ^ (a >> s[11] | a << bits - s[11])) & M
            t = q + r1 + (e & f ^ (e ^ M) & g) + keys[i] + w[i] & M
            q, g, f, e, d, c, b, a = g, f, e, d + t & M, c, b, a, t + r0 + (a & b ^ a & c ^ b & c) & M
        h = [x + y & M for x, y in zip(h, [a, b, c, d, e, f, g, q])]
    return [x >> k & 255 for x in h for k in range(bits - 8, -1, -8)][:size]
''', ["bytes", "octets_int", "octets_number"]),
    "octets_blake": ('''
class OctetsBlake:
    def __init__(self, name, data, digest_size=None, key=None):
        self.name = name
        self.block_size = 128 if name == 'blake2b' else 64
        top = self.block_size // 2
        self.digest_size = top if digest_size is None else digest_size
        self.keyed = len(key.xs) if key is not None else 0
        if not 1 <= self.digest_size <= top: raise ValueError(f"digest_size must be between 1 and {top} bytes")
        if self.keyed > top: raise ValueError(f"maximum key length is {top} bytes")
        self.xs = data.xs[:]
        if key is not None and self.keyed: self.xs = key.xs + [0] * (self.block_size - self.keyed) + self.xs
    def update(self, data): self.xs.extend(data.xs)
    def copy(self):
        other = OctetsBlake(self.name, self, self.digest_size)
        other.keyed = self.keyed
        return other
    def digest(self): return bytes(octets_blake2(self.xs, self.block_size // 2, self.digest_size, self.keyed))
    def hexdigest(self): return self.digest().hex()
def octets_blake2(xs, bits, size, keyed):
    M = (1 << bits) - 1
    step = bits // 8
    r1, r2, r3, r4 = (32, 24, 16, 63) if bits == 64 else (16, 12, 8, 7)
    begin = [octets_root(p << 2 * bits, 2) & M for p in octets_primes(8)]
    h = begin[:]
    h[0] ^= 16842752 ^ keyed << 8 ^ size
    order = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3], [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4], [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8], [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13], [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9], [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11], [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10], [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5], [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0]]
    mixes = [[0, 4, 8, 12], [1, 5, 9, 13], [2, 6, 10, 14], [3, 7, 11, 15], [0, 5, 10, 15], [1, 6, 11, 12], [2, 7, 8, 13], [3, 4, 9, 14]]
    whole = 2 * bits
    n = max(1, -(-len(xs) // whole))
    for k in range(n):
        done = min(len(xs), (k + 1) * whole)
        part = xs[k * whole:done] + [0] * ((k + 1) * whole - done)
        m = [octets_number(part[i:i + step], 'little') for i in range(0, whole, step)]
        v = h + begin
        v[12] ^= done & M
        v[13] ^= done >> bits
        if k == n - 1: v[14] ^= M
        for i in range(12 if bits == 64 else 10):
            s = order[i % 10]
            for j in range(8):
                a, b, c, d = mixes[j]
                v[a] = v[a] + v[b] + m[s[2 * j]] & M
                x = v[d] ^ v[a]
                v[d] = (x >> r1 | x << bits - r1) & M
                v[c] = v[c] + v[d] & M
                x = v[b] ^ v[c]
                v[b] = (x >> r2 | x << bits - r2) & M
                v[a] = v[a] + v[b] + m[s[2 * j + 1]] & M
                x = v[d] ^ v[a]
                v[d] = (x >> r3 | x << bits - r3) & M
                v[c] = v[c] + v[d] & M
                x = v[b] ^ v[c]
                v[b] = (x >> r4 | x << bits - r4) & M
        h = [h[i] ^ v[i] ^ v[i + 8] for i in range(8)]
    return [x >> k & 255 for x in h for k in range(0, bits, 8)][:size]
''', ["bytes", "octets_hash", "octets_number"]),
}


def part(k):
    import math
    import sys
    text = PARTS[k][0]
    if k in ("bytes", "bytearray"):
        body = (COMMON.replace("KIND", k) + (FIXED if k == "bytes" else ARRAY)).strip("\n")
        return f"class {k}:\n" + "\n".join("    " + x for x in body.split("\n"))
    odd = "'fromhex() arg must contain an even number of hexadecimal digits'" if sys.version_info >= (3, 14) else "f'non-hexadecimal number found in fromhex() arg at position {len(text)}'"
    return text.replace("KEYS", ", ".join(str(int(abs(math.sin(i + 1)) * 2 ** 32)) for i in range(64))).replace("ODD", odd)


HASHES = ("md5", "sha1", "sha224", "sha256", "sha384", "sha512")


class Octets:
    def __init__(self, module):
        self.module = module
        self.mods, self.froms, self.need = {}, {}, []
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name: a.name for a in s.names})
            elif isinstance(s, ast.ImportFrom):
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})
        self.stored = {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)} | {n.name for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

    def full(self, n):
        if isinstance(n, ast.Name):
            return self.froms.get(n.id, None if n.id in self.stored else n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            return f"{self.mods.get(n.value.id, n.value.id if n.value.id in ('int', 'bytes', 'bytearray') else '?')}.{n.attr}"
        return None

    def call(self, f, n, *args, keywords=()):
        if f not in self.need:
            self.need.append(f)
        f = {"octets_hash": "OctetsHash", "octets_blake": "OctetsBlake"}.get(f, f)
        return at(ast.Call(ast.Name(f, ast.Load()), list(args), list(keywords)), n)

    def stream(self, n):
        if "octets_io" not in self.need:
            self.need.append("octets_io")
        return at(ast.Name("OctetsIO", ast.Load()), n)

    def run(self):
        this = self
        hints = {h[1:] for h in self.module.hints if h[0] == "method:str.encode"}
        mixed = {h[1:] for h in self.module.hints if h[0] == "a part of bytes or something else"}
        numbers = {h[1:] for h in self.module.hints if h[0] == "a number from bytes"}

        class Do(ast.NodeTransformer):
            def visit_Constant(self, n):
                if isinstance(n.value, bytes):
                    return this.call("bytes", n, at(ast.List([ast.Constant(b) for b in n.value], ast.Load()), n))
                return n

            def visit_Name(self, n):
                if this.full(n) == "io.BytesIO" and isinstance(n.ctx, ast.Load):
                    return this.stream(n)
                if n.id in ("bytes", "bytearray") and this.full(n) == n.id and n.id not in this.need:
                    this.need.append(n.id)
                return n

            def visit_Attribute(self, n):
                self.generic_visit(n)
                return this.stream(n) if this.full(n) == "io.BytesIO" else n

            def visit_Subscript(self, n):
                spot = place(n)
                self.generic_visit(n)
                if spot not in mixed or not isinstance(n.ctx, ast.Load):
                    return n
                if isinstance(n.slice, ast.Slice):
                    return this.call("octets_slice", n, n.value, *(x or at(ast.Constant(None), n) for x in (n.slice.lower, n.slice.upper, n.slice.step)))
                return this.call("octets_item", n, n.value, n.slice)

            def visit_Call(self, n):
                spot = place(n)
                f = this.full(n.func)
                self.generic_visit(n)
                a = n.args
                if any(isinstance(x, ast.Starred) for x in a):
                    return n
                if f in ("bytes", "bytearray"):
                    if not a and not n.keywords:
                        return this.call(f, n, at(ast.List([], ast.Load()), n))
                    if len(a) > 1 or n.keywords:
                        made = this.call("octets_encode", n, *a, keywords=n.keywords)
                        return made if f == "bytes" else this.call(f, n, at(ast.Attribute(made, "xs", ast.Load()), n))
                    if isinstance(a[0], ast.Call) and isinstance(a[0].func, ast.Name) and a[0].func.id in ("native_obytes", "native_fbytes"):
                        xs = a[0]
                    elif isinstance(a[0], ast.List) and all(isinstance(x, ast.Constant) and type(x.value) is int and 0 <= x.value < 256 for x in a[0].elts):
                        xs = a[0]
                    elif isinstance(a[0], (ast.GeneratorExp, ast.ListComp)):
                        xs = this.call("octets_of", n, at(ast.ListComp(a[0].elt, a[0].generators), a[0]))
                    elif isinstance(a[0], (ast.List, ast.Tuple)):
                        xs = this.call("octets_of", n, a[0])
                    elif isinstance(a[0], ast.Constant) and type(a[0].value) is int:
                        xs = at(ast.BinOp(ast.List([ast.Constant(0)], ast.Load()), ast.Mult(), a[0]), n)
                    elif isinstance(a[0], ast.Call) and isinstance(a[0].func, ast.Name) and a[0].func.id in ("map", "filter", "reversed", "zip", "range"):
                        xs = this.call("octets_of", n, at(ast.Call(ast.Name("list", ast.Load()), [a[0]], []), n))
                    else:
                        xs = this.call("octets_from", n, a[0])
                    return this.call(f, n, xs)
                if f == "int" and spot in numbers:
                    return this.call("octets_whole", n, *a, keywords=n.keywords)
                if f in ("bytes.fromhex", "bytearray.fromhex"):
                    return this.call(f.split(".")[0], n, this.call("octets_fromhex", n, *a))
                if f == "int.from_bytes" and a:
                    x = a[0]
                    xs = at(ast.Attribute(x, "xs", ast.Load()), x) if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("bytes", "bytearray", "octets_encode") else this.call("octets_of", n, x)
                    for k in n.keywords:
                        k.arg = "order" if k.arg == "byteorder" else k.arg
                    return this.call("octets_number", n, xs, *a[1:], keywords=n.keywords)
                if f in ("zlib.crc32", "binascii.crc32"):
                    return this.call("octets_crc32", n, *a, keywords=n.keywords)
                if f == "zlib.adler32":
                    return this.call("octets_adler32", n, *a, keywords=n.keywords)
                if f in ("binascii.hexlify", "binascii.unhexlify"):
                    return this.call("octets_encode", n, at(ast.Call(ast.Attribute(a[0], "hex", ast.Load()), [], []), n)) if f.endswith(".hexlify") else n
                if f in ("base64.b64encode", "base64.urlsafe_b64encode", "base64.b64decode", "base64.urlsafe_b64decode") and len(a) == 1 and not n.keywords:
                    return this.call("octets_b64" if f.endswith("encode") else "octets_unb64", n, a[0], *([at(ast.Constant(True), n)] if "url" in f else []))
                if f and f.startswith("hashlib.") and (f[8:] in HASHES or f[8:] == "new" and a and isinstance(a[0], ast.Constant) and a[0].value in HASHES):
                    name = f[8:]
                    if name == "new":
                        name, a = a[0].value, a[1:]
                    return this.call("octets_hash", n, at(ast.Constant(name), n), *(a or [this.call("bytes", n, at(ast.List([], ast.Load()), n))]))
                if f in ("hashlib.blake2b", "hashlib.blake2s") and len(a) < 2 and all(k.arg in ("digest_size", "key", "usedforsecurity") for k in n.keywords):
                    return this.call("octets_blake", n, at(ast.Constant(f[8:]), n), *(a or [this.call("bytes", n, at(ast.List([], ast.Load()), n))]), keywords=[k for k in n.keywords if k.arg != "usedforsecurity"])
                if isinstance(n.func, ast.Attribute):
                    m = n.func.attr
                    if m == "encode" and ("encode" not in this.stored or spot in hints):
                        return this.call("octets_encode", n, n.func.value, *a, keywords=n.keywords)
                    if m == "to_bytes" and "to_bytes" not in this.stored:
                        for k in n.keywords:
                            k.arg = {"byteorder": "order", "length": "size"}.get(k.arg, k.arg)
                        return this.call("octets_int", n, n.func.value, *a, keywords=n.keywords)
                return n
        for i, s in enumerate(self.module.body):
            self.module.body[i] = Do().visit(s)
        if not self.need:
            return
        need = list(self.need)
        for k in need:
            need += [x for x in PARTS[k][1] if x not in need]
        taken = {"bytes", "bytearray"} & self.stored
        if taken:
            raise Refused(self.module.body[0].lineno, f"a name {min(taken)} of the program's own next to bytes is not supported yet")
        for s in ast.walk(self.module):
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name not in ("hashlib", "zlib", "base64", "binascii")]
            elif isinstance(s, ast.ImportFrom) and s.module in ("hashlib", "zlib", "base64", "binascii"):
                s.names = [a for a in s.names if f"{s.module}.{a.name}" not in ("zlib.crc32", "zlib.adler32", "base64.b64encode", "base64.b64decode", *(f"hashlib.{h}" for h in (*HASHES, "blake2b", "blake2s")))]
        for n in ast.walk(self.module):
            for field in ("body", "orelse", "finalbody"):
                b = getattr(n, field, None)
                if isinstance(b, list):
                    b[:] = [s for s in b if not (isinstance(s, (ast.Import, ast.ImportFrom)) and not s.names)]
        body = self.module.body
        i = 0
        while i < len(body) and (isinstance(body[i], ast.ImportFrom) and body[i].module == "__future__" or isinstance(body[i], ast.Expr) and isinstance(body[i].value, ast.Constant)):
            i += 1
        where = body[min(i, len(body) - 1)]
        body[i:i] = [s for k in PARTS if k in need for s in [placed(s, where) for s in ast.parse(part(k)).body]]
