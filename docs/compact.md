> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Compact Genesis

The same parser accepts both forms in one .gen file. Short notation is optional. It changes the text an agent has to generate and read. The type checker and execution targets are shared.

```genesis
@twice(x:I)I=x*2
@score(xs:[I])I{
  total:=0
  for x in xs {if x>0 {total+=twice(x)}}
  total
}
@main!io{print([3,-1,4] |> score)}
test "positive only" {assertEq(score([3,-1,4]),14)}
```

| Short form | Expanded meaning |
|---|---|
| `@twice(x:I)I=x*2` | `fn twice(x:Int)->Int{x*2}` |
| `@main!io{...}` | `fn main()->Unit effects(io){...}` |
| `async @load(url:S)S!net{...}` | `async fn load(url:Str)->Str effects(net){...}` |
| `I F B S U A` | Int, Float, Bool, Str, Unit and Any inside an @ function |
| `[I]`, `[[S]]` | List<Int>, List<List<Str>> |
| `v:=42` | `var v=42` |
| `xs:[I]=[]` | `var xs:List<Int>=[]` |
| `for i:0..n {...}` | `for i in range(0,n) {...}` |
| `a \|> f(b) \|> g` | `g(f(a,b))` |

Use `let` for immutable locals. Parentheses around zero arguments and the Unit result type are optional in @ definitions. A single-expression function can use `=`. Both forms accept contracts and semicolons. Use full names for types outside @ definitions, including records, extern signatures and tests. A user type named I, F, B, S, U or A should be referenced from long-form functions. For a pipe inside a larger expression, use explicit parentheses around the pipeline. A range is half-open and resolves the name `range` in scope. Calling a local function of that name changes what is iterated.

```sh
./genesis compact applications/traffic
./genesis compact applications/pulse/stats.gen --json
./genesis focus applications/pulse measure --json
```

`compact` emits a view of the entry file and leaves all files on disk unchanged. The converter first attempts shortened tokens and spelling changes. It reparses the candidate and compares its syntax tree without locations. On a mismatch it tries whitespace compression alone, then uses the original text. Comments can be omitted. `fmt` preserves the chosen grammar. For edits use the original file's `focus` result and project digest. A body edit can convert an expression-bodied function to a block. The rename operation updates references inside pipes too. [Editing details](cli.md).


## Stdin filters in 0.5

`@{...}` and `@=expr` declare `@solve(s:S)S` with the same checked signature. A file may have only one solve function. With no main, direct Node execution and native execution read UTF-8 stdin once and print the returned string verbatim. The browser module exports solve. Imports do not invoke it. Renaming a filter via patch expands its signature.

```genesis
@=pack(diff(ints(s)))
```

For input `10 12 7 8` this returns `2 -5 1`. See [column operations](library.md#numeric-columns-and-words-in-05).
