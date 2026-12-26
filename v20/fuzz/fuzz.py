"""Compare library behavior with CPython on random inputs. Usage: fuzz.py [seed] [program names]."""
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
r = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0)


def num():
    k = r.random()
    if k < .06: return r.choice(["x", "1_000", "1e5", "-0", "0", "0.00", "-0.0", ".5", "5.", "1e-9", "1__0", "\u0663", "1E+20", "-", "+3"])
    return r.choice(["", "-"]) + str(r.randrange(10**r.choice([1, 2, 5, 12, 19, 30]))) + (("." + str(r.randrange(10**r.choice([1, 2, 3, 12, 25])))) if r.random() < .6 else "") + (f"e{r.randrange(-12, 12)}" if r.random() < .1 else "")


def frac():
    return num() if r.random() < .5 else f"{r.randrange(-99999, 99999)}/{r.randrange(0, 400)}"


def fl():
    return r.choice([lambda: str(r.randrange(-50, 50)), lambda: repr(r.uniform(-100, 100)), lambda: f"{r.uniform(-100,100):.1f}", lambda: repr(r.uniform(-1, 1) * 10**r.randrange(-300, 300)) if r.random() < .1 else "0.1"])()


def text():
    return "".join(r.choice("aaabbbcdek01-=;  \n#.K@$x{}_+*(/") if r.random() < .97 else r.choice("é\u0663\u212aſß漢") for _ in range(r.randrange(0, 24)))


def day():
    if r.random() < .05: return r.choice(["", "2021", "2021-1-1", "20210228", "2020W537", "2020-W53-7", "2021-W53-1", "2021-02-3x", "0001-01-01", "9999-12-31", "2021-0101", "202101-01"])
    return f"{r.choice([r.randrange(1, 10000), r.randrange(1990, 2030)]):04}-{r.randrange(1, 13) if r.random() < .97 else r.randrange(20):02}-{r.randrange(1, 29) if r.random() < .8 else r.randrange(34):02}"


def when():
    k = r.randrange(3)
    if k == 0:
        return f"iso|{day()}|{day()}|{r.choice([r.randrange(-900, 900), r.randrange(-4000000, 4000000)])}"
    if k == 1:
        return f"time|{day()} {r.randrange(25)}:{r.randrange(61):02}:{r.randrange(60)}|{r.randrange(1, 32)}/{r.randrange(1, 13)}/{r.randrange(100):02} {r.randrange(24):02}:{r.randrange(60)}|0"
    return f"delta|{r.choice([r.randrange(-3, 4), r.randrange(-10**9, 10**9)])}|{r.randrange(-10**6, 10**6)}|{r.randrange(-9, 10)}"


def table():
    return "".join(r.choice('aab1 ",,;;~~^""') for _ in range(r.randrange(1, 22)))


def node(d=0):
    k = r.randrange(9 if d < 3 else 6)
    sp = lambda: r.choice(["", "", "", " ", "^"])
    if k < 2: return r.choice(["0", "-1", "1.5", "2e3", "1E-7", "-0.0", "123456789012345678901", "0.1", "-0", "1e400", "NaN", "-Infinity", "1.0"])
    if k < 5: return '"' + "".join(r.choice(['a', 'b', ' ', "'", "é", "漢", "\\n", "\\u00e9", '\\"', "\\\\", "\\/", "\\ud83d\\ude00", "\\u0001", "\x7f"]) for _ in range(r.randrange(5))) + '"'
    if k == 5: return r.choice(["null", "true", "false"])
    if k < 8: return "[" + sp() + ("," + sp()).join(node(d + 1) for _ in range(r.randrange(4))) + sp() + "]"
    return "{" + sp() + ("," + sp()).join(f'"{r.choice("abc")}"{sp()}:{sp()}{node(d + 1)}' for _ in range(r.randrange(4))) + sp() + "}"


def broken():
    s = node()
    if r.random() < .4:
        i = r.randrange(len(s))
        s = r.choice([s[:i], s[:i] + s[i + 1:], s[:i] + r.choice('{}[],:"\\0a^-') + s[i:]])
    # Unpaired surrogates stop the native program, so leave them out.
    return "[]" if re.search(r"\\u(d[89ab]..(?!\\ud[c-f])|d[c-f])", re.sub(r"\\\\", "", s).replace("\\ud83d\\ude00", "")) or "\\\\ud83d" in s else s


def words():
    return "".join(r.choice(["a", "b", "C", "word", "well-known", "e-mail", "--", "---", "-", " ", " ", " ", "  ", "^", "~", "'", '"', ".", "!", "1", "2-3", "é", "漢", "_", "\\", "#", "--opt", "x-y-z", "I-m"]) for _ in range(r.randrange(0, 22)))


D = {"jsons": lambda: "\n".join(broken() for _ in range(4000)) + "\n", "words": lambda: "\n".join(words() for _ in range(3000)) + "\n", "decimals": lambda: "\n".join(f"{num()} {num()} {r.randrange(-9, 99)}" for _ in range(1500)), "fractions_": lambda: "\n".join(f"{frac()} {frac()} {r.randrange(-9, 9)}" for _ in range(1500)),
     "stats": lambda: "\n".join(" ".join(fl() for _ in range(r.randrange(2, 30) if r.random() < .95 else 1)) for _ in range(800)) + "\n\n", "patterns": lambda: "|~|".join(text() for _ in range(600)),
     "dates": lambda: "\n".join(when() for _ in range(6000)) + "\n", "csvs": lambda: "\n".join(table() for _ in range(6000)) + "\n"}


def compare(job):
    name, data, tmp = job
    b = subprocess.run([sys.executable, HERE.parent / "genesis.py", "build", "--no-check", "--no-fallback", HERE / f"{name}.py", "-o", f"{tmp}/{name}"], capture_output=True, text=True)
    if b.returncode:
        return name, 1, b.stderr[:1500]
    x, y = (subprocess.run(c, input=data, capture_output=True) for c in ([sys.executable, HERE / f"{name}.py"], [f"{tmp}/{name}"]))
    p, q = x.stdout.decode().split("\n"), y.stdout.decode().split("\n")
    bad = [f"  line {i}\n    python  {a[:500]}\n    genesis {b[:500]}" for i, (a, b) in enumerate(zip(p, q)) if a != b]
    n = len(bad) + (len(p) != len(q))
    return name, n, "\n".join([f"{len(p)} lines, {n} differ {x.stderr.decode()[-200:]} {y.stderr.decode()[-200:]}", *bad[:4]])


def main():
    names = sys.argv[2:] or list(D)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as ex:
        results = list(ex.map(compare, [(n, D[n]().encode(), tmp) for n in names]))
    for name, _, text in results:
        print(name, text)
    return any(n for _, n, _ in results)


if __name__ == "__main__":
    sys.exit(main())
