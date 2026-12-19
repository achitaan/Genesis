"""Validate frozen, independent submissions against common business rules."""

import os
import contextlib, hashlib, http.client, json, random, runpy, socket, sqlite3
import statistics, subprocess as sp, sys, tempfile, time
from pathlib import Path

here = Path(__file__).resolve().parent
compiler = here.parent / "v10/genesis"
tasks = ["load", "invoices", "tickets"]


def times():
    events = json.loads((here / "events.json").read_text())
    result = {}
    for lang in ["genesis", "python"]:
        elapsed = []
        for wave in "abc":
            folder = here / wave / lang
            e = events[wave + "/" + lang]
            assert int((folder / "start").read_text()) == e["start"]
            for file, expected in e["sha"].items():
                assert (
                    hashlib.sha256((folder / file).read_bytes()).hexdigest() == expected
                )
            elapsed.append((max(e["ends"].values()) - e["start"]) / 1e9)
        result[lang] = elapsed
        print(lang, "seconds", elapsed, "mean", statistics.mean(elapsed))
    return result


def queue(data):
    level = peak = high = 0
    for v in map(int, data.split()):
        level = max(0, level + v - 20)
        peak = max(peak, level)
        high += level > 1000
    return f"{level} {peak} {high}"


def ledger(data):
    rows = []
    count = 0
    for line in data.split("\n"):
        if not line.strip():
            continue
        count += 1
        parts = list(map(str.strip, line.split(",")))
        if len(parts) != 3 or not parts[0]:
            continue
        if not all(v.isascii() and v.isdecimal() for v in parts[1:]):
            continue
        units, price = map(int, parts[1:])
        if 1 <= units <= 9999 and price <= 9999:
            rows.append((units, price * units))
    return f"{len(rows)} {count - len(rows)} {sum(x for x, _ in rows)} {sum(y for _, y in rows)}"


def invoices(n):
    r = random.Random(263)
    lines = []
    for i in range(n):
        if i % 53 == 1:
            lines.append("unpriced,3,")
        elif i % 179 == 2:
            lines.append(" ")
        else:
            lines.append(
                f" account-{i % 367}, {r.randint(1, 9999)}, {r.randint(0, 9999)}"
            )
    return "\n".join(lines)


def fixtures():
    r = random.Random(1792)
    batches = [
        "0",
        "1020 20 21",
        "100000000 -100000000",
        "-9 30 300 700 900 -5000",
        "20 20 20",
    ]
    batches += [
        " ".join(str(r.randint(-(10**8), 10**8)) for _ in range(n))
        for n in [17, 1023, 1024, 1025, 250000]
    ]
    tables = [
        "",
        "   \n\t\n",
        "x,01,0\n,1,2",
        "x,0,0\nx,1,2,3\nx,+1,-2",
        "a,9999,9999\r\na,10000,1",
        "a,000000000000000000001,000001",
        "q, 1, 10000\nr,5,9\n",
        "a,9x,6\n a,9, 0\n",
    ]
    tables += [invoices(127), invoices(100000)]
    return {
        "load": [(x, queue(x)) for x in batches],
        "invoices": [(x, ledger(x)) for x in tables],
    }


@contextlib.contextmanager
def server(exe, db):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = sp.Popen([exe, str(port), db])
    try:
        for _ in range(250):
            if p.poll() is not None:
                raise RuntimeError("server exited")
            try:
                with socket.create_connection(("127.0.0.1", port), 0.1):
                    break
            except OSError:
                time.sleep(0.01)
        else:
            raise TimeoutError("start")

        def request(method, path, body):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request(method, path, body.encode())
            resp = conn.getresponse()
            payload = resp.read()
            conn.close()
            assert "application/json" in resp.getheader("Content-Type")
            return resp.status, payload

        yield request
    finally:
        p.terminate()
        p.wait(timeout=5)


def database(db, n=0):
    with contextlib.closing(sqlite3.connect(db)) as con:
        if os.getenv("MATCH_WAL"):
            assert con.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        con.execute("CREATE TABLE tickets(id INTEGER PRIMARY KEY,title TEXT NOT NULL)")
        con.executemany(
            "INSERT INTO tickets(title) VALUES(?)", [(f"issue {i}",) for i in range(n)]
        )
        con.commit()


def tickets(request):
    rows = []
    cases = [
        ("GET", "/tickets", "", 200),
        ("POST", "/tickets", "  ", 422),
        ("POST", "/tickets", "A" * 101, 422),
        ("POST", "/tickets", '  user "A" \\ logs ', 201),
        ("POST", "/tickets", "x" * 100, 201),
        ("GET", "/tickets", "", 200),
        ("DELETE", "/tickets", "", 404),
        ("GET", "/unknown", "", 404),
        ("POST", "/tickets", "O'Brien", 201),
        ("GET", "/tickets", "", 200),
    ]
    for method, path, body, code in cases:
        status, payload = request(method, path, body)
        if code == 201:
            rows.append({"id": len(rows) + 1, "title": body.strip()})
        expected = body.strip() if code == 201 else rows if code == 200 else None
        assert status == code and json.loads(payload) == expected, (
            status,
            payload,
            expected,
        )
    return len(cases)


def verify(tmp):
    data = fixtures()
    results = {}
    for wave in "abc":
        for lang in ["genesis", "python"]:
            folder = here / wave / lang
            for task in tasks:
                name = wave + "/" + lang + "/" + task
                exe = tmp / (wave + task)
                if lang == "genesis":
                    sp.run(
                        [compiler, "build", folder / (task + ".gen"), "-o", exe],
                        timeout=60,
                        check=True,
                    )

                    def run(text):
                        return sp.check_output([exe], input=text, text=True, timeout=10)
                else:
                    module = runpy.run_path(str(folder / (task + ".py")))
                    run = module.get("solve")
                if task == "tickets":
                    db = tmp / (wave + lang + ".sqlite")
                    database(db)
                    if lang == "python":
                        results[name] = tickets(
                            lambda *args: module["handle"](*args, str(db))
                        )
                    else:
                        with server(exe, db) as request:
                            results[name] = tickets(request)
                    with contextlib.closing(sqlite3.connect(db)) as con:
                        assert con.execute(
                            "select count(*) from tickets"
                        ).fetchone() == (3,)
                else:
                    for text, expected in data[task]:
                        assert run(text) == expected, (name, text[:50])
                    results[name] = len(data[task])
                print(name, results[name], flush=True)
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    result = {"seconds": times()}
    with tempfile.TemporaryDirectory() as d:
        result["cases_passed"] = verify(Path(d))
    if len(sys.argv) == 2:
        with open(sys.argv[1], "x") as f:
            json.dump(result, f, indent=2)
