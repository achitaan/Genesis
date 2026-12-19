"""End-to-end execution. Outputs are checked independently on every sample."""

import contextlib, json, random, sqlite3, subprocess as sp, sys, tempfile, time
from pathlib import Path
from statistics import median
from generation import (
    compiler,
    database,
    fixtures,
    here,
    invoices,
    ledger,
    queue,
    server,
    tickets,
)
import traffic

langs = ("genesis", "rust")
rounds = 24


def build(tmp, task):
    bins = {lang: tmp / (task + "-" + lang) for lang in langs}
    if all(path.exists() for path in bins.values()):
        return bins
    sp.run(
        [
            compiler,
            "build",
            here.parent / "applications/traffic"
            if task == "traffic"
            else here / "cli" / (task + ".gen"),
            "-o",
            bins["genesis"],
        ],
        check=True,
        timeout=60,
    )
    source = task + ".rs" if task in ("tickets", "traffic") else "filters.rs"
    sp.run(
        [
            "rustc",
            "-Ctarget-cpu=native",
            "-Ccodegen-units=1",
            "-Cpanic=abort",
            "-Clto=fat",
            "-O",
            "--edition=2021",
            here / source,
            "-o",
            bins["rust"],
            "--cfg",
            task,
        ],
        check=True,
    )
    return bins


def filters(tmp):
    results = {}
    fixtures_by_task = fixtures()
    for task in ["invoices", "load"]:
        bins = build(tmp, task)
        for data, expected in fixtures_by_task[task]:
            for exe in bins.values():
                assert (
                    sp.check_output([exe], input=data, text=True, timeout=10)
                    == expected
                )
        for scale in [20000, 100000] if task == "invoices" else [50000, 250000]:
            rng = random.Random(520)
            text = (
                invoices(scale)
                if task == "invoices"
                else " ".join(str(rng.randrange(-70, 115)) for _ in range(scale))
            )
            data = text.encode()
            want = (ledger if task == "invoices" else queue)(text).encode()
            runs = results[task + "-" + str(scale)] = {l: [] for l in langs}
            for i in range(rounds):
                for lang in langs[:: (-1) ** i]:
                    start = time.perf_counter_ns()
                    answer = sp.check_output([bins[lang]], input=data, timeout=10)
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    assert answer == want
                    runs[lang].append(elapsed)
    return results


def services(tmp, builder=build):
    results = {}
    bins = builder(tmp, "tickets")
    for lang, exe in bins.items():
        db = tmp / (lang + "-control.db")
        database(db)
        with server(exe, db) as request:
            tickets(request)
    for size in [100, 2500]:
        with contextlib.ExitStack() as stack:
            client = {}
            for lang, exe in bins.items():
                db = tmp / (lang + str(size) + ".sqlite")
                database(db, size)
                client[lang] = stack.enter_context(server(exe, db))
            expected = [dict(id=i + 1, title=f"issue {i}") for i in range(size)]
            for lang in langs:
                assert json.loads(client[lang]("GET", "/tickets", "")[1]) == expected
            reads = results[f"http-get-{size}"] = {l: [] for l in langs}
            writes = results[f"http-post-{size}"] = {l: [] for l in langs}
            for i in range(rounds):
                title = f'new issue "{i}"'
                expected.append(dict(id=size + i + 1, title=title))
                for lang in langs[:: (-1) ** i]:
                    start = time.perf_counter_ns()
                    status, body = client[lang]("POST", "/tickets", title)
                    writes[lang].append((time.perf_counter_ns() - start) / 1e6)
                    assert status == 201 and json.loads(body) == title
                for lang in langs[:: (-1) ** (i + 1)]:
                    start = time.perf_counter_ns()
                    status, body = client[lang]("GET", "/tickets", "")
                    reads[lang].append((time.perf_counter_ns() - start) / 1e6)
                    assert status == 200 and json.loads(body) == expected
            for lang in langs:
                with contextlib.closing(
                    sqlite3.connect(tmp / (lang + str(size) + ".sqlite"))
                ) as conn:
                    assert conn.execute(
                        "SELECT id,title FROM tickets ORDER BY id"
                    ).fetchall() == [(r["id"], r["title"]) for r in expected]
    return results


def report(results):
    for task, runs in results.items():
        assert all(len(runs[l]) == rounds and min(runs[l]) > 0 for l in langs)
        g, r = [median(runs[l]) for l in langs]
        print(
            f"{task:20} Genesis {g:8.3f} Rust {r:8.3f} ms   {(g / r - 1) * 100:+.1f}%"
        )


def measure(tmp):
    results = filters(tmp)
    results.update(
        {
            "traffic-" + str(size): row
            for size, row in traffic.measure(tmp, build(tmp, "traffic"), rounds).items()
        }
    )
    results.update(services(tmp))
    report(results)
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    with tempfile.TemporaryDirectory() as directory:
        results = measure(Path(directory))
    with open(sys.argv[1], "x") as f:
        json.dump(results, f, indent=2)
