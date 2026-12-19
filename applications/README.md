# Running all 19 applications

From the project root use `./genesis run applications/NAME` followed by the arguments in the table. For stdin filters use a pipe, for example `printf 17 | ./genesis run applications/meter`. Each directory also supports `check`, `test`, `ir` and `build`.

| Program | Arguments or input | Expected behavior |
|---|---|---|
| [verified](verified/main.gen) | none | Debit with insufficient-funds policy, prints 65 |
| [certified](certified/main.gen) | none | Inductive transfer and bounded charge, prints 30000005 |
| [samples](samples/main.gen) | none | List update, peak index 1 and positive count 3 |
| [native07](native07/main.gen) | none | Recursive count with immediate await, prints 42 |
| [transfer07](transfer07/main.gen) | none | Transfer with conservation contract, prints 55 35 |
| [meter](meter/main.gen) | stdin 17 | Flat rate, returns 56 |
| [tiered](tiered/main.gen) | stdin 100000 | Volume rate, returns 9900005 |
| [pairs](pairs/main.gen) | stdin 10000000 | Round robin, returns 49999995000000 |
| [binary](binary/main.gen) | `-- applications/traffic/requests.tsv` | 32-bit FNV-1a file checksum |
| [graph](graph/main.gen) | `-- applications/graph/modules.txt` | Dependency ordering and cycle reporting |
| [interop](interop/main.gen) | none | gzip round trip and Python median, prints 12.0 |
| [ledger](ledger/main.gen) | `-- 450 10 400` | Receipt with balances 50 and 410 cents |
| [minilang](minilang/main.gen) | `-- '(let n 7 (* n 6))'` | Prefix expression evaluator, prints 42 |
| [pipeline](pipeline/main.gen) | `-- applications/pipeline/sales.csv` | Group simple comma-separated sales by account and list rejected lines |
| [tasks](tasks/main.gen) | `-- todo.txt add "Review changes"` | File-backed task list. Also accepts list, done 1 and reopen 1 |
| [traffic](traffic/main.gen) | `-- applications/traffic/requests.tsv 250 100` | Route-level latency percentiles and error budgets in basis points |
| [api](api/main.gen) | `-- 8765 /tmp/notes.sqlite` | Local SQLite notes service |
| [pulse](pulse/main.gen) | `-- 8766 /tmp/pulse.sqlite applications/pulse` | Local latency dashboard, histogram, saved history |
| [press](press/main.gen) | `-- 8767 applications/press` | Local Contour Press studio, SVG preview and download |

## Local servers

Run one server per shell. Open http://127.0.0.1:8766/ for Pulse or http://127.0.0.1:8767/ for Press. Use a new database for each example. To try the notes API in another shell run the following commands.

```sh
curl --data-binary 'Check the release' http://127.0.0.1:8765/notes
curl http://127.0.0.1:8765/notes
curl -X DELETE http://127.0.0.1:8765/notes/1
```

Servers bind to loopback, accept a single request per connection and process requests sequentially. The HTTP adapter limits bodies to 1,000,000 bytes. Use only for trusted local demos. There is no authentication, TLS, production hardening or database migration. The browser controls in native.mjs send requests to compiled Genesis handlers. Press generates SVG in Genesis. Pulse computes its statistics on the server. Interop is the sole example that starts Python, via a fixed isolated command.

For a local SQLite server, the runtime reuses one file connection. When the database path matches the second program argument it requests WAL mode with synchronous FULL. WAL can persist after exit and create adjacent -wal and -shm files. Set GENESIS_KEEP_JOURNAL=1 to retain the current journal mode. Use local storage that supports SQLite locking.

## Scope

Eleven examples have been ported to the checked subset. Their previous sources are retained under legacy07 in each affected directory. The previous compiler could not build those sources. Historical web bundles and earlier guides in the Git checkout describe earlier targets. The 1.1 examples have differences in interfaces, diagnostics and supported inputs. For example, minilang is depth-limited and uses saturating integer arithmetic. Pipeline accepts simple unquoted fields. Whole-file reads over 10,000,000 bytes fall back to the supplied default. Traffic uses streaming line input without this limit. Empty and unreadable inputs may therefore look identical. Use a scratch file with tasks, which rewrites its file in place.

The [application suite](../v11/apps.py) verifies every entry, runs its embedded tests, then builds and exercises each executable with independent checks. It covers invalid rows, cycles, division by zero, insufficient funds, malformed task files, SQLite persistence across restarts and the two web UIs. Run with `--browser` for Chromium interactions and download testing.
