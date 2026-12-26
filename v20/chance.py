"""random, written in Python: the same Mersenne Twister, and the same steps from its numbers to each result, as CPython."""
import ast

import addresses

SOURCE = '''
class Random:
    def __init__(self, x=None):
        self.key = [0] * 624
        self.at = 624
        self.more = 0.0
        self.has_more = False
        self.seed(x)

    def seed(self, a=None):
        self.has_more = False
        if a is None:
            n = int(native_now() * 1000000)
        elif isinstance(a, str):
            held = a.encode()
            n = int.from_bytes(held + hashlib.sha512(held).digest(), "big")
        elif isinstance(a, float):
            native_stop("a seed that is a float is not supported by the experiment")
        else:
            n = abs(a)
        words = []
        while n:
            words.append(n & 0xFFFFFFFF)
            n >>= 32
        words = words or [0]
        mt = self.key
        mt[0] = 19650218
        for i in range(1, 624):
            mt[i] = (1812433253 * (mt[i - 1] ^ mt[i - 1] >> 30) + i) & 0xFFFFFFFF
        i = 1
        j = 0
        for k in range(max(624, len(words))):
            mt[i] = ((mt[i] ^ (mt[i - 1] ^ mt[i - 1] >> 30) * 1664525) + words[j] + j) & 0xFFFFFFFF
            i += 1
            j += 1
            if i >= 624:
                mt[0] = mt[623]
                i = 1
            if j >= len(words):
                j = 0
        for k in range(623):
            mt[i] = ((mt[i] ^ (mt[i - 1] ^ mt[i - 1] >> 30) * 1566083941) - i) & 0xFFFFFFFF
            i += 1
            if i >= 624:
                mt[0] = mt[623]
                i = 1
        mt[0] = 0x80000000
        self.at = 624

    def word_(self):
        if self.at >= 624:
            mt = self.key
            for k in range(624):
                y = mt[k] & 0x80000000 | mt[(k + 1) % 624] & 0x7FFFFFFF
                mt[k] = mt[(k + 397) % 624] ^ y >> 1 ^ (0x9908B0DF if y & 1 else 0)
            self.at = 0
        y = self.key[self.at]
        self.at += 1
        y ^= y >> 11
        y ^= y << 7 & 0x9D2C5680
        y ^= y << 15 & 0xEFC60000
        return y ^ y >> 18

    def random(self):
        a = self.word_() >> 5
        b = self.word_() >> 6
        return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0)

    def getrandbits(self, k):
        if k < 0:
            raise ValueError("number of bits must be non-negative")
        if k == 0:
            return 0
        if k <= 32:
            return self.word_() >> 32 - k
        out = 0
        done = 0
        while k > 0:
            r = self.word_()
            if k < 32:
                r >>= 32 - k
            out |= r << done
            done += 32
            k -= 32
        return out

    def below_(self, n):
        k = n.bit_length()
        r = self.getrandbits(k)
        while r >= n:
            r = self.getrandbits(k)
        return r

    def randrange(self, start, stop=None, step=1):
        if stop is None:
            if start > 0:
                return self.below_(start)
            raise ValueError("empty range for randrange()")
        width = stop - start
        if step == 1:
            if width > 0:
                return start + self.below_(width)
            raise ValueError(f"empty range in randrange({start}, {stop})")
        if step == 0:
            raise ValueError("zero step for randrange()")
        n = (width + step - 1) // step if step > 0 else (width + step + 1) // step
        if n <= 0:
            raise ValueError(f"empty range in randrange({start}, {stop}, {step})")
        return start + step * self.below_(n)

    def randint(self, a, b):
        return self.randrange(a, b + 1)

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def triangular(self, low=0.0, high=1.0, mode=None):
        u = self.random()
        if high == low:
            return low
        c = 0.5 if mode is None else (mode - low) / (high - low)
        if u > c:
            return high + (low - high) * math.sqrt((1.0 - u) * (1.0 - c))
        return low + (high - low) * math.sqrt(u * c)

    def gauss(self, mu=0.0, sigma=1.0):
        if self.has_more:
            self.has_more = False
            return mu + self.more * sigma
        x2pi = self.random() * (2.0 * math.pi)
        g2rad = math.sqrt(-2.0 * math.log(1.0 - self.random()))
        self.more = math.sin(x2pi) * g2rad
        self.has_more = True
        return mu + math.cos(x2pi) * g2rad * sigma

    def normalvariate(self, mu=0.0, sigma=1.0):
        while True:
            u1 = self.random()
            u2 = 1.0 - self.random()
            z = 4 * math.exp(-0.5) / math.sqrt(2.0) * (u1 - 0.5) / u2
            if z * z / 4.0 <= -math.log(u2):
                return mu + z * sigma

    def lognormvariate(self, mu=0.0, sigma=1.0):
        return math.exp(self.normalvariate(mu, sigma))

    def expovariate(self, lambd=1.0):
        return -math.log(1.0 - self.random()) / lambd

    def paretovariate(self, alpha):
        return (1.0 - self.random()) ** (-1.0 / alpha)

    def weibullvariate(self, alpha, beta):
        return alpha * (-math.log(1.0 - self.random())) ** (1.0 / beta)


random_shared_ = Random()
'''
# For each use, since each may have a list of other things.
TEMPLATES = '''
def random_choice(r, seq):
    if not len(seq):
        raise IndexError('Cannot choose from an empty sequence')
    return seq[r.below_(len(seq))]

def random_shuffle(r, x):
    for i in range(len(x) - 1, 0, -1):
        j = r.below_(i + 1)
        x[i], x[j] = x[j], x[i]

def random_sample(r, population, k):
    n = len(population)
    if not 0 <= k <= n:
        raise ValueError('Sample larger than population or is negative')
    size = 21
    if k > 5:
        table = 1
        while table < k * 3:
            table *= 4
        size += table
    if n <= size:
        pool = list(population)
        out = []
        for i in range(k):
            j = r.below_(n - i)
            out.append(pool[j])
            pool[j] = pool[n - i - 1]
        return out
    chosen = set()
    out = []
    for i in range(k):
        j = r.below_(n)
        while j in chosen:
            j = r.below_(n)
        chosen.add(j)
        out.append(population[j])
    return out

def random_choices(r, population, k):
    n = len(population) + 0.0
    return [population[int(r.random() * n)] for i in range(k)]

def random_weighted(r, population, weights, k, summed):
    held = []
    total = 0
    for w in weights:
        total = w if summed else total + w
        held.append(total)
    if len(held) != len(population):
        raise ValueError('The number of weights does not match the population')
    most = held[-1] + 0.0
    if most <= 0.0:
        raise ValueError('Total of weights must be greater than zero')
    out = []
    for i in range(k):
        x = r.random() * most
        low = 0
        high = len(population) - 1
        while low < high:
            mid = (low + high) // 2
            if x < held[mid]:
                high = mid
            else:
                low = mid + 1
        out.append(population[low])
    return out
'''
PLAIN = {"random", "seed", "getrandbits", "randrange", "randint", "uniform", "triangular", "gauss", "normalvariate", "lognormvariate", "expovariate", "paretovariate", "weibullvariate"}
TYPED = {"choice", "choices", "shuffle", "sample"}
PUBLIC = {"Random"} | PLAIN | TYPED


def source(used, octets):
    """random.f(x) is a method of an object that all such calls share."""
    return addresses.needed("import math\nimport hashlib\n" + SOURCE, ["random_shared_" if any(u != "Random" for u in used) else "Random"])


def name_of(f):
    return "Random" if f == "Random" else f"random_shared_.{f}"


def call(d, e, a, kw):
    """The calls whose result depends on what is chosen from. d is the Desugar pass."""
    f, r = e.func.attr, e.func.value
    const = lambda x: ast.copy_location(ast.Constant(x), e)
    if f in ("choice", "shuffle") and len(a) == 1 and not kw:
        return d.template("random_" + f, e, [r, a[0]])
    if f == "sample" and len(a) + len(kw) == 2 and len(a) and set(kw) <= {"k"}:
        return d.template("random_sample", e, [r, a[0], kw.get("k") or a[1]])
    if f == "choices" and 1 <= len(a) <= 2 and set(kw) <= {"weights", "cum_weights", "k"}:
        w = kw.get("weights") or (a[1] if len(a) > 1 else None)
        if w is None and "cum_weights" not in kw or isinstance(w, ast.Constant) and w.value is None:
            return d.template("random_choices", e, [r, a[0], kw.get("k") or const(1)])
        return d.template("random_weighted", e, [r, a[0], w or kw["cum_weights"], kw.get("k") or const(1), const(w is None)])
    return None
