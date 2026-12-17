"""Reproducible black-box tests for four generated Genesis modules. Python stdlib + Node 24."""
import argparse
import csv
import hashlib
import io
import itertools
import json
from pathlib import Path
from random import Random
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parent
SEED = 645813


def pipeline(data):
    total, output = 0, []
    for label, delta, kind in csv.reader(io.StringIO(data), delimiter="|", strict=True):
        if kind != "X":
            total = (total if kind == "A" else 0) + int(delta)
            output.append(f"{label.strip().lower()}\t{total}")
    return "\n".join(output)


def inventory(data):
    seen, bins = set(), {}
    accepted = rejected = duplicates = 0
    for row in data.splitlines():
        id_, src, dst, raw = row.split()
        amount = int(raw)
        if id_ in seen:
            duplicates += 1
            continue
        seen.add(id_)
        if src == dst or (src != "*" and bins.get(src, 0) < amount):
            rejected += 1
            continue
        accepted += 1
        if src != "*":
            bins[src] -= amount
        if dst != "*":
            bins[dst] = bins.get(dst, 0) + amount
    balances = [f"{name} {bins[name]}" for name in sorted(bins) if bins[name] > 0]
    return "\n".join([f"{accepted} {rejected} {duplicates}", *balances])


def ranges(indices):
    result = []
    for offset, group in itertools.groupby(enumerate(indices), lambda item: item[1] - item[0]):
        numbers = [n for _, n in group]
        result.append(str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}-{numbers[-1]}")
    return ",".join(result) or "-"


def packets(data):
    size, *lines = data.splitlines()
    cells = [set() for _ in range(int(size))]
    for line in lines:
        index, byte = map(int, line.split())
        cells[index].add(byte)
    checksum = sum((i + 1) * sum(cell) for i, cell in enumerate(cells) if len(cell) == 1)
    return "\n".join([str(checksum % 1000003),
                      ranges(i for i, cell in enumerate(cells) if not cell),
                      ranges(i for i, cell in enumerate(cells) if len(cell) > 1)])


def sessions(data):
    threshold, *lines = data.splitlines()
    events = [(int(t), kind) for t, kind in (line.split() for line in lines)]
    output = []
    cursor = 0
    # Segment from each session's opening event, looking ahead to its natural boundary.
    while cursor < len(events):
        start, first = events[cursor]
        cursor += 1
        if first == "END":
            continue
        end, hits = start, int(first == "HIT")
        while cursor < len(events):
            minute, kind = events[cursor]
            if minute - end > int(threshold):
                break
            end = minute
            if kind == "START":
                break
            cursor += 1
            if kind == "END":
                break
            hits += 1
        output.append(f"{start} {end} {hits}")
    return "\n".join(output)


ORACLES = {fn.__name__: fn for fn in (pipeline, inventory, packets, sessions)}
BOUNDARIES = {
    "pipeline": ["", "L|0|X", '" | "|1|A', '""""|-4|A', 'a|-99|R\n b |0|R\n Z |1|A'],
    "inventory": ["", "a * * 1", "a * 2 10\nb * 10 5", "X * a 1\nZ a a 1\na a * 1",
                  "a * __proto__ 2\nb __proto__ constructor 1\nc * hasOwnProperty 5",
                  "a x y 1\na * y 1\nx * x 2\ny x * 2"],
    "packets": ["1", "1\n0 0", "1\n0 1\n0 2\n0 1", "5\n1 255\n2 1\n2 0\n3 1\n3 0",
                "2\n0 0\n1 0", "2\n0 9\n0 1\n1 0\n1 7", "9999\n9998 255"],
    "sessions": ["0", "0\n4 END", "1\n1 START\n2 START\n3 START", "0\n3 START\n3 HIT\n4 HIT\n4 END",
                 "3\n1 HIT\n4 HIT\n7 END", "1\n0 HIT\n2 START\n3 END"],
}


def generate(name, rng, large=False):
    n = 80000 if large else rng.randint(1, 150)
    out = []
    if name == "pipeline":
        for _ in range(n):
            label = rng.choice([" north", " East Bay  ", "West", "REMOTE", "A", "DC"])
            if rng.random() < .6:
                label += rng.choice(["", " | ", '""', '"region"', '|"|'])
                label = '"' + label.replace('"', '""') + '"'
            out.append(f"{label}|{rng.randint(-1000,1000)}|{rng.choice('AAAAARX')}")
    elif name == "inventory":
        bins = ["0", "10", "2", "_z", "Z", "v", "z", "__proto__", "constructor", "a", "toString"]
        for i in range(n):
            req = f"r{rng.randint(0,i) if rng.random() < .2 else i}"
            src = "*" if rng.random() < .4 else rng.choice(bins)
            dst = "*" if rng.random() < .1 else rng.choice(bins)
            out.append(f"{req} {src} {dst} {rng.randint(1,1000)}")
    elif name == "packets":
        size = 60000 if large else rng.randint(1, 200)
        out.append(str(size))
        previous = None
        for _ in range(n):
            if not previous or rng.random() >= .2:
                previous = f"{rng.randrange(size)} {rng.randrange(256)}"
            out.append(previous)
    elif name == "sessions":
        gap = rng.choice([0, 1, 3, 5, 12, 31])
        out.append(str(gap))
        minute = rng.randrange(100)
        for _ in range(n):
            minute += rng.choice([0, 1, gap, gap + 1])
            kind = rng.choice(("START", "START", "HIT", "END"))
            out.append(f"{minute} {kind}")
    return "\n".join(out)


def fixtures(name):
    part = (ROOT / "PROMPT.md").read_text().split(f"## {name}.gen\n")[1].split("\n## ")[0]
    sample, expected = re.findall(r"```\n(.*?)\n```", part, re.S)
    assert ORACLES[name](sample) == expected
    rng = Random(SEED + list(ORACLES).index(name))
    cases = dict.fromkeys([sample, *BOUNDARIES[name]])
    while len(cases) < 101:
        cases[generate(name, rng)] = None
    scale = generate(name, Random(SEED + 100 + list(ORACLES).index(name)), True)
    return list(cases), scale


def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def execute_node(path, inputs, timeout):
    payload = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
    return subprocess.run(["node", str(ROOT / "runner.mjs"), str(path.resolve())],
                          text=True, capture_output=True, input=payload, timeout=timeout)


def run(path, inputs, expected, timeout, execute=execute_node):
    payload = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
    report = {"cases": len(inputs), "passed": 0, "timeout_s": timeout, "input_sha256": sha(payload),
              "input_bytes": sum(map(len, inputs)), "expected_sha256": sha(json.dumps(expected))}
    started = time.monotonic()
    try:
        proc = execute(path, inputs, timeout)
        report["wall_ms"] = round(1000 * (time.monotonic() - started), 2)
        if proc.returncode:
            return dict(report, status="process_error", error=proc.stderr[-800:])
        result = json.loads(proc.stdout)
        rows = result["rows"]
        report["solve_ms"] = result["ms"]
        assert len(rows) == len(expected)
        failures = []
        for i, (answer, target) in enumerate(zip(rows, expected)):
            if answer.get("output") == target:
                report["passed"] += 1
            elif len(failures) < 3:
                failures.append({"index": i, "input": inputs[i][:200], "expected": target[:200],
                                 "actual": str(answer.get("output", answer.get("error")))[:200]})
        return dict(report, status="wrong" if failures else "passed", examples=failures)
    except subprocess.TimeoutExpired:
        return dict(report, status="timeout", wall_ms=round(1000 * (time.monotonic() - started), 2))
    except (ValueError, KeyError, AssertionError) as exc:
        return dict(report, status="invalid_response", error=str(exc)[:200])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="contains same-stem .mjs files")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=float, default=3)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--skip-scale", action="store_true")
    args = parser.parse_args()
    if args.repeat < 1 or args.timeout <= 0:
        parser.error("expected positive timeout and repeat count")
    results = {"seed": SEED, "node": subprocess.check_output(["node", "-v"], text=True).strip(),
               "prompt_sha256": sha((ROOT / "PROMPT.md").read_text()), "tasks": {}}
    for name, oracle in ORACLES.items():
        path = args.directory / f"{name}.mjs"
        report = results["tasks"][name] = {"scale": []}
        small, large = fixtures(name)
        if not path.is_file():
            report["small"] = {"status": "missing", "cases": len(small), "passed": 0}
            continue
        report["module_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        report["small"] = run(path, small, list(map(oracle, small)), args.timeout)
        if not args.skip_scale:
            expected = [oracle(large)]
            for _ in range(args.repeat):
                report["scale"].append(run(path, [large], expected, args.timeout))
    encoded = json.dumps(results, indent=2) + "\n"
    if args.output:
        args.output.write_text(encoded)
        for name, report in results["tasks"].items():
            print(name, report["small"]["passed"], "/", report["small"]["cases"],
                  "scale", *[r["status"] for r in report["scale"]])
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
