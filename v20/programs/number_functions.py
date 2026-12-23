print(int("ff", 16), int("0b11", 0), int(" 12 "), int(True), float("1e3"), float(" 2 "), str(1.0), str(None), str([1, "a"]), bool("0"), bool([]), complex if False else 1)
print(round(2.5), round(3.5), round(-2.567, 1), round(1e20), round(5), divmod(7.5, 2), pow(2, 10, 1000), pow(2.0, 3), pow(2, -1), abs(-2.5), abs(True))
print(max("abc"), min("b", "a"), max(1, 2.5, key=lambda x: -x), sum([[1], [2]], []), sum((1.5, 2)), sum([True, False]), len("é"), ord("é"), chr(233), hex(-255), oct(8), bin(5), format(3.14159, ".2f"), format(5, "04b"), repr("a'b"), ascii("é"))
print(sorted("bca"), sorted({3: 1, 1: 2}), sorted([(1, "b"), (1, "a")], reverse=True), list(reversed("abc")), list(zip("ab", range(9))), list(enumerate("ab", start=2)), all([]), any([0, ""]), list(filter(str.isalpha, "a1b")), list(map(int, "12")), tuple([1]), set("aa"), dict([("a", 1)]), dict(a=1, **{"b": 2}))
print(1 if 0.1 + 0.2 == 0.3 else 2, 7 // 2.0, -7 // 2, 7 % -3, -7.5 % 2, 2 ** -2, 1_000_000, 0x1F, 1e-7, 1e16, 123456789012345678901234567890, 1.5e300 * 1e10, float("inf") > 1, 10 ** 20 // 3, 3 / 2, 6 / 2, True + 1, not 1, 5 & 3 | 8 ^ 1, ~5, 1 << 70)

import math
print(math.floor(2.5), math.ceil(-2.5), math.sqrt(16), math.pow(2, 3), math.log(math.e), math.log10(1000), math.exp(0), math.sin(0), math.degrees(math.pi), math.radians(180), math.fabs(-2), math.fmod(7, 3), math.modf(2.5), math.isnan(float("nan")), math.isinf(1.0), math.isfinite(1.0), math.gcd(12, 18, 8), math.lcm(2, 3, 4), math.cbrt(27), math.frexp(8), math.atan2(1, 1), math.exp2(3), math.remainder(7, 4))
