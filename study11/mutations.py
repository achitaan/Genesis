"""Compile real changes against existing, unchanged application contracts."""

from generation import here, compiler
from pathlib import Path
import json, subprocess as sp, sys, tempfile

# Expected misses explicitly track the boundary of each written specification.
changes = [
    ("verified", "if amount>balance", "if amount>=balance", True),
    ("verified", "distance(x)<=limit", "distance(x)<limit", True),
    ("meter", "cents+=3", "cents+=2", True),
    ("tiered", "cents:=5", "cents:=4", True),
    ("pairs", "count+=i", "count+=1", True),
    ("certified", "left-=1", "left-=0", True),
    ("certified", "right+=1", "right+=2", True),
    ("certified", "  xs[k]", "  xs[k+1]", True),
    ("samples", "out[i]=x", "out[0]=0;out[i]=x", True),
    ("transfer07", "cents:b.cents+amount", "cents:b.cents", True),
    ("traffic", "{errors*10000>n*bps}", "{errors*10000>=n*bps}", True),
    ("traffic", "{(95*n-1)/100}", "{n}", True),
    ("samples", "if xs[i]>0", "if xs[i]>=0", True),
    ("samples", "if value>xs[best]", "if value<xs[best]", True),
    ("traffic", "{code>=500}", "{code>500}", True),
]


def measure(d):
    results = []
    for app, old, new, expected in changes:
        path = here.parent / "applications" / app / "main.gen"
        text = path.read_text()
        assert text.count(old) == 1, (app, old)
        source = d / "main.gen"
        source.write_text(text.replace(old, new))
        exe = d / "binary"
        p = sp.run(
            [compiler, "build", source, "-o", exe],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if expected:
            assert (
                p.returncode == 1 and "E_UNPROVED" in p.stderr and not exe.exists()
            ), (app, old, p.stderr)
        else:
            assert p.returncode == 0 and exe.is_file(), (app, old, p.stderr)
            exe.unlink()
        results.append(
            dict(
                app=app,
                before=old,
                after=new,
                blocked=bool(p.returncode),
                diagnostic=p.stderr.splitlines()[0] if p.stderr else "",
            )
        )
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        rows = measure(Path(tmp))
    print("Blocked", sum(r["blocked"] for r in rows), "of", len(rows), "mutations")
    if len(sys.argv) > 1:
        with open(sys.argv[1], "x") as out:
            json.dump(rows, out, indent=2)
