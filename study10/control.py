"""Additional comparison with a persistent Rust connection and WAL in both servers."""

import json, os, sys, tempfile
from pathlib import Path
import bench, peak
from generation import here


def persistent(tmp, task):
    # The Rust server runs sequentially on one thread, with one DB path per process.
    # Keep the original query text, bindings, handler and JSON code.
    assert task == "tickets"
    original = (here / "tickets.rs").read_text()
    setup = "assert_eq!(sqlite3_open(path.as_ptr(),&mut db),0);"
    close = "assert_eq!(sqlite3_close(db),0);"
    assert original.count(setup) == original.count(close) == 1
    code = original.replace(
        setup,
        """
        thread_local! {static DB:std::cell::Cell<P>=std::cell::Cell::new(null_mut());}
        if DB.get().is_null(){
            assert_eq!(sqlite3_open(path.as_ptr(),&mut db),0);
            DB.set(db);
        }else{db=DB.get();}
    """,
    ).replace(close, "")
    path = tmp / "pooled.rs"
    path.write_text(code)
    return bench.build(tmp, task, rust_source=path)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    os.environ["MATCH_WAL"] = "1"
    with tempfile.TemporaryDirectory() as root:
        d = Path(root)
        runs = bench.services(d, builder=persistent)
        bench.report(runs)
        (d / "memory").mkdir()
        memory = peak.measure(d / "memory", tasks=("tickets",), builder=persistent)
    with open(sys.argv[1], "x") as out:
        json.dump(dict(ms=runs, kib=memory), out, indent=2)
