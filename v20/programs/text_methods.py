s = "abcabcabc"
print(s.replace("a", "x", 1), s.replace("a", "x", 2), "  a ".strip(None), s.find("c", 3, 5), s.find("c", 3), s.rfind("c", 0, 8), s.rfind("a", 4), s.count("a", 1), s.count("a", 1, 4), s.index("b", 2), s.index("b", 2, 6))
print(s.startswith("c", 2), s.startswith("bc", 1, 2), s.endswith("c", 0, 3), s.endswith("bc", 8), s.startswith("", 9), s.startswith("", 10), s.startswith(("x", "b"), 1), s.endswith(("a", "b")), s.startswith("a", -3))
print("héllo".find("l", 3), "héllo".startswith("llo", 2), "abc".find("", 2, 1), "abc".rfind("", 1), "abc".count("", 1))
for i in range(-10, 11, 3): print(i, s.find("bc", i), s.startswith("abc", i), s.count("abc", i), s.rfind("c", 0, i), s.endswith("c", 0, i))
print("a,b".split(",", maxsplit=1), " a b ".rsplit(None, 1), "x".zfill(3), "x".center(4, "."), "tEsT".swapcase(), "ß".upper())
print("Hello World".istitle(), "hello World".istitle(), "abc".isprintable(), "A1".islower(), "a-b".title(), "x".ljust(3) + "|")
print("a\tb".expandtabs(), "%s and %r" % ("a", "b"), "{:>5}".format("a"), "a%sb" % 3)
