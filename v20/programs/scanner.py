import re, sys
SPEC = [("NUM", r"\d+(?:\.\d+)?"), ("ID", r"[A-Za-z_]\w*"), ("OP", r"[-+*/=()]"), ("SKIP", r"\s+"), ("BAD", r".")]
TOKEN = re.compile("|".join(f"(?P<{n}>{p})" for n, p in SPEC))
def tokenize(s):
    for m in TOKEN.finditer(s):
        kind = m.lastgroup
        if kind == "SKIP":
            continue
        if kind == "BAD":
            raise SyntaxError(f"bad {m.group()!r} at {m.start()}")
        yield kind, m.group()
for s in ["x = 3.5*(y1+2)", "a $ b"]:
    try:
        print(list(tokenize(s)))
    except SyntaxError as e:
        print("error:", e)
LINE = re.compile(r"(\d+) (\w+)(?: (\d+))?$")
for l in ["12 ab", "3 x 9", "x"]:
    m = LINE.match(l)
    if not m:
        print("no")
        continue
    n, w, k = m.groups()
    print(int(n) + 1, w, int(k) if k else None, int(m[1]), m.span(2))
print(re.split(r"[,;]\s*", "a, b;c"), re.sub(r"\s+", " ", " a  b "), re.findall(r"(\w)=(\d)", "a=1 b=2"), re.search("b+", "abbb", flags=re.I).end())
