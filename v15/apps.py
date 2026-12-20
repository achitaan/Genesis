"""Exercise the 19 current applications and inspect independent output oracles."""

import contextlib, http.client, json, socket, subprocess as sp, time, tempfile, sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
apps = root / "applications"
compiler = root / "v15/genesis"
if not __debug__:
    raise SystemExit("enable assertions")


@contextlib.contextmanager
def server(name, exe, tmp):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    args = [exe, str(port)]
    if name != "press":
        args.append(tmp / (name + ".sqlite"))
    args.append(apps / name)
    p = sp.Popen(args, cwd=tmp)
    try:
        for _ in range(150):
            if p.poll() is not None:
                raise RuntimeError("server exited")
            try:
                with socket.create_connection(("127.0.0.1", port), 0.1):
                    break
            except OSError:
                time.sleep(0.02)
        else:
            raise TimeoutError(name)

        def request(method, path, body=""):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request(method, path, body.encode())
            r = c.getresponse()
            text = r.read().decode()
            c.close()
            return r.status, json.loads(text) if "application/json" in r.getheader(
                "Content-Type"
            ) else text

        yield request, port
    finally:
        p.terminate()
        p.wait(timeout=5)


def check(tmp):
    def run(name, *args):
        return sp.check_output(
            [tmp / name, *args], text=True, cwd=tmp, timeout=10
        ).rstrip("\n")

    assert run("verified") == "65"
    assert run("transfer07") == "55 35"
    assert run("samples") == "1\n3"
    assert run("certified") == "30000005"
    assert run("native07") == "42"
    for name, data, want in [
        ("pairs", "10000000", "49999995000000"),
        ("meter", "17", "56"),
        ("tiered", "100000", "9900005"),
    ]:
        assert sp.check_output([tmp / name], input=data, text=True, timeout=5) == want
    print("8 previous examples passed", flush=True)
    data = tmp / "input"

    def file(name, text, *args):
        data.write_text(text)
        return run(name, data, *args)

    assert file("binary", "hello") == "4f9f2cab"
    assert file("binary", "") == "811c9dc5"
    assert run("interop") == "12.0"
    assert (
        file("graph", "app = db ui\nui = core\ndb = core\ncore =")
        == "core -> ui -> db -> app"
    )
    assert file("graph", "a = b\nb = a\nc =") == "Error: cycle blocks a, b"
    assert file("graph", "a = b") == "Error: a needs missing target b"
    assert file("graph", "a =\na =") == "Error: duplicate target: a"
    assert file("graph", "") == ""
    assert json.loads(run("ledger", "450", "10", "400"))["from"]["cents"] == 50
    assert run("ledger", "1", "0", "2") == "Rejected: insufficient funds"
    assert run("ledger", "bad", "2", "1") == "Rejected: expected integer cents"
    assert run("minilang", "(let n 3 (+ (let n 10 (+ n 1)) n))") == "14"
    assert run("minilang", "(* -2 (/ 11 2))") == "-10"
    assert run("minilang", "(/ 9 0)") == "Error: division by zero at token 4"
    assert run("minilang", "(let a 10 (- 2 b))") == "Error: unknown symbol b at token 8"
    assert run("minilang", "1 2") == "Error: trailing input"
    assert json.loads(file("pipeline", "A,1,30\nB,-1,20\nA,2,15\nC,1,20\n")) == dict(
        rows=[
            dict(account="A", units=3, cents=60),
            dict(account="C", units=1, cents=20),
        ],
        rejectedLines=[2],
    )
    assert run("tasks", "todo", "add", "sample") == "1. [ ] sample"
    assert run("tasks", "todo", "done", "1") == "1. [x] sample"
    assert run("tasks", "todo", "reopen", "1") == "1. [ ] sample"
    assert "Refusing" in run("tasks", data, "add", "x") and data.read_text().startswith(
        "A,1,30"
    )
    report = json.loads(
        file("traffic", "x\t200\t10\n" * 19 + "x\t500\t1200\n\nxx", "10", "499")
    )
    assert report["rejectedLines"] == [22] and report["routes"][0]["breaches"] == [
        "serverErrorBps"
    ]
    assert report["routes"][0]["p95Ms"] == 10 and report["routes"][0]["meanMs"] == 69
    r = json.loads(file("traffic", "c\t500\t10\nb\t200\t300\na\t503\t999"))
    assert [x["route"] for x in r["routes"]] == ["a", "b", "c"]
    print("8 native port CLI oracles passed", flush=True)
    with server("api", tmp / "api", tmp) as (get, _):
        assert get("GET", "/notes") == (200, [])
        assert get("POST", "/notes", " ")[0] == 422
        note = 'a "quoted" café'
        assert get("POST", "/notes", note) == (201, note)
    with server("api", tmp / "api", tmp) as (get, _):
        assert get("GET", "/notes") == (200, [dict(id=1, text=note)])
        assert get("DELETE", "/notes/1")[0] == 200
        assert get("DELETE", "/notes/1")[0] == 404
    # Split both the header and body across receives, then terminate the
    # process and recover the committed row from the WAL in a fresh process.
    with server("fragment", tmp / "api", tmp) as (get, port):
        with socket.create_connection(("127.0.0.1",port),5) as conn:
            for part in (b"POST /notes HTTP/1.1\r\nHost: local\r\nCont",
                         b"ent-Length: 6\r\n\r\nabc", b"def"):
                conn.sendall(part)
                time.sleep(0.02)
            response = http.client.HTTPResponse(conn)
            response.begin()
            assert response.status==201 and json.loads(response.read())=="abcdef"
        assert (tmp/"fragment.sqlite-wal").is_file()
    with server("fragment", tmp / "api", tmp) as (get, port):
        assert get("GET","/notes")== (200,[dict(id=1,text="abcdef")])
    print("fragmented HTTP and committed WAL recovery passed",flush=True)
    with server("pulse", tmp / "pulse", tmp) as (get, port):
        assert get("POST", "/runs", "1,-2")[0] == 422
        assert get("POST", "/runs", "10, 20,50,350,1200") == (
            201,
            dict(
                count=5, median=50, p95=1200, peak=1200, bins=[2, 1, 0, 0, 0, 0, 0, 2]
            ),
        )
        assert get("GET", "/runs")[1][0]["median"] == 50
        if "--browser" in sys.argv:
            sp.run(["node", root / "v15/browser.mjs", "pulse", str(port)], check=True)
    with server("press", tmp / "press", tmp) as (get, port):
        status, svg = get("POST", "/poster", "Sun & <Sky>\nAlpine\n61\n470\n11")
        assert (
            status == 200
            and svg.startswith("<svg")
            and "Sun &amp; &lt;Sky&gt;" in svg
            and "ALPINE" in svg
        )
        if "--browser" in sys.argv:
            sp.run(["node", root / "v15/browser.mjs", "press", str(port)], check=True)
    print("3 local HTTP applications passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        d = Path(folder)
        paths = sorted(apps.glob("*/main.gen"))
        assert len(paths) == 19
        for p in paths:
            name = p.parent.name
            out = sp.check_output([compiler, "check", p], text=True, timeout=60)
            sp.run([compiler, "test", p], check=True, timeout=60)
            sp.run([compiler, "build", p, "-o", d / name], check=True, timeout=60)
            print(name, out.strip(), flush=True)
        check(d)
