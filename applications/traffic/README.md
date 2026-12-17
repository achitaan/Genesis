# Traffic report

Analyze one log window and print a single line of JSON. Start in the Genesis project directory.

```sh
node dist/cli/main.js run applications/traffic -- applications/traffic/requests.tsv
node dist/cli/main.js run applications/traffic -- applications/traffic/requests.tsv 500 50
node dist/cli/main.js verify applications/traffic
```

The [sample](requests.tsv) contains nine requests. With default thresholds, `POST /checkout` breaches both budgets and `POST /import` breaches latency alone. The second command sets the p95 budget to 500 ms and the server error budget to 50 basis points (0.5%).

## Input

Provide a UTF-8 text file without a header. Each line contains a route label, an HTTP status code and elapsed milliseconds, separated by literal tabs. Line endings can be LF or CRLF. For example, the following row describes a successful request that took 63 milliseconds.

```text
GET /catalog	200	63
```

- A route label must remain nonempty after trimming. Use route templates to group related requests. An exact case-sensitive label identifies one group.
- Status is three ASCII digits from 100 through 599. Milliseconds use ASCII digits from 0 through 86,400,000. Numeric fields cannot contain signs, spaces or fractions.
- Blank lines are skipped. Malformed lines are omitted from metrics and listed by one-based physical line number in `rejectedLines`.

## Interpreting the report

The optional pair of integer arguments specifies p95 milliseconds (0–86,400,000) and server error basis points (0–10,000). Defaults are 250 ms and 100 basis points (1%). Exact equality is within budget. The server error fraction uses 5xx responses divided by all accepted requests on the route. A 4xx response adds to `clientErrors` only. All accepted requests contribute to latency.

The p95 uses the nearest-rank definition, taking the item at rank ceil(0.95 × count) in ascending order. The mean rounds down to whole milliseconds. Routes with more breaches sort first, then ties sort by route label in UTF-16 lexical order.

The program loads the whole file and sorts each group in memory. It treats the supplied file as one reporting period. It does no timestamp filtering or route normalization. Inspect `error` in the JSON for invalid arguments or a missing path. These responses exit normally. Other read failures propagate as runtime errors. Numeric aggregates must fit the Genesis safe integer range.
