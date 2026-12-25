"""Compare regular expressions that are only known at run time with CPython: live.py SEED [COUNT].

One small program reads patterns and texts. Patterns that the native build refuses are counted, not compared.
"""
import random
import re
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROGRAM = '''
import re
import sys

KNOWN = ["(a)b", "x+y"]


def tell(pattern, text):
    out = []
    for m in (re.search(pattern, text), re.fullmatch(pattern, text), re.match(pattern, text)):
        out.append(str(m.span()) + m.group() if m else "no")
    out.append(" ".join(str(m.span()) for m in re.finditer(pattern, text)))
    return "/".join(out)


for line in sys.stdin.read().split("\\n"):
    if line:
        pattern, text = line.split("\\t")
        try:
            print(tell(pattern, text))
        except re.error as error:
            print("error", error)
'''


def pattern(r, d=0, groups=None):
    groups = groups if groups is not None else [0]
    k = r.randrange(16) if d < 3 else r.randrange(7)
    if k < 5:
        out = r.choice("aabbc\u00e91- ")
    elif k == 5:
        out = r.choice([".", "\\d", "\\w", "\\s", "\\D", "\\W", "\\S", "\\.", "\\-", "[ab]", "[^ab]", "[a-c1]", "[^\\W\\d]", "[]a]", "[a\\]-]", "[\\w-]", "{", "a{,", "]"])
    elif k == 6:
        out = r.choice(["^", "$", "\\b", "\\B", "\\Z", "\\A", "|", f"\\{r.randint(1, 2)}"])
        return out
    elif k < 10:
        return pattern(r, d + 1, groups) + pattern(r, d + 1, groups)
    elif k == 10:
        return pattern(r, d + 1, groups) + "|" + pattern(r, d + 1, groups)
    else:
        groups[0] += 1
        out = r.choice(["(", "(", "(?:", "(?:", "(?=", "(?!", f"(?P<g{groups[0]}>"]) + pattern(r, d + 1, groups) + ")"
    if d == 0 and r.randrange(12) == 0:
        out = out[:r.randrange(len(out) + 1)] + r.choice(["(", ")", "[", "]", "*", "+", "\\", "{2}", "{3,1}", "\\q", "\\3", "[b-a]", "[\\d-a]", "[a"]) + out[r.randrange(len(out) + 1):]
    if r.randrange(3) == 0:
        out += r.choice(["*", "+", "?", "{2}", "{1,2}", "{,2}", "{1,}", "{0}"]) + r.choice(["", "", "?"])
    return out


def main():
    r = random.Random(int(sys.argv[1]))
    lines = ["".join([pattern(r), "\t", "".join(r.choice("aaabbbcc\u00e91- ") for _ in range(r.randrange(9)))]) for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 20000)]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "live.py"
        path.write_text(PROGRAM)
        subprocess.run([sys.executable, HERE.parent / "genesis.py", "build", "--no-check", "--no-fallback", path, "-o", path.with_suffix("")], check=True)
        # An unsupported pattern stops the program: note it and go on with the next line.
        got = []
        while len(got) < len(lines):
            p = subprocess.run([path.with_suffix("")], input="\n".join(lines[len(got):]).encode(), capture_output=True)
            assert p.returncode in (0, 70), p.stderr.decode()[-500:]
            got += p.stdout.decode().split("\n")[:-1] + ["refused"] * (p.returncode == 70)
    space = {}
    warnings.simplefilter("ignore")
    exec(PROGRAM.split("for line in")[0], space)
    differ = refused = invalid = 0
    for line, mine in zip(lines, got):
        try:
            theirs = space["tell"](*line.split("\t"))
        except re.error as error:
            theirs, invalid = f"error {error}", invalid + 1
        if mine == "refused" != theirs:
            refused += 1
        elif mine != theirs:
            differ += 1
            if differ < 9:
                print(repr(line), theirs, "|", mine)
    print(f"{len(lines)} patterns: {differ} differ, {refused} refused, {invalid} not valid")
    sys.exit(differ > 0)


main()
