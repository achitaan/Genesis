"""Number theory queries, one per line, with exact integer answers.

Arguments may be integers or simple power expressions such as 2^61-1.
Type "help" for the list of queries.
"""

from __future__ import annotations

import inspect
import operator
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from functools import reduce
from itertools import count, cycle, islice, pairwise
from math import comb, gcd, isqrt, lcm, prod

QUERIES: dict[str, Callable[..., object]] = {}
SMALL_PRIMES = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41)
LARGEST = 10 ** 30


class Refused(Exception):
    """The query is well formed but has no answer, or too costly a one."""


def query(function: Callable[..., object]) -> Callable[..., object]:
    QUERIES[function.__name__.rstrip("_")] = function
    return function


def require(condition: bool, message: str) -> None:
    if not condition:
        raise Refused(message)


# --- primes and factorisation ---

def is_prime(n: int) -> bool:
    """Miller-Rabin; these bases are a proof for n < 3.3e24."""
    if n < 2:
        return False
    for p in SMALL_PRIMES:
        if n % p == 0:
            return n == p
    twos = ((n - 1) & (1 - n)).bit_length() - 1
    odd = (n - 1) >> twos
    for base in SMALL_PRIMES:
        x = pow(base, odd, n)
        if x in (1, n - 1):
            continue
        for _ in range(twos - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def rho(n: int) -> int:
    """A proper factor of an odd composite, by Pollard's method with Brent's cycle."""
    root = isqrt(n)
    if root * root == n:
        return root
    for c in count(1):
        slow = fast = 2
        power = length = 1
        for _ in range(3_000_000):
            fast = (fast * fast + c) % n
            divisor = gcd(slow - fast, n)
            if divisor == n:
                break
            if divisor > 1:
                return divisor
            if length == power:
                slow, power, length = fast, power * 2, 0
            length += 1
        else:
            raise Refused(f"gave up looking for a factor of {n}")
    raise AssertionError("unreachable")


def factorise(n: int) -> Counter[int]:
    found: Counter[int] = Counter()
    for p in SMALL_PRIMES:
        while n % p == 0:
            found[p] += 1
            n //= p
    pending = [n] if n > 1 else []
    while pending:
        m = pending.pop()
        if is_prime(m):
            found[m] += 1
        else:
            d = rho(m)
            pending += [d, m // d]
    return found


def write_factors(factors: Counter[int]) -> str:
    return " * ".join(f"{p}^{e}" if e > 1 else str(p) for p, e in sorted(factors.items())) or "1"


def divisor_list(n: int) -> list[int]:
    result = [1]
    for p, e in factorise(n).items():
        result = [d * p ** k for d in result for k in range(e + 1)]
    return sorted(result)


@query
def factor(n: int) -> str:
    """prime factorisation"""
    require(n != 0, "zero has no factorisation")
    return ("-1 * " if n < 0 else "") + write_factors(factorise(abs(n)))


@query
def prime(n: int) -> str:
    """is n prime, and what are its neighbours?"""
    after = next(m for m in count(max(n + 1, 2)) if is_prime(m))
    before = next((m for m in range(n - 1, 1, -1) if is_prime(m)), None)
    return f"{'prime' if is_prime(n) else 'not prime'}, between {before or 'nothing'} and {after}"


@query
def primes(low: int, high: int) -> str:
    """primes in a range, by segmented sieve"""
    low = max(low, 2)
    require(high - low <= 100_000 and high <= 10 ** 12, "that range is too large")
    if high < low:
        return "none"
    flags = bytearray([1]) * (high - low + 1)
    root = isqrt(high)
    base = bytearray([1]) * (root + 1)
    for p in range(2, root + 1):
        if base[p]:
            base[p * p::p] = bytes(len(range(p * p, root + 1, p)))
            first = max(p * p, -(-low // p) * p) - low
            flags[first::p] = bytes(len(range(first, len(flags), p)))
    hits = [low + i for i, flag in enumerate(flags) if flag]
    if len(hits) > 12:
        gap = max(b - a for a, b in pairwise(hits))
        return f"{len(hits)} primes, {hits[0]} to {hits[-1]}, widest gap {gap}"
    return " ".join(map(str, hits)) or "none"


@query
def divisors(n: int) -> str:
    """divisors, their sum, and the kind of number"""
    require(n > 0, "n must be positive")
    found = divisor_list(n)
    rest = sum(found) - n
    kind = "perfect" if rest == n else "abundant" if rest > n else "deficient"
    shown = " ".join(map(str, found)) if len(found) <= 20 else f"{len(found)} divisors"
    return f"{shown}; sum {sum(found)}, {kind}"


@query
def phi(n: int) -> int:
    """Euler's totient"""
    require(n > 0, "n must be positive")
    return prod((p - 1) * p ** (e - 1) for p, e in factorise(n).items())


@query
def moebius(n: int) -> int:
    """Moebius function"""
    require(n > 0, "n must be positive")
    factors = factorise(n)
    return 0 if any(e > 1 for e in factors.values()) else (-1) ** len(factors)


# --- modular arithmetic ---

def bezout(a: int, b: int) -> tuple[int, int, int]:
    x, next_x, y, next_y = 1, 0, 0, 1
    while b:
        q, r = divmod(a, b)
        a, b = b, r
        x, next_x = next_x, x - q * next_x
        y, next_y = next_y, y - q * next_y
    return (a, x, y) if a >= 0 else (-a, -x, -y)


@query
def gcd_(*numbers: int) -> str:
    """greatest common divisor, with Bezout coefficients for two numbers"""
    text = f"gcd {gcd(*numbers)}, lcm {lcm(*numbers)}"
    if len(numbers) == 2:
        a, b = numbers
        g, x, y = bezout(a, b)
        text += f", {g} = {x}*({a}) + {y}*({b})"
    return text


@query
def inverse(a: int, m: int) -> int:
    """inverse of a modulo m"""
    require(m > 1, "the modulus must be at least 2")
    require(gcd(a, m) == 1, f"{a} and {m} share the factor {gcd(a, m)}")
    return pow(a, -1, m)


@query
def order(a: int, m: int) -> int:
    """multiplicative order of a modulo m"""
    require(m > 1 and gcd(a, m) == 1, "needs m > 1 and no common factor")
    result = phi(m)
    for p in factorise(result):
        while result % p == 0 and pow(a, result // p, m) == 1:
            result //= p
    return result


@query
def crt(*numbers: int) -> str:
    """solve x = r1 (mod m1), x = r2 (mod m2), ... given r1 m1 r2 m2 ..."""
    require(len(numbers) >= 2 and len(numbers) % 2 == 0, "give pairs of remainder and modulus")
    x, m = 0, 1
    for r, n in zip(numbers[::2], numbers[1::2]):
        require(n > 0, "moduli must be positive")
        g, u, _ = bezout(m, n)
        if (r - x) % g:
            raise Refused(f"x = {r} (mod {n}) contradicts x = {x} (mod {m})")
        x, m = x + m * ((r - x) // g * u % (n // g)), m // g * n
        x %= m
    return f"x = {x} (mod {m})"


@query
def sqrtmod(a: int, p: int) -> str:
    """square roots modulo an odd prime (Tonelli-Shanks)"""
    require(p > 2 and is_prime(p), f"{p} is not an odd prime")
    a %= p
    if a == 0:
        return "0"
    require(pow(a, (p - 1) // 2, p) == 1, f"{a} is not a square modulo {p}")
    odd, twos = p - 1, 0
    while odd % 2 == 0:
        odd, twos = odd // 2, twos + 1
    z = next(z for z in count(2) if pow(z, (p - 1) // 2, p) == p - 1)
    c, t, root = pow(z, odd, p), pow(a, odd, p), pow(a, (odd + 1) // 2, p)
    while t != 1:
        i, square = 0, t
        while square != 1:
            square, i = square * square % p, i + 1
        b = pow(c, 1 << (twos - i - 1), p)
        twos, c = i, b * b % p
        t, root = t * c % p, root * b % p
    return " and ".join(map(str, sorted((root, p - root))))


@query
def log(base: int, target: int, p: int) -> int:
    """least x with base^x = target modulo a prime (baby steps, giant steps)"""
    require(is_prime(p) and p < 10 ** 11, "needs a prime below 10^11")
    require(base % p != 0 and target % p != 0, "needs nonzero residues")
    step = isqrt(p) + 1
    baby: dict[int, int] = {}
    value = target % p
    for j in range(step):
        baby[value] = j         # the largest j gives the smallest exponent
        value = value * base % p
    giant, value = pow(base, step, p), 1
    for i in range(1, step + 1):
        value = value * giant % p
        if value in baby:
            return (i * step - baby[value]) % order(base, p)
    raise Refused(f"{target} is not a power of {base}")


# --- representations ---

def partial_quotients(a: int, b: int) -> Iterator[int]:
    while b:
        q, r = divmod(a, b)
        yield q
        a, b = b, r


def root_quotients(n: int) -> Iterator[int]:
    """The endless continued fraction of the square root of a non-square."""
    whole = isqrt(n)
    m, d, a = 0, 1, whole
    while True:
        yield a
        m = d * a - m
        d = (n - m * m) // d
        a = (whole + m) // d


def convergents(quotients: Iterator[int]) -> Iterator[tuple[int, int]]:
    (h, k), (h0, k0) = (1, 0), (0, 1)
    for a in quotients:
        h, h0 = a * h + h0, h
        k, k0 = a * k + k0, k
        yield h, k


@query
def fraction(a: int, b: int) -> str:
    """continued fraction of a/b and its convergents"""
    require(b != 0, "the denominator is zero")
    terms = list(partial_quotients(a, b))
    steps = " ".join(f"{h}/{k}" for h, k in convergents(iter(terms)))
    return f"{terms}: {steps}"


@query
def sqrt(n: int) -> str:
    """continued fraction of a square root, with its period"""
    require(0 <= n <= 10 ** 9, "n must be from 0 to 10^9")
    whole = isqrt(n)
    if whole * whole == n:
        return f"exactly {whole}"
    period = []
    for a in islice(root_quotients(n), 1, None):
        period.append(a)
        if a == 2 * whole:      # always the last term of the period
            break
    shown = " ".join(map(str, period[:16])) + (" ..." if len(period) > 16 else "")
    return f"[{whole}; {shown}] period {len(period)}"


@query
def pell(n: int) -> str:
    """smallest solution of x^2 - n*y^2 = 1"""
    require(1 < n <= 100_000 and isqrt(n) ** 2 != n, "n must be a non-square from 2 to 100000")
    x, y = next((x, y) for x, y in convergents(root_quotients(n)) if x * x - n * y * y == 1)
    return f"x = {x}, y = {y}"


@query
def squares(n: int) -> str:
    """write n as a sum of as few squares as possible"""
    require(0 < n <= 10 ** 6, "n must be from 1 to 10^6")

    def search(rest: int, terms: int, largest: int) -> list[int] | None:
        if terms == 1:
            root = isqrt(rest)
            return [root] if root * root == rest and root <= largest else None
        for a in range(min(largest, isqrt(rest)), 0, -1):
            if a * a * terms < rest:
                return None
            tail = search(rest - a * a, terms - 1, a)
            if tail:
                return [a, *tail]
        return None

    best = next(filter(None, (search(n, terms, n) for terms in range(1, 5))))
    return " + ".join(f"{a}^2" for a in best)


@query
def digits(n: int, base: int) -> str:
    """digits of n in a base, and its digital sum"""
    require(n >= 0 and 2 <= base <= 36, "needs n >= 0 and a base from 2 to 36")
    found = []
    while n or not found:
        n, digit = divmod(n, base)
        found.append(digit)
    text = "".join("0123456789abcdefghijklmnopqrstuvwxyz"[d] for d in reversed(found))
    alternating = sum(map(operator.mul, found, cycle((1, -1))))
    return f"{text}, digit sum {sum(found)}, alternating sum {alternating}"


@query
def binomial(n: int, k: int, p: int) -> int:
    """n choose k modulo a prime, by Lucas's theorem"""
    require(n >= 0 and k >= 0, "n and k must not be negative")
    require(p < 10_000 and is_prime(p), "needs a prime below 10000")
    result = 1
    while n or k:
        n, a = divmod(n, p)
        k, b = divmod(k, p)
        result = result * comb(a, b) % p
    return result


@query
def help_() -> str:
    """this list"""
    return "\n   ".join(f"{name:<9} {inspect.getdoc(f)}" for name, f in sorted(QUERIES.items()))


# --- input ---

def parse_integer(text: str) -> int:
    """Read sums, products and powers of integers, evaluated left to right by rank."""
    if not re.fullmatch(r"-?\d+(\^\d+)?([-+*]\d+(\^\d+)?)*", text):
        raise ValueError(f"{text!r} is not an integer")

    def power(piece: str) -> int:
        base, _, exponent = piece.partition("^")
        require(len(exponent) < 4, "that exponent is too large")
        return int(base) ** int(exponent or 1)

    total = 0
    for sign, term in re.findall(r"([-+]?)([^-+]+)", text):
        value = reduce(operator.mul, map(power, term.split("*")))
        total += -value if sign == "-" else value
    require(abs(total) <= LARGEST, "numbers are limited to 10^30")
    return total


def main() -> None:
    for line in sys.stdin:
        name, *arguments = line.split() or [""]
        if not name or name.startswith("#"):
            continue
        print(">", name, *arguments)
        function = QUERIES.get(name)
        if function is None:
            print("   unknown query; try help")
            continue
        try:
            numbers = [parse_integer(text) for text in arguments]
            inspect.signature(function).bind(*numbers)
            print("  ", function(*numbers))
        except Refused as reason:
            print(f"   no answer: {reason}")
        except ValueError as error:
            print(f"   {error}")
        except TypeError as error:
            print(f"   {name}: {error}")


if __name__ == "__main__":
    main()
