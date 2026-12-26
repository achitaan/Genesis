# Genesis 1.6 · LLVM preview

Genesis is a programming language for coding agents. The compiler checks arithmetic, indexing, termination and declared contracts before it emits LLVM IR. Version 1.6 runs [19 applications](applications/README.md) on Linux x86-64, from a tiny interpreter to a SQLite-backed dashboard.

[Agent guide](Agent.md) · [Applications](applications/README.md) · [Opus and Sonnet trials](study16/README.md) · [Native benchmarks](study15/README.md) · [Validation log](v16/validation.txt) · [Sanitizer log](v16/sanitizers.txt) · [Verifier](v16/verify.hpp) · [LLVM backend](v16/llvm.hpp)

An [experimental compiler for ordinary Python](v20/README.md) is developed separately and does not affect 1.6. [What the experiments found](findings/README.md) sums up every round so far, including those that failed.

## What changed

- **Named fields.** `for [id,kg:1..500] in rows(s)` skips blank rows and binds fields. A ranged field is an integer, or -1 when missing, malformed or out of range.
- **Familiar spellings.** `and`, `or`, `not`, `elif`, `x in "a b"`, `key in table` and `0<=a<b<=n` work alongside the existing operators. `min`, `max` and `satAdd` accept more than two arguments.
- **Fewer declarations.** Tables written through `$`, `?` or `<<` need no declaration. A name assigned with one type in every branch that continues stays visible afterward.
- **Ordinary sums.** Bounds on `ceilMulDiv` results now reach the verifier, so sums of charges are proved without `satAdd`. Inferred helpers can call each other. One charging example went from about 20 seconds of proof time to under one.
- **Provable counters.** Table counters and one-argument `nat` stop at 10^15, so adding and subtracting a few of them is always proved. `mul`, `mulDiv` and `mulDivUp` multiply and scale them with capped results.
- **Ordered loops.** `for id in sortedKeys(t) by -?t[id],id` sorts by integers or text. `continue` skips an iteration and `rows(s,1)` skips a header line.
- **Faster proofs.** Bounds next to products of two unknowns no longer stall the verifier. The slowest trial program went from 49 seconds to under one, and a rare solver crash is gone.
- **Fewer name clashes.** A table can share its name with a variable, and `+=` appends to text locals and `$t[key]`.
- **Agent trials.** [Results](study16/README.md) cover Opus and Sonnet. Python remained faster for both, by about three times on unseen tasks. In the last three rounds every submitted program was correct in both languages, so proofs have not yet shown an advantage in these trials.

Programs accepted by 1.5 keep their meaning with two exceptions. The new words can no longer be used as names, and counters and one-argument `nat` now stop at 10^15 instead of 9007199254740991. Genesis compiles directly to native x86-64 through LLVM. It uses its own proof rules and Z3. The compiler and native executables require neither JavaScript nor Lean. The Linux kit is a preview for local development.

## Quick start

Use the extracted kit or a Git checkout. The kit contains the compiler and native runtime object. On Debian 13, install `gcc libc6-dev libstdc++-14-dev libllvm19 libz3-4 libsqlite3-0 zlib1g-dev`. A source build also needs `make g++ libz3-dev`. The kit includes matching Z3 headers and their license under v07/.deps. For a source build or after editing compiler files, run `make -C v16`. The launcher builds missing binaries automatically. CLI executables link libc statically when eligible. Set GENESIS_DYNAMIC_LIBC=1 to use dynamic libc for a build.

```sh
./genesis --version
./genesis prove applications/transfer07
./genesis test applications/ledger
./genesis run applications/minilang -- '(let n 7 (* n 6))'
./genesis ir applications/pairs > pairs.ll
./genesis build applications/traffic -o traffic-report
./traffic-report applications/traffic/requests.tsv
```

Build output paths must be new. Commands accept a .gen file or a directory containing main.gen. Use `--` before program arguments. Programs can read and modify files. Only run trusted code.

## Named fields

```genesis
@{
  for [id,kg:1..500] in rows(s) {
    if kg<0 {emit(id,"bad")}
    else {?total[id]+=kg emit(id,kg*3+25)}
  }
  for id in sortedKeys(total) {emit(id,?total[id])}
}
```

Run `printf 'a 5\nb 900\n' | ./genesis run study16/parcels.gen`. The output lines are `a 40`, `b bad` and `a 5`. Use `for i,[id,kg] in rows(s)` to keep the physical row index. The middle of a chained comparison must be a name, number or `len(name)`.

## A checked filter

```genesis
@twice(n)=n*2
@{
  for f in rows(s) {
    if len(f)==2 {
      n=nat(f[1],100000)
      if n>=0 {emit(f[0],twice(n))}
    }
  }
}
```

```sh
./genesis prove study15/weighted.gen
printf 'oak 12\nash 7\n' | ./genesis run study15/weighted.gen
```

The helper's unannotated parameters and result default to integers. The compiler derives a symmetric domain for eligible single-expression helpers without explicit contracts, then verifies the full body and every call. Here the magnitude of n must be at most 4503599627370495. Parsing with an upper limit of 100000 satisfies that obligation. Removing the cap makes the call fail verification. Fully typed helpers keep their original domain. Specify an explicit contract for relationships that a shared magnitude bound cannot express.

Use `emit(a,b,...)` in a filter to write space-separated strings and integers followed by LF. It expands to a private output buffer. Use a final string expression instead when exact control over separators is required. See [the state transition example](study15/events.gen).

| Operation | Behavior |
|---|---|
| `x=value` | Declare on first assignment in a block, otherwise update the visible mutable local. Initialize before a branch to use the value afterward. |
| `x=[]` | Defaults to an integer list. A later direct assignment from a known token-producing intrinsic can select an empty token sequence instead. |
| `?d[key]=n` | Set a counter, preserving any text at this key. Use `#d` for a new empty table or `d=indexRows(...)` for a populated one. A comma-separated declaration such as `?a,b` also creates tables. |
| `indexRows(lines,start,k)` | Index by the first k whitespace tokens, joined by one space. Skip short rows. Each key stores a count and the last complete row. Nonpositive k returns an empty table. |
| `repeatAt(t)`, `missingAt(t,domain)` | Return the first duplicate or absent token index respectively, or the length of t. Compare the two positions for input-order validation. |
| `tallies(d,names)` | Format counts in whitespace-separated name order. |
| `advance(d,key,initial,next,graph)` | Initialize absent keys, then update only on a legal edge. Return whether the transition succeeded. |

## Count words

```genesis
@{
  #counts,out
  for word in words(s) {
    ?counts[word]+=1
  }
  for key in sortedKeys(counts) {
    append(out,"rows",key+" "+str(?counts[key])+"\n")
  }
  built(out,"rows")
}
```

Run `printf 'pear apple pear' | ./genesis run study15/count.gen` to get the counts in alphabetical order.

| Compact | Expanded |
|---|---|
| `#d,e` | `let d=table(); let e=table()` |
| `$d[key]` | `lookup(d,key)` |
| `$d[key]=value` | `put(d,key,value)` |
| `?d[key]` | `tally(d,key)` |
| `?d[key]+=delta` | `bump(d,key,delta)` |
| `for x in xs` | `for i,x in xs` with an unused index |

A key can have both a text value and a counter. Use the indexed form when an invariant refers to the iteration number.

## Check a transition

```genesis
@{
  #log
  for i,f in rows(s) {
    if len(f)==0 {log<<""}
    else if edge("draft review\nreview draft live",f[0],f[1]) {
      log<<str(i)+" accepted\n"
    } else {log<<str(i)+" rejected\n"}
  }
  text(log)
}
```

Run `printf 'draft review\nlive draft\n' | ./genesis run study15/rules.gen`. The first line is accepted and the second is rejected.

| Form | Behavior |
|---|---|
| `for i,f in rows(s)` | Split on LF and bind each line as whitespace tokens. Blank lines still count. The index is optional. This loop form reserves the name rows. |
| `f[i]` | Missing text fields yield empty text. Integer lists still require a bounds proof. |
| `nat(s)` | Parse nonnegative digits up to 10^15, returning −1 on failure or a larger value. An optional second argument sets a different cap, up to 9007199254740991. |
| `for x in xs by a,-b` | Visit tokens or rows ordered by integer or text keys. A minus sign sorts integers descending. Ties keep their order. |
| `continue` | Skip to the next iteration. |
| `rows(s,k)` | Skip the first k lines. |
| `mul(a,b)` | Multiply, clamping the result to ±10^15. |
| `mulDiv(a,b,d)`, `mulDivUp(a,b,d)` | Compute a*b/d rounded down or up with a wide intermediate, clamped to 10^15. Return −1 for a negative factor or a nonpositive divisor. |
| `oneOf(x,list)` | Match a complete whitespace-separated token. |
| `edge(graph,x,y)` | Each line lists a source and its allowed targets. Repeated sources contribute additional edges. |
| `flag(b)` | Map true to 1 and false to 0. The verifier models this exactly. |
| `window(t,a,b)` | Clip a half-open token slice to the available range. Reversed bounds yield an empty sequence. |
| `numbered(t,w)` | Group tokens into lines of width w, prefixing each with a zero-based index. Nonpositive widths yield empty text. |
| `d<<s` and `text(d)` | Append and snapshot the buffer at the empty key in table d. |
| `else if` | Chain conditional branches. |

Use `x:=value` to declare a mutable local and `x=value` for later assignments. A `let` binding is immutable. Eligible append-only filters may stream to stdout, so I/O or resource failures may leave partial output.

## Write a checked scan

Save this as `scan.gen`. It sums signed readings, counts positives and tracks the highest value including the initial zero.

```genesis
@[total,positive,peak]{
  total+=x
  if x>0 {positive+=1}
  peak=max(peak,x)
}
```

```sh
./genesis prove scan.gen
printf '5 -10 15 1' | ./genesis run scan.gen
```

The output is `11 3 15`. The bracketed form expands to a normal solve function with a loop over `numbers(s)`. Registers default to zero. Use `@[stock=200,lost]` to set an initial value. The current reading is x and the zero-based position is i. By default the result lists registers in declaration order. Append `->[peak,total]` after the block to select and reorder the output.

For an explicit result contract, the following function needs no handwritten invariant.

```genesis
@count(xs:[I])I
  ensures result>=0 && result<=len(xs)
{
  n:=0
  for i,x in xs {
    if x>0 {n+=1}
  }
  n
}
@=str(count(numbers(s)))
test "empty" {assertEq(count([]),0)}
```

The checker infers that n stays between zero and the number of processed elements. Changing the increment to two breaks the contract. The contract specifies a bound. Proving exactly which values count requires a stronger specification.

## Scan delimited input

This filter counts accepted and rejected rows and sums accepted units. A valid row has two fields, a nonempty name and a positive quantity up to 9,999.

```genesis
@[ok,bad,units] rows(","){
  let n=num(1,9999)
  if len(cols)==2 && cell(0)!="" && n>0 {
    ok+=1
    units=satAdd(units,n)
  } else {bad+=1}
}
```

For input `apple,4` followed by `plum,-2` on the next line, the output is `1 1 4`. Blank lines are skipped. The zero-based physical index is `i`, the row is `row`, and `cols` contains the fields. A missing `cell(k)` is empty. `num(k,upper)` parses the trimmed field with `nat`. Separators are literals with no CSV quoting rules.

For files use `for i,row in lines(path)` inside an IO function. It splits LF, strips a CR immediately before LF, and includes the empty final field after a trailing LF. An unreadable file raises an error. The compiler streams eligible reductions and uses stable snapshots when references may escape. The [source auditor](study11/projects/source/audit.gen) and [traffic report](applications/traffic/main.gen) show both loops and aggregation. Use `append(table,key,text)` to build text, `built(table,key)` for an immutable snapshot and `sortedColumn(table,key)` for sorted values.

## Exact rounding and table operations

```genesis
@fee(units:I)I
  requires units>=0 && units<=1000000
  ensures result>=0 && result<=12500
{ceilMulDiv(units,125,10000)}
test "fractional unit" {assertEq(fee(1),1)}
```

`ceilMulDiv(a,b,d)` rounds the product divided by the divisor up once, using a wide intermediate. It returns −1 for a negative factor or a nonpositive divisor, and clamps oversized answers to 9007199254740991.

Each table key can hold a counter, a text value, a buffer and a numeric column independently. `bump(d,key,delta)` adds with saturation at ±10^15 and `tally(d,key)` reads the count, initially zero. `columnSize` and `columnSum` return zero for absent keys. Sums saturate at each step. `columnRank(d,key,i,fallback)` selects a zero-based rank on a copy, preserving insertion order. Invalid ranks and empty `columnMax(d,key,fallback)` queries return the supplied fallback.

## Prove a result for every element

```genesis
@correct(xs:[I],i:I,x:I)[I]
  requires i>=0 && i<len(xs)
  ensures len(result)==len(xs)
  ensures result[i]==x
  ensures forall(k,len(xs),k!=i => result[k]==xs[k])
{
  out:=xs
  out[i]=x
  out
}
```

The last clause checks that every other reading remains unchanged. An extra write to index zero breaks this contract for some inputs. The compiler rejects the changed function even when no test exercises those inputs. Run `./genesis prove applications/samples` to see the complete example, including a loop that proves its chosen peak is at least as large as every reading.

`forall(k,end,predicate)` binds a fresh integer from zero up to but excluding the nonnegative bound. The predicate must be a Boolean expression over modeled values. Calls inside it are limited to `len`, `min`, `max`, `abs`, `satAdd`, `satMul` and nested `forall`. A loop can quantify over its processed prefix in an invariant. Proof checking happens before optimization.

### How inference works

For an unannotated indexed loop, the verifier proposes lower and upper bounds using the entry values, constants and a finite set of growth rates. It proves initialization and symbolically checks one arbitrary step. Solver counterexamples remove candidates. Each weakening triggers a new check of the complete body, including arithmetic, calls and assertions. Only inductive bounds survive at exit. If the remaining facts cannot establish safety and the supplied contracts, compilation stops. Supply explicit invariants for relationships outside this search, such as conservation between two balances. While loops still require explicit invariants and decreasing measures.

## How compilation works

1. The C++20 frontend resolves relative imports and parses each declaration, including unused functions and tests.
2. The [symbolic checker](v16/verify.hpp) generates proof obligations. A counterexample, inconclusive solver answer, timeout, unsupported construct or exhausted proof budget rejects compilation. Both `check` and `prove` run this pass. There is no flag to skip it.
3. The checked tree lowers directly to [LLVM IR](v16/llvm.hpp). The `ir` command prints this representation. For native builds, [LLVM 19](v16/object.hpp) parses and verifies the module, runs its O3 pipeline, verifies it again and emits an x86-64 object. The system C compiler driver only links objects and libraries. No C++ source is generated for the application.
4. A precompiled [native runtime](v16/runtime.cpp) provides text, collections, files and optional [local services](v16/http.hpp). The executable needs neither LLVM nor Z3 at runtime. Browser controls use JavaScript. The interop demo intentionally invokes Python 3.

### Language and limits

- Scalars include I (−9007199254740991 through 9007199254740991), B and byte strings S. Use [I] for integer lists, T for immutable text sequences and D for mutable tables. Record fields can use previously declared record types. Use `let` for immutable bindings and `:=` for mutable locals.
- Use `requires` for caller obligations and `ensures` for results. Each while loop requires invariants and a decreasing integer measure. Direct recursion requires a postcondition, a decreasing measure and an integer or record result. Await performs an immediate call. There is no concurrent scheduler.
- Indexed iteration uses a snapshot of the sequence. Range loops support bounded additive reductions. The shorthand `@=...` defines a text filter from stdin to stdout. `numbers(s)` accepts at most ten million whitespace-separated signed integers of magnitude at most 100000000. Malformed input yields an empty list. Pure scalar loops over this primitive can scan in batches of 1024 and restore the initial accumulators on invalid input.
- The io effect gates files, program arguments, SQLite and external operations. Whole-file reads over 10 MB use the specified fallback. Line scans have a 4,294,967,295-element limit and need space for the longest line. Splits, slices and tokens may share backing bytes. Tables own inserted keys and copy values saved from streamed rows. Row-local text and lists can be reclaimed when the compiler establishes that references stay inside the iteration. Stable storage lives to program exit or the end of an HTTP request. Local split descriptors use 128 bytes of reusable stack space for up to seven fields. Larger or escaping sequences fall back to stable storage. Concatenation, integer list snapshots and sorting may still copy data.
- `nat(text,upper)` validates nonempty ASCII digits and returns an integer in the requested range or −1. Leading zeros are allowed. `satAdd` and `satMul` explicitly clamp results to the language integer range. Ordinary arithmetic must be proved safe.
- Eleven historical applications were ported to the checked subset. The previous sources remain under legacy07. Release 1.6 does not implement every historical language feature. General-purpose FFI, arbitrary generics, the browser/WebAssembly compiler targets, the editing protocol and independent proof replay remain outside this preview.

### What is trusted

Proofs concern the modeled behavior and the contracts supplied. The compiler, Z3, primitive specifications, native runtime, LLVM and linker are trusted. Many operations, including parsing, table lookups and file reads, use abstract results or bounds. A proof of safe arithmetic or a valid index does not establish database durability, hardware behavior, resource availability, the full correctness of an HTTP service or the intent of a business rule. The proof gate uses no Lean installation or external proof service.

## Reproduce the tests

```sh
make -C v16 test
python3 -B v16/apps.py
python3 -B study15/report.py
```

Python 3 runs the regression and application suites. The last command checks sample counts and reports the recorded benchmark data. Run `v16/sanitize.sh` to instrument the native runtime with GCC AddressSanitizer and UndefinedBehaviorSanitizer in a temporary build. See [the study](study15/README.md) for fresh native timings. To also drive Pulse and Press in Chromium, run `python3 -B v16/apps.py --browser` with Node, Playwright Core installed under playground/node_modules and Chromium at /usr/bin/chromium. The browser harness is optional and its dependencies are excluded from the release archive.

Earlier toolchains remain separate in Git. Use genesis15 for the previous LLVM release, genesis07 for the C++ backend or genesis06 for the historical Node toolchain.
