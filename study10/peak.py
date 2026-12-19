"""Isolated peak RSS sweeps. Use identical stimuli in both languages."""

from bench import build, langs
from generation import here, compiler, database, invoices, ledger, queue
import traffic
import http.client, random, subprocess as sp, sys, socket, sqlite3, time, tempfile, json
from statistics import median
from pathlib import Path


def service(args, db, size, method):
    database(db, size)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    p = sp.Popen([*args, str(port), db], stdin=sp.PIPE, stdout=sp.PIPE)
    try:
        assert int(p.stdout.readline()) > 0
        for _ in range(200):
            try:
                with socket.create_connection(("127.0.0.1", port), 0.3):
                    break
            except OSError:
                time.sleep(0.01)
        else:
            raise TimeoutError(port)
        for i in range(12):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            title = f'new issue "{i}"'
            conn.request(method, "/tickets", title if method == "POST" else "")
            r = conn.getresponse()
            if method == "GET":
                assert r.status == 200 and json.loads(r.read()) == [
                    dict(id=j + 1, title=f"issue {j}") for j in range(size)
                ]
            else:
                assert r.status == 201 and json.loads(r.read()) == title
            conn.close()
    finally:
        output, _ = p.communicate(b"\n", timeout=5)
        assert p.returncode == 0
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from tickets").fetchone()[0] == size + 12 * (
        method == "POST"
    )
    con.close()
    return int(output)


def measure(d, tasks=("invoices", "load", "traffic", "tickets"), builder=build):
    sp.run(["cc", "-O2", here / "peak.c", "-o", d / "peak"], check=True)
    results = {}
    for task in tasks:
        if task == "traffic":
            bins = {l: d / (task + l) for l in langs}
            sp.run(
                [
                    compiler,
                    "build",
                    here.parent / "applications/traffic",
                    "-o",
                    bins["genesis"],
                ],
                check=True,
            )
            sp.run(
                [
                    "rustc",
                    "-O",
                    "--edition=2021",
                    here / "traffic.rs",
                    "-o",
                    bins["rust"],
                ],
                check=True,
            )
        else:
            bins = builder(d, task)
        for size in {
            "invoices": [20000, 100000],
            "load": [50000, 250000],
            "traffic": [20000, 80000],
            "tickets": [100, 2500],
        }[task]:
            data = b""
            if task == "traffic":
                want = traffic.fixture(d / "log", size)
            if task == "load":
                rng = random.Random(520)
                text = " ".join(str(rng.randrange(-70, 115)) for _ in range(size))
                data = text.encode()
                want = queue(text).encode()
            if task == "invoices":
                text = invoices(size)
                data = text.encode()
                want = ledger(text).encode()
            server = task == "tickets"
            for method in ["GET", "POST"] if server else [""]:
                key = ("http-" + method.lower() if server else task) + "-" + str(size)
                row = results[key] = {l: [] for l in langs}
                for i in range(12):
                    for l in langs[:: (-1) ** i]:
                        out = d / "output"
                        args = [d / "peak", out, str(int(server)), bins[l]]
                        if server:
                            kb = service(args, d / f"{key}-{i}-{l}.db", size, method)
                        else:
                            if task == "traffic":
                                args.append(d / "log")
                            kb = int(sp.check_output(args, input=data, timeout=30))
                            assert (
                                json.loads(out.read_bytes())
                                if task == "traffic"
                                else out.read_bytes()
                            ) == want
                        row[l].append(kb)
                print(key, *(median(row[l]) for l in langs), flush=True)
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    with tempfile.TemporaryDirectory() as root:
        results = measure(Path(root))
    with open(sys.argv[1], "x") as f:
        json.dump(results, f, indent=2)
