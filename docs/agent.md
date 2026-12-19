# Genesis 0.6 agent reference

Use `.gen` files. Imports such as `import "./math.gen"` share one namespace. Every reachable declaration must pass the compiler's [proof checks](proofs.md), including unused functions in imported files.

```genesis
@debit(balance:I,amount:I)I
  requires balance>=0 && amount>=0
  ensures result>=0 && result<=balance
  ensures amount<=balance => result==balance-amount
  ensures amount>balance => result==balance
{
  if amount>balance {return balance}
  balance-amount
}

@main!io{print(debit(100,37))}
test "insufficient funds" {assertEq(debit(10,11),10)}
```

- `I`, `B`, `S` and `[I]` mean `Int`, `Bool`, `Str` and `List<Int>`. Omit the return type for Unit. `@f(x:I)I=x` is a short function. Use a braced body for contracts.
- `x:=0` introduces a mutable local. `x+=1` updates it. Use distinct local names. Parameters are immutable. A final expression supplies the return value. `if` branches and early `return` are supported.
- Keep intermediate integers in ±9,007,199,254,740,991. Use positive constant divisors. Division truncates toward zero. Put guards before expressions that depend on them. `&&`, `||` and `=>` short circuit.
- For an index `i` prove `i>=0 && i<len(xs)`. For `while` supply both an invariant and a decreasing integer. For simple sums use `for i:0..n {total+=rate}` or `for i:0..n {total+=i}` with `n` bounded above by 10,000,000.
- Use `@solve(s:S)S{...}` for stdin and `unwrapOr(parseIntOpt(s),0)` for a total decimal conversion. Clamp or guard the resulting integer before performing arithmetic.
- Specify the required behavior with `ensures`. Without a postcondition the compiler still verifies safety. Use `test` to pin concrete cases.

## Edit cycle

```sh
genesis check PROJECT --json
genesis focus PROJECT main.debit --json
genesis patch PROJECT --input edits.json --dry-run --json
genesis patch PROJECT --input edits.json --json
genesis prove PROJECT --json
```

Use the `base` and `id` from `focus` for the edit. For a body edit send only the contents inside the braces. Unproved but typed source remains inspectable for repair. Every candidate is rechecked and must preserve existing specifications and pass embedded tests. See the [edit protocol](cli.md).
