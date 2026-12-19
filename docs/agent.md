# Genesis 0.5 reference

For text filters use `@{xs:=ints(s) pack(prefix(xs))}` or `@=pack(diff(ints(s)))`. Both define solve with input s. See [column operations](library.md#numeric-columns-and-words-in-05). Use `genesis prove ENTRY --json` on scalar contracts and `patch --prove` to require a [Lean proof](proofs.md) before applying edits.

Standalone UTF-8 .gen files. All declarations visible across relative imports (`import "./math.gen"`). Case sensitive. Use explicit conversions. Declare external calls with extern fn and effects(host). Double-quoted JSON strings, // comments, braces, semicolons after statements. A final expression returns its value. Boolean conditions. Operators + - * / % == != > >= < <= ! && ||. Structural equality, lexical string comparisons. Int / Int truncates toward zero. Signed safe Int, Float, Str, Bool, Unit. Zero-based xs[i] on Str and List throws outside bounds. Only mutable locals can be reassigned. Lists and dictionaries have value semantics. Fresh local accumulators with no escaping aliases can update in place.

```genesis
type Pair { left: Int, right: Int }
enum Status { Ready(Int), Idle }
fn label(s: Status) -> Str { match s { Ready(n) => str(n), Idle => "waiting" } }
fn first<T>(xs: List<T>) -> Option<T> { get(xs, 0) }
fn positive(s: Str) -> List<Int> {
    var out: List<Int> = [];
    let parts = split(s, ",");
    var i = 0;
    while i < len(parts) {
        let x = int(parts[i]);
        i += 1;
        if x <= 0 { continue; } else { out = push(out, x); }
    }
    if len(out) > 0 { out[0] = out[0] + 1; }
    return out;
}
fn counts(names: List<Str>) -> Dict<Int> {
    var d: Dict<Int> = dict();
    for k in names { d = put(d,k,getOr(d,k,0)+1); }
    d
}
```

Compact functions in the same files use @name(x:I)I=x+1 or @name(x:I)I{...}. Aliases I F S B U A mean Int Float Str Bool Unit Any within @ functions. [I] is List<Int>. Write mutable bindings as n:=0 or xs:[I]=[] and use for i:0..n { ... } for an exclusive range. A pipe inserts its left side as the first argument. Example `xs |> filter(|x|x>0) |> sum`. See [compact syntax](compact.md). New built-ins include fill(n,x), bytes(integerList), utf8(s), fromUtf8(bytes), hex(bytes), readBytes(path), writeBytes(path,bytes), xor32(a,b), shl32(x,n), shr32(x,n), and32(a,b), or32(a,b), add32(a,b), mul32(a,b).

Call name(arg, arg). No methods, ++, ternary or bitwise operators. Compound += -= *= /= %= on local variables only. Use break and continue in loops. Immutable records e.g. `let p = Pair { left: 4, right: 8 }; p.left`. Annotate empty and None mutable bindings. Option<T> = Some(v) or None, Result<T,E> = Ok(v) or Err(e). Use exhaustive match with expression arms or check .is_some / .is_none / .is_ok / .is_err before .value or .error.

Pure built-ins, always in scope

- str(x), int(x) parses signed decimal or truncates a number, float(x), parseIntOpt(s), min(a,b), max(a,b), abs(n), floor(x), ceil(x), round(x), sqrt(x), pow(x,n).
- len(s), slice(s,start,end) end exclusive, contains(s,sub), split(s,sep), join(strings,sep), trim(s), lower(s), upper(s), ascii(s) first UTF-16 code unit, char(code), startsWith(s,t), endsWith(s,t), replace(s,old,new) all occurrences, indexOf(s,t) first index or -1, repeat(s,n).
- Lists support len, slice, contains. range(start,end) increasing Ints end exclusive. push(xs,x), concat(xs,ys), reverse(xs), sortInts(xs), sortStrings(xs) ascending, uniqueStrings(xs), sum(ints), map(xs,|x| x+1), filter(xs,|x| x>0), fold(xs,0,|a,x| a+x), flatMap(xs,|x| [x,x]). any, every, find take predicates. get(xs,i) and find return Option. unwrapOr(opt,fallback). sortBy(xs,|x| x.left) stable ascending Int or Str. groupBy(xs,key) and countBy(xs,key) use Str keys, return dictionaries of lists and counts.
- String keys only. put(d,key,value) and removeKey(d,key) return new dictionaries. lookup(d,key) returns Option. keys(d) returns List<Str>. json(x), parseJson(s), field(obj,key).
- `fn main() -> Unit effects(io) { print(args()); }` Tests like `test "addition" { assertEq(1+2, 3); }`. Use genesis check main.gen --json, genesis focus main.gen name, genesis test main.gen when permitted.
