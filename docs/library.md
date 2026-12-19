> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Genesis standard library

The compiler embeds the library in each generated ES module. Calls need no import. An effectful function must declare the effects it uses, including references to effectful callbacks. Pure functions have no effect annotation. `Any` denotes a dynamically checked boundary. A callback type such as `Fn<Int,Str>` takes an `Int` and returns a `Str`.

```genesis
fn total(text: Str) -> Int {
    let nums = map(split(text, ","), |s: Str| int(trim(s)));
    fold(nums, 0, |sum: Int, n: Int| sum + n)
}

test "totals" {
    assertEq(total("4, 10, -1"), 13);
    checkInts(17, 200, |n: Int| int(str(n)) == n);
}
```

## Values and arithmetic

| Call | Result | Behavior |
|---|---|---|
| `str(x)` | `Str` | Text conversion. Objects and arrays use JSON. |
| `int(x)` | `Int` | Parse trimmed signed decimal text or truncate a finite number toward zero. Throws outside the JavaScript safe integer range. |
| `parseIntOpt(s)` | `Option<Int>` | Return `Some(n)` on success and `None` on invalid input. |
| `float(x)` | `Float` | Convert a number or nonempty numeric text to a finite number. |
| `min(a,b)`, `max(a,b)`, `abs(a)` | Same numeric type | Both operands should share a type. |
| `floor(x)`, `ceil(x)`, `round(x)` | `Int` | Round down, up or to nearest with ties toward positive infinity. |
| `sqrt(x)`, `pow(x,n)` | `Float` | Reject nonfinite results. |

## Strings and lists

Indexes count from zero. String lengths and offsets use UTF-16 code units. Collection functions return new lists without modifying their inputs. Copies are shallow.

| Call | Result | Behavior |
|---|---|---|
| `len(xs)` | `Int` | Size of a string or list. |
| `slice(xs,start,end)` | Same type | Start inclusive, end exclusive. Negative offsets count from the end. |
| `contains(xs,x)` | `Bool` | Substring or structural list membership. |
| `split(s,sep)`, `join(xs,sep)` | `List<Str>`, `Str` | Split on a literal separator or join strings. |
| `trim(s)`, `lower(s)`, `upper(s)` | `Str` | Trim both ends or convert case. |
| `ascii(s)`, `char(n)` | `Int`, `Str` | First UTF-16 code unit of nonempty text and its inverse for 0 through 65535. |
| `startsWith(s,t)`, `endsWith(s,t)` | `Bool` | Prefix and suffix tests. |
| `indexOf(s,t)` | `Int` | First occurrence or -1. |
| `replace(s,needle,replacement)` | `Str` | Replace all literal occurrences, including literal dollar signs. |
| `repeat(s,n)`, `encodeUriComponent(s)` | `Str` | Repeat text or percent-encode a URI component. |
| `range(start,end)` | `List<Int>` | Ascending integers from start to end exclusive. Empty for end ≤ start. Maximum 10 million elements. |
| `get(xs,i)` | `Option<T>` | Return `None` for negative or out-of-range list indexes. |
| `push(xs,x)`, `concat(xs,ys)` | `List<T>` | Append one value or concatenate two lists. Assign the result to retain it. |
| `reverse(xs)`, `sortInts(xs)`, `sortStrings(xs)` | Same list type | Reverse order, ascending numeric order or UTF-16 lexical order. |
| `map(xs,f)` | `List<U>` | Apply `f: Fn<T,U>` to each item. |
| `filter(xs,f)` | `List<T>` | Keep items where `f: Fn<T,Bool>` returns true. |
| `fold(xs,initial,f)` | `U` | Apply `f: Fn<U,T,U>` left to right with accumulator first. |

## Data processing

For `xs: List<T>`, each callback below takes one item. The key functions run once per item in input order. Even a single item has its sort key checked.

| Call | Result | Behavior |
|---|---|---|
| `sortBy(xs,key)` | `List<T>` | Stable ascending order. All keys must be `Int`, or all must be `Str` using UTF-16 lexical order. |
| `groupBy(xs,key)` | `Dict<List<T>>` | Group by string key, keeping input order within each group. |
| `countBy(xs,key)` | `Dict<Int>` | Count occurrences of each string key in one pass. |
| `sum(xs)` | `Int` | Sum a list of integers left to right, checking each addition for overflow. Empty lists yield zero. |
| `uniqueStrings(xs)` | `List<Str>` | Keep the first occurrence of each distinct string in order. |
| `any(xs,p)`, `every(xs,p)` | `Bool` | Stop once the result is known. On empty lists, `any` returns false and `every` returns true. |
| `find(xs,p)` | `Option<T>` | Stop at the first match and return `Some(item)`, otherwise return `None`. |
| `flatMap(xs,f)` | `List<U>` | Concatenate the lists returned by `f: Fn<T,List<U>>` in order. Flatten one level. |
| `getOr(d,key,fallback)` | `T` | Read a string key from `Dict<T>`. Use the fallback only if the key is absent. |
| `unwrapOr(opt,fallback)` | `T` | Read a value from `Option<T>`. Use the fallback only for `None`. |

Both fallback expressions are evaluated before the call. Use `match` to compute a fallback only when needed.

```genesis
type Sale { shop: Str, cents: Int }
fn revenue(sales: List<Sale>, shop: Str) -> Int {
    let byShop = groupBy(sales, |s: Sale| s.shop);
    sum(map(getOr(byShop, shop, []), |s: Sale| s.cents))
}
test "shop totals" {
    let orders = [Sale { shop: "A", cents: 30 }, Sale { shop: "A", cents: -5 }];
    assertEq(revenue(orders, "A"), 25);
    assertEq(revenue(orders, "B"), 0);
    assertEq(unwrapOr(find([1, 3, 5], |n: Int| n > 1), 0), 3);
}
```

## String-keyed dictionaries

`dict()` creates an empty dictionary. Give an empty binding the type `Dict<T>` for your value type. `put(d,key,value)` and `removeKey(d,key)` return shallow copies of the dictionary. `lookup(d,key) -> Option<T>` considers only own keys, including the literal string `"__proto__"`. `keys(d) -> List<Str>` lists the dictionary's keys in JavaScript object enumeration order.

```genesis
test "scores" {
    let scores: Dict<Int> = dict();
    let changed = put(scores, "north", 12);
    assert(lookup(scores, "north").is_none);
    assertEq(lookup(changed, "north").value, 12);
    assertEq(keys(removeKey(changed, "north")), []);
}
```

## Data, time and concurrency

- `json(x) -> Str` serializes JSON-compatible values. `parseJson(s) -> Any` throws on invalid JSON. `tryJson(s) -> Result<Any,Str>` returns a tagged result instead.
- `keys(obj) -> List<Str>` lists enumerable own keys. `hasField(obj,key) -> Bool` tests for an own field. `field(obj,key) -> Any` throws if absent. Validate externally supplied values before trusting their types.
- `isoDate(ms) -> Str` produces UTC timestamps from Unix milliseconds. `parseDate(s) -> Int` accepts an ISO calendar date or an ISO date-time with explicit UTC offset. Conversion follows JavaScript Date semantics.
- `nowMillis() -> Int` and `sleep(ms) -> Promise<Unit>` require `effects(time)`.
- `all(tasks) -> Promise<List<T>>` joins a list of already-started promises, retaining input order. It waits for every task before propagating the first error in input order. It does not cancel siblings.

## Files and processes

Use `effects(io)` on Node.js. `args() -> List<Str>` returns the program arguments, omitting a leading `--` separator. `print(x)` writes one line. `exists(path) -> Bool`, `readFile(path) -> Str` and `writeFile(path,contents)` use the current process directory and synchronous UTF-8 access. Writing replaces existing contents. File errors propagate to the caller.

## SQLite

Use `effects(db)` on Node.js 24. The runtime caches one synchronous connection per path. Use `":memory:"` for a temporary database. Each call prepares one statement. Bind values in the third argument using SQL placeholders. Strings, numbers, booleans as 0 or 1 and JSON null are accepted. Never concatenate external input into SQL.

```genesis
fn main() -> Unit effects(db, io) {
    let db = ":memory:";
    dbExec(db, "CREATE TABLE notes(body TEXT)", []);
    dbExec(db, "INSERT INTO notes VALUES (?)", ["hello"]);
    let rows = dbQuery(db, "SELECT body FROM notes", []);
    print(field(rows[0], "body"));
    dbClose(db);
}
```

`dbExec(file,sql,params) -> Int` returns SQLite's changes count. `dbQuery(file,sql,params) -> List<Any>` returns row objects. `dbClose(file)` closes the connection. Transactions use explicit `BEGIN`, `COMMIT` and `ROLLBACK` statements on the same path.

## HTTP and browser APIs

- `effects(net)` enables `fetchText(url)` and `request(method,url,body)`, both returning `Promise<Str>`. Requests other than GET and HEAD send the body as JSON text. Non-2xx responses reject the promise.
- On Node.js, `serve(port,handler)` listens on 127.0.0.1. The handler receives method, URL pathname without query and UTF-8 body. Return a JSON string for HTTP 200 or a record with fields `status: Int` and `body: Str`. A response body must already be serialized. Bodies over 1 MiB receive HTTP 413. Handler errors produce HTTP 500.
- Browser modules use `effects(dom)`. Element lookups take IDs without a leading hash. `setText(id,text)` sets text content. `value(id) -> Str` and `setValue(id,text)` access a form control. `setAttr(id,name,value)` sets an attribute. Only use trusted attribute names and validated values. `onClick(id,callback)` registers a zero-argument callback, and `onInput(id,callback)` passes the current string value to the callback.

Effect annotations track dependencies. They do not sandbox the executable. Run untrusted programs in a separate restricted environment.

## Test helpers

`assert(ok)` requires true. `assertEq(actual,expected)` compares JSON-like data structurally, ignoring object key order. Both throw on failure.

`checkInts(seed,count,predicate)` and `checkLists(seed,count,predicate)` make reproducible property checks. They include fixed edge cases followed by seeded signed 16-bit integers or lists of up to 31 signed bytes. Specify 1 to 1,000,000 samples. A false predicate or exception reports the seed, trial number and input. Passing these finite checks gives evidence only for the sampled cases.

## Binary data and 32-bit words

`Bytes` is an ordered byte buffer. JavaScript uses Uint8Array and native execution uses a checked byte vector. Indexing and iteration yield Int. Indexed writes to a mutable buffer require integers from 0 through 255. Copies observe value semantics. All targets support len, slice, contains, indexed access, iteration and JSON serialization as an array of numbers.

| Operation | Result |
|---|---|
| `buffer(n)` | A new buffer with n zero bytes |
| `bytes(xs)` and `unpack(data)` | Convert between List<Int> and Bytes with range checking |
| `utf8(s)` | Encode a string into Bytes |
| `fromUtf8(data)` | Return Result<Str,Str> after strict UTF-8 decoding |
| `hex(data)` | Lowercase hexadecimal with two digits per byte |
| `readBytes(path)` and `writeBytes(path,data)` | Binary filesystem IO, requiring effects(io) |
| `fill(n,item)` | A List of n copies of item |
| `and32(a,b)`, `or32(a,b)`, `xor32(a,b)` | Bitwise operations on the low 32 bits |
| `add32(a,b)` and `mul32(a,b)` | Sum or product modulo 2³² |
| `shl32(a,n)` and `shr32(a,n)` | Left shift and logical right shift by n modulo 32 |

The word operations return nonnegative Int values. Ordinary arithmetic retains signed safe-integer checks. Buffer and fill constructors accept lengths from zero through ten million.

```genesis
@mask(input:Bytes)Bytes{
    out:=buffer(len(input))
    for i:0..len(input) {out[i]=xor32(input[i],255)}
    out
}
test "bytes" {assertEq(hex(mask(bytes([0,127,255]))),"ff8000")}
```

## Additional host operations

- `onClickAsync(id,f)` takes a zero-argument async handler returning Promise<Unit>. The browser dispatches the callback on each click.
- `tryRequest(method,url,body)` returns Promise<Result<Str,Str>>. It catches network and HTTP errors.
- `serve` also accepts a result with `contentType: Str` in addition to status and body. The allowlist covers application/json, text/plain, text/html, text/css, text/javascript and image/svg+xml. Keep HTML, script and style responses under application control.
- The [host binding guide](targets.md) explains how to declare and check integrations outside this library.


## Numeric columns and words in 0.5

These functions are pure. The original input remains observable even when a backend can safely reuse temporary storage.

| Call | Result |
| --- | --- |
| `words(s)` | Runs of non-whitespace text. Separators are ASCII space and codes 9 through 13. |
| `ints(s)` | Parse those fields as signed base-ten safe integers. One optional leading sign. Empty input gives an empty list. Invalid digits and overflow throw. |
| `pack(xs)` | Join decimal integers with single spaces and no trailing newline. |
| `freq(words(s))` | String-keyed counts. Supports keys such as `__proto__`. |
| `diff(xs)` | Each next integer minus its predecessor. Empty for fewer than two elements. |
| `prefix(xs)` | Inclusive running sums, checking each step for overflow. |
| `runs(xs)` | Lengths of consecutive equal-integer groups, in order. |
| `argmin(xs)`, `argmax(xs)` | First index attaining the extreme, or −1 for an empty list. |
| `nth(xs,k)` | Value at zero-based rank k after ascending sort. Duplicate values occupy separate ranks. Out-of-range ranks throw. |

```genesis
test "columns" {
  let xs=ints("5 -7 3 -3")
  assertEq(prefix(xs),[5,-2,1,-2])
  assertEq(argmin(prefix(xs)),1)
  assertEq(nth(xs,1),-3)
  assertEq(pack(xs),"5 -7 3 -3")
  assertEq(runs([2,2,3,2]),[2,1,1])
}
```
