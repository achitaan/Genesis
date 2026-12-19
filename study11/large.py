"""Read actual system package manifests and Python source trees. No fixture replication."""

from pathlib import Path
from statistics import median
from generation import here, compiler
import hashlib, json, subprocess as sp, sys, tempfile, time

projects = here / "projects"


def source(path, root):
    files = sorted(p for p in root.rglob("*.py") if p.is_file())
    assert files
    path.write_bytes(b"".join(bytes(p) + b"\n" for p in files))
    digest = hashlib.sha256()
    active = comments = imports = wide = notes = width = total = size = 0
    for p in files:
        data = p.read_bytes()
        digest.update(
            bytes(p.relative_to(root)) + b"\0" + hashlib.sha256(data).digest()
        )
        size += len(data)
        total += data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
        for line in data.replace(b"\r\n", b"\n").split(b"\n"):
            t = line.strip()
            if t:
                active += 1
                comments += t.startswith(b"#")
                imports += t.startswith((b"import ", b"from "))
                wide += len(line) > 100
                notes += b"TODO" in line or b"FIXME" in line
                width = max(width, len(line))
    want = (
        f"{len(files)} {active} {comments} {imports} {wide} {notes} {width}\n".encode()
    )
    return want, dict(
        root=str(root),
        files=len(files),
        bytes=size,
        lines=total,
        sha256=digest.hexdigest(),
        summary=want.decode().strip(),
    )


def packages(path, root):
    result = []
    n = 0
    with path.open("wb") as out:
        for file in sorted(root.glob("*.list"), key=lambda p: p.stem):
            name = file.stem.encode()
            rows = file.read_bytes().splitlines()
            assert not any(b"\t" in row for row in rows)
            if not rows:
                continue
            n += len(rows)
            for row in rows:
                out.write(name + b"\t" + row + b"\n")
            a = sum(x.startswith(b"/etc/") for x in rows)
            b = sum(x.startswith((b"/usr/bin/", b"/usr/sbin/")) for x in rows)
            c = sum(b".so" in x for x in rows)
            result.append(name + f"\t{a} {b} {c}\n".encode())
    assert n
    return b"".join(result) + b"\n", dict(
        root=str(root),
        files=len(result),
        lines=n,
        bytes=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def run(tmp, task, root, label):
    data = tmp / (label + ".txt")
    want, metadata = (source if task == "source" else packages)(data, root)
    print(label, metadata, flush=True)
    bins = {"genesis": tmp / (label + "-gen"), "rust": tmp / (label + "-rs")}
    sp.run([compiler, "build", projects / task, "-o", bins["genesis"]], check=True)
    sp.run(
        [
            "rustc",
            "-Ctarget-cpu=native",
            "-Ccodegen-units=1",
            "-Cpanic=abort",
            "-Clto=fat",
            "--edition=2021",
            "-O",
            "--cfg",
            task,
            projects / "audit.rs",
            "-o",
            bins["rust"],
        ],
        check=True,
    )
    lang = list(bins)
    results = {
        "input": metadata,
        "output_sha256": hashlib.sha256(want).hexdigest(),
        "ms": {k: [] for k in lang},
        "kib": {k: [] for k in lang},
    }
    for k in lang:
        answer = sp.check_output([bins[k], data], timeout=60)
        assert answer == want, (k, answer[:100], want[:100])
    for i in range(6):
        for k in lang[:: (-1) ** i]:
            start = time.perf_counter_ns()
            answer = sp.check_output([bins[k], data], timeout=60)
            results["ms"][k].append((time.perf_counter_ns() - start) / 1e6)
            assert answer == want
        for k in lang[:: (-1) ** (i + 1)]:
            out = tmp / "output"
            kb = int(
                sp.check_output([tmp / "peak", out, "0", bins[k], data], timeout=60)
            )
            assert out.read_bytes() == want and kb > 0
            results["kib"][k].append(kb)
    for measure in ("ms", "kib"):
        print(
            label,
            measure,
            {k: median(v) for k, v in results[measure].items()},
            flush=True,
        )
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    roots = [
        ("packages", "/var/lib/dpkg/info", "debian"),
        ("source", "/usr/lib/python3.13", "stdlib"),
        ("source", "/usr/lib/python3/dist-packages", "packages"),
    ]
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        sp.run(["cc", "-O2", here / "peak.c", "-o", tmp / "peak"], check=True)
        results = {
            label: run(tmp, task, Path(root), label) for task, root, label in roots
        }
    with open(sys.argv[1], "x") as out:
        json.dump(results, out, indent=2)
