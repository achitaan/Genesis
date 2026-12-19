# Genesis 0.6 applications

Each of the six programs below has a replayable proof in [proofs](../proofs/). Run `./genesis test applications/samples` or `npm run proof` from the source kit.

| Application | What to inspect |
|---|---|
| [verified](verified/main.gen) | Debit policy, signed distance and nested calls |
| [certified](certified/main.gen) | Inductive proof of a transfer loop and safe indexing |
| [samples](samples/main.gen) | Updating a list, locating a peak and counting positives |
| [meter](meter/main.gen) | Fixed-rate billing from stdin |
| [tiered](tiered/main.gen) | Rates that depend on usage |
| [pairs](pairs/main.gen) | Tournament pairings using a sum of consecutive integers |

## Historical applications

The remaining examples and instructions are for the earlier compiler. They require functionality outside the 0.6 proof rules. Use the 0.5 release to run them.

## New in 0.4

- [Pulse](pulse/README.md) is a full-stack application with a shared WebAssembly kernel, interactive browser UI, HTTP service and SQLite history. Its prebuilt server and client are included.
- [Binary file checksum](binary/main.gen) handles raw bytes and unsigned 32-bit arithmetic. Run `./genesis run applications/binary --native -- applications/traffic/requests.tsv`.
- [Interoperability](interop/main.gen) calls Node's zlib and starts a local Python 3 program with a fixed argument list. Run `./genesis run applications/interop`. The expected output is `12.0`.

## Traffic report

Run `node dist/cli/main.js run applications/traffic -- applications/traffic/requests.tsv` to aggregate a service log by route. The [traffic guide](traffic/README.md) covers the p95 latency calculation, server error budgets, rejected rows and a custom threshold example.

## Contour Press

[Open the self-contained print studio](press/studio.html) in a browser. Pick inks, name the print, and adjust the mountain elevation, sun position and line spacing. **Save SVG** downloads a scalable vector print. The page works locally without a server, application install, network requests or analytics. [See the desktop preview](press/preview.png) or [mobile preview](press/preview-mobile.png).

The pure renderer in [print.gen](press/print.gen) draws clipped cubic splines in four layers. The controls in [main.gen](press/main.gen) call that renderer for both preview and export, so every saved print matches the screen. Titles are escaped for XML. The HTML build script bundles the browser module into the page.

```sh
node applications/press/build.mjs
```

This rebuilds `applications/press/studio.html`. Pass a different output filename to keep the existing file. To work with a separate module, compile with `node dist/cli/main.js build applications/press/main.gen --browser -o applications/press/print.mjs` and serve the press directory with a static HTTP server. The separate module is loaded by `index.html`.

## Task manager

Each operation reads the same plain-text file. Use a new filename for the first task. IDs refer to line numbers and stay stable through completion and reopening.

```sh
node dist/cli/main.js run applications/tasks/main.gen -- todo.txt add "Review a change"
node dist/cli/main.js run applications/tasks/main.gen -- todo.txt done 1
node dist/cli/main.js run applications/tasks/main.gen -- todo.txt reopen 1
node dist/cli/main.js run applications/tasks/main.gen -- todo.txt list
```

Each line begins with `[ ] ` or `[x] `. The example accepts single-line titles and is intended for one writer.

## Transfers in integer cents

```sh
node dist/cli/main.js run applications/ledger/main.gen -- 450 20 390
node dist/cli/main.js inspect applications/ledger/main.gen accounts.post --json
```

The first command moves 390 cents from a 450-cent balance to a 20-cent balance. The resulting balances are 60 and 410 cents. The [account module](ledger/accounts.gen) enforces nonnegative balances, matching currencies, distinct accounts and conservation of money. The public `transfer` function returns a tagged rejection for business rule violations. This is an in-memory arithmetic example with safe-integer limits. It does not persist or execute bank transactions.

## Local notes API

```sh
node dist/cli/main.js run applications/api/main.gen -- 3107 notes.db
```

The service binds to loopback and creates a SQLite table. Leave it running and use a second shell.

```sh
curl -i --data-binary 'Check the release' http://127.0.0.1:3107/notes
curl -i http://127.0.0.1:3107/notes
curl -i -X DELETE http://127.0.0.1:3107/notes/1
```

POST accepts a plain-text note of 1–500 characters after trimming. Responses are JSON. GET returns notes in insertion order. DELETE returns 404 for missing IDs. Stop with Ctrl+C and reuse `notes.db` to retain earlier entries. This local example has no authentication. Keep it on loopback and use test data.

## Sales aggregation

```sh
node dist/cli/main.js run applications/pipeline/main.gen -- applications/pipeline/sales.csv
```

The input is a headerless, unquoted file of `account,quantity,unit_cents` rows. Quantity and unit price each accept one to six decimal digits. Quantity must be positive. Totals are grouped in first-seen order, with invalid source line numbers reported separately. The [sample file](pipeline/sales.csv) produces 1,097 cents for south, 1,200 for north and rejects line four. Blank lines are skipped.

## Mini-language interpreter

```sh
node dist/cli/main.js run applications/minilang/main.gen -- '(let x 4 (+ (let x 9 x) x))'
```

This expression returns `13`. It uses a lexical binding whose inner value goes out of scope before the final addition. The interpreter supports prefix arithmetic with `+`, `-`, `*` and truncating `/`, signed integer literals up to 12 digits, and `(let name expression body)`. It reports unknown symbols and syntax errors with token positions. Nesting is limited to 100 levels.

## Dependency ordering

```sh
node dist/cli/main.js run applications/graph/main.gen -- applications/graph/modules.txt
```

Declare targets using `name = dependency dependency` with one declaration per line. A leaf has an empty right-hand side. The [sample graph](graph/modules.txt) is ordered `storage -> accounts -> audit -> ui`. Duplicate targets and missing dependencies are reported separately. If ordering stalls, the output lists all targets blocked by a cycle, including any transitively blocked targets.

## Run the acceptance tests

```sh
node --test tests/apps.test.mjs
```

The suite compiles all seven projects, runs embedded tests and checks public behavior including a service restart and persisted notes. The optional browser check uses Playwright and Chromium to verify input handling, export bytes and responsive layout. Install Playwright locally and point `CHROMIUM_PATH` to a Chromium executable if needed. The SVG renderer test runs even without a browser.
