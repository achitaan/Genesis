"""Compare library behavior with CPython on random inputs. Usage: fuzz.py [seed] [program names]."""
import random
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

D = {"decimals": lambda: "\n".join(f"{num()} {num()} {r.randrange(-9, 99)}" for _ in range(1500)), "fractions_": lambda: "\n".join(f"{frac()} {frac()} {r.randrange(-9, 9)}" for _ in range(1500)),
     "stats": lambda: "\n".join(" ".join(fl() for _ in range(r.randrange(2, 30) if r.random() < .95 else 1)) for _ in range(800)) + "\n\n", "patterns": lambda: "|~|".join(text() for _ in range(600))}


def compare(job):
    name, data, tmp = job
    b = subprocess.run([sys.executable, HERE.parent / "genesis.py", "build", HERE / f"{name}.py", "-o", f"{tmp}/{name}"], capture_output=True, text=True)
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
