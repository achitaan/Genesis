"""Independent reference calculations, submission checks and cold-process timings."""

import hashlib, json, random, runpy, subprocess as sp, sys, tempfile, time
from pathlib import Path
from statistics import median
from itertools import groupby, accumulate

root = Path(__file__).resolve().parent
tasks = ["buffer", "alert", "reserve", "meter"]
langs = {"genesis": "gen", "python": "py", "rust": "rs"}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def capture():
    events = {}
    for w in "ab":
        for lang, ext in langs.items():
            d = root / w / lang
            files = [d / (t + "." + ext) for t in tasks]
            start = int((d / "start").read_text())
            events[w + "/" + lang] = dict(
                start=start,
                ends={p.name: p.stat().st_mtime_ns for p in files},
                sha={p.name: sha(p) for p in files},
            )
    with (root / "events.json").open("x") as f:
        json.dump(events, f, indent=2)


def verify():
    events = json.loads((root / "events.json").read_text())
    for name, e in events.items():
        assert all(sha(root / name / k) == v for k, v in e["sha"].items())
        assert int((root / name / "start").read_text()) == e["start"]
        print(name, round((max(e["ends"].values()) - e["start"]) / 1e9, 3))


def oracle(t, xs):
    if t == "buffer":
        s, w, d = 200, 0, 0
        for x in xs:
            s += x
            if s < 0:
                d -= s
                s = 0
            if s > 1000:
                w += s - 1000
                s = 1000
        out = s, w, d
    if t == "alert":
        r = [len(list(g)) for b, g in groupby(xs, key=lambda x: x > 250) if b]
        out = sum(n >= 3 for n in r), max(r, default=0), sum(r)
    if t == "reserve":
        balances = list(accumulate(xs, initial=0))
        loss = [h - x for h, x in zip(accumulate(balances, max), balances)]
        out = balances[-1], max(loss), loss.index(max(loss))
    if t == "meter":
        a = [min(10000, max(0, x)) for x in xs]
        fees = sum(v > 500 and u <= 500 for u, v in zip([0] + a, a))
        cost = sum(2 * v + max(0, v - 100) + 2 * max(0, v - 500) for v in a)
        out = cost + fees * 17, fees, max(a)
    return " ".join(map(str, out))


def cases(t):
    r = random.Random(899)
    tests = [
        [0],
        [250, 251, 252, 253, 254, 250, 501, 9999, 30000, -1],
        [-(10**8), 10**8] * 3,
        [100, 500, 501, 0, 501],
        [300] * 8,
        [-20, 30, 0, -20],
    ]
    tests += [
        [r.randint(-100000000, 100000000) for _ in range(n)]
        for n in (2, 3, 11, 51, 1024)
    ]
    limits = dict(
        buffer=(-300, 320), alert=(20, 550), reserve=(-1000, 1000), meter=(-100, 1500)
    )
    tests.append([r.randint(*limits[t]) for _ in range(250000)])
    tests.append([r.randint(-(10**8), 10**8) for _ in range(250000)])
    return [(" ".join(map(str, xs)).encode(), oracle(t, xs).encode()) for xs in tests]


def run():
    fixtures = {t: cases(t) for t in tasks}
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for w in "ab":
            for t in tasks:
                row = results[w + "/" + t] = {}
                rs = root / w / "rust" / (t + ".rs")
                source = d / "main.rs"
                source.write_text(
                    rs.read_text()
                    + '\nfn main(){let s=std::io::read_to_string(std::io::stdin()).unwrap();print!("{}",solve(&s));}'
                )
                py = runpy.run_path(str(root / w / "python" / (t + ".py")))["solve"]
                bins = {"genesis": d / (w + t + "g"), "rust": d / (w + t + "r")}
                for lang, exe in bins.items():
                    cmd = (
                        [
                            root.parent / "v08/genesis",
                            "build",
                            root / w / lang / (t + ".gen"),
                            "-o",
                            exe,
                        ]
                        if lang == "genesis"
                        else ["rustc", "--edition=2021", "-O", source, "-o", exe]
                    )
                    start = time.perf_counter()
                    sp.run(cmd, check=True, timeout=60)
                    row[lang] = {
                        "build_ms": 1000 * (time.perf_counter() - start),
                        "normal": [],
                        "wide": [],
                    }
                for data, expected in fixtures[t]:
                    assert py(data.decode()) == expected.decode()
                    for exe in bins.values():
                        assert (
                            sp.check_output([exe], input=data, timeout=10) == expected
                        )
                row["passed_per_language"] = len(fixtures[t])
                for i in range(12):
                    for regime, (data, expected) in zip(
                        ["normal", "wide"], fixtures[t][-2:]
                    ):
                        for lang, exe in list(bins.items())[
                            :: (-1) ** (i + (w == "b"))
                        ]:
                            start = time.perf_counter_ns()
                            answer = sp.check_output([exe], input=data, timeout=10)
                            elapsed = (time.perf_counter_ns() - start) / 1e6
                            assert answer == expected
                            row[lang][regime].append(elapsed)
                print(w, t, "passed", flush=True)
    return results


def report(results):
    for metric in ["normal", "wide", "build_ms"]:
        for w in "ab":
            for l in ("genesis", "rust"):
                xs = [results[w + "/" + t][l][metric] for t in tasks]
                if metric != "build_ms":
                    assert all(len(x) == 12 and min(x) > 0 for x in xs)
                    xs = list(map(median, xs))
                print(metric, w, l, *[round(x, 3) for x in xs + [sum(xs)]])


def summary(label, results):
    for regimes in [("normal",), ("wide",), ("normal", "wide")]:
        elapsed = {}
        for lang in ("genesis", "rust"):
            elapsed[lang] = sum(
                median(row[lang][regime])
                for row in results.values()
                for regime in regimes
            )
        delta = 100 * (elapsed["genesis"] / elapsed["rust"] - 1)
        print(
            label,
            "+".join(regimes),
            *(round(t, 3) for t in elapsed.values()),
            f"{delta:+.1f}%",
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    if sys.argv[1:] == ["--capture"]:
        capture()
    verify()
    if len(sys.argv) == 2 and sys.argv[1] != "--capture":
        results = run()
        with open(sys.argv[1], "x") as f:
            json.dump(results, f, indent=2)
        report(results)
        summary("new", results)
    elif len(sys.argv) == 1:
        report(json.loads((root / "results.json").read_text()))
        print("Sum of process medians (ms), Genesis, Rust, relative difference")
        for name in ["initial", "buffered", "results", "repeat"]:
            summary(name, json.loads((root / (name + ".json")).read_text()))
        for name in ["traffic-initial", "traffic"]:
            for size, timings in json.loads(
                (root / (name + ".json")).read_text()
            ).items():
                print(
                    name,
                    size,
                    *(round(median(timings[k]), 3) for k in ("genesis", "rust")),
                )
