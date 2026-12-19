"""Validate imports over loopback with an isolated SQLite store for each backend."""

from generation import compiler, here, invoices, ledger, server
from pathlib import Path
from statistics import median
import contextlib, json, sqlite3, subprocess as sp, sys, tempfile, time


def measure(tmp):
    sp.run([compiler, "test", here / "warehouse"], check=True)
    sp.run([compiler, "build", here / "warehouse", "-o", tmp / "genesis"], check=True)
    sp.run(
        [
            "rustc",
            "-Ctarget-cpu=native",
            "-Ccodegen-units=1",
            "-Cpanic=abort",
            "-Clto=fat",
            "-O",
            "--edition=2021",
            "--cfg",
            "warehouse",
            "--cfg",
            "invoices",
            here / "tickets.rs",
            "-o",
            tmp / "rust",
        ],
        check=True,
    )
    languages = ("genesis", "rust")
    cases = []
    for i in range(12):
        text = invoices(30000) + f"\nNORTH,{1 + i},125"
        assert len(text.encode()) < 1000000
        cases.append((text, ledger(text)))
    db = {lang: tmp / (lang + ".db") for lang in languages}

    def history(request, expected):
        status, payload = request("GET", "/imports", "")
        assert status == 200 and json.loads(payload) == expected

    expected = []
    results = {lang: [] for lang in languages}
    with contextlib.ExitStack() as stack:
        clients = {}
        for lang in languages:
            with contextlib.closing(sqlite3.connect(db[lang])) as con:
                assert con.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
                con.execute(
                    "CREATE TABLE imports(id INTEGER PRIMARY KEY,summary TEXT NOT NULL)"
                )
                con.commit()
            clients[lang] = stack.enter_context(server(tmp / lang, db[lang]))
            history(clients[lang], [])
        for i, (body, want) in enumerate(cases):
            expected.append(dict(id=i + 1, summary=want))
            for lang in languages[:: (-1) ** i]:
                start = time.perf_counter_ns()
                status, response = clients[lang]("POST", "/imports", body)
                results[lang].append((time.perf_counter_ns() - start) / 1e6)
                assert status == 201 and json.loads(response) == want
                history(clients[lang], expected)
    for lang in languages:
        with server(tmp / lang, db[lang]) as restarted:
            history(restarted, expected)
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    if len(sys.argv) == 2:
        with tempfile.TemporaryDirectory() as folder:
            data = measure(Path(folder))
        with open(sys.argv[1], "x") as f:
            json.dump(data, f, indent=2)
    else:
        data = json.loads((here / "workflow.json").read_text())
    for lang, values in data.items():
        print(lang, median(values), "ms")
