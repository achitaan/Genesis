Implement three independent pure functions, each in its own file with the basename shown. Your assignment specifies the suffix and signature. All output uses plain unsigned decimal notation, no padding or extra whitespace. Inputs contain ASCII decimal integers separated by one literal space, with no final newline. All specified integer operations fit in signed 53-bit safe integers. Do not hardcode answers, print, read files, use external libraries, use mutable globals, spawn processes, use concurrency, or define main. Use the standard library. Aim for high execution speed and accurate answers. Use the specified algorithms to make the comparison meaningful. Allocate arrays with amortized-linear construction. The grader calls solve on one input at a time.

### primes
Input n, from 0 through 3000000. Use the sieve of Eratosthenes with one indexed flag per integer and mark multiples starting at p*p. Output the count of primes less than or equal to n, a space, then their sum without reducing it. Example 10 gives 4 17. Use the sieve, not trial division.

### grid
Input width height seed, each dimension 1 through 3000, seed 0 through 1000. Find the minimum path cost from (0,0) to (height-1,width-1), moving down or right by one cell. Include both endpoints. Cost at zero-based (r,c) is 1 + ((r*1237 + c*3571 + r*c + seed) % 1021). Output the minimum total. Use row-major dynamic programming with a single mutable array of width elements, no search. Example 1 1 20 gives 21.

### rank
Input n seed, n from 0 through 900000 and seed from 1 through 2147483646. Start with x = seed, generate n numbers by repeatedly updating x = (x*48271) % 2147483647 and appending x after each update. Sort all numbers numerically ascending using the standard library. Output the sum modulo 1000000007 of (i+1)*sorted[i] for zero-based i. Reduce at each step so the accumulator stays within safe integers. Example 1 1 gives 48271.
# Genesis 0.3 reference

Standalone UTF-8 .gen files. All declarations visible across relative imports (`import "./math.gen"`). Case sensitive. No implicit conversions or host escapes. Double-quoted JSON strings, // comments, braces, semicolons after statements. A final expression returns its value. Boolean conditions. Operators + - * / % == != > >= < <= ! && ||. Structural equality, lexical string comparisons. Int / Int truncates toward zero. Signed safe Int, Float, Str, Bool, Unit. Zero-based xs[i] on Str and List throws outside bounds. Only var locals can be reassigned. Lists and dictionaries have value semantics. Fresh local accumulators with no escaping aliases can update in place.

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

Call name(arg, arg). No methods, ++, ternary or bitwise operators. Compound += -= *= /= %= on local variables only. Use break and continue in loops. Immutable records e.g. `let p = Pair { left: 4, right: 8 }; p.left`. Annotate empty and None mutable bindings. Option<T> = Some(v) or None, Result<T,E> = Ok(v) or Err(e). Use exhaustive match with expression arms or check .is_some / .is_none / .is_ok / .is_err before .value or .error.

Pure built-ins, always in scope

- str(x), int(x) parses signed decimal or truncates a number, float(x), parseIntOpt(s), min(a,b), max(a,b), abs(n), floor(x), ceil(x), round(x), sqrt(x), pow(x,n).
- len(s), slice(s,start,end) end exclusive, contains(s,sub), split(s,sep), join(strings,sep), trim(s), lower(s), upper(s), ascii(s) first UTF-16 code unit, char(code), startsWith(s,t), endsWith(s,t), replace(s,old,new) all occurrences, indexOf(s,t) first index or -1, repeat(s,n).
- Lists support len, slice, contains. range(start,end) increasing Ints end exclusive. push(xs,x), concat(xs,ys), reverse(xs), sortInts(xs), sortStrings(xs) ascending, uniqueStrings(xs), sum(ints), map(xs,|x| x+1), filter(xs,|x| x>0), fold(xs,0,|a,x| a+x), flatMap(xs,|x| [x,x]). any, every, find take predicates. get(xs,i) and find return Option. unwrapOr(opt,fallback). sortBy(xs,|x| x.left) stable ascending Int or Str. groupBy(xs,key) and countBy(xs,key) use Str keys, return dictionaries of lists and counts.
- String keys only. put(d,key,value) and removeKey(d,key) return new dictionaries. lookup(d,key) returns Option. keys(d) returns List<Str>. json(x), parseJson(s), field(obj,key).
- `fn main() -> Unit effects(io) { print(args()); }` Tests like `test "addition" { assertEq(1+2, 3); }`. Use genesis check main.gen --json, genesis focus main.gen name, genesis test main.gen when permitted.
