# What a successful Genesis build proves

In the 0.6 preview, every compiler target uses the same mandatory checker. It runs inside Genesis on Node or in the playground. Neither a prover installation nor network access is needed. No CLI flag disables verification.

## Start with a boundary

```genesis
@inc(x:I)I
  requires x<9007199254740991
  ensures result==x+1
  ensures result>x
{
  x+1
}
```

Genesis `Int` spans −9,007,199,254,740,991 through 9,007,199,254,740,991. Remove the `requires` clause and the addition fails at the maximum integer. Replace the body with `x` and it fails the specified result. The compiler refuses both builds. Callers must establish the precondition before calling `inc`.

A function without an `ensures` clause still has to satisfy the built-in obligations. For example, an unchecked index, a possible overflow, a failing assertion or an unproved loop blocks compilation. A safe constant function can pass these checks even if the caller wanted a different answer. **Specify the behavior that matters.** Tests are also checked and each assertion in a test concerns the inputs used there.

## Prove a loop

```genesis
@redistribute(n:I)I
  requires n>=0
  ensures result==n
{
  left:=n
  right:=0
  while left>0
    invariant left>=0 && right>=0
    invariant left==n-right
    decreases left
  {
    left-=1
    right+=1
  }
  right
}
```

Genesis checks each invariant on entry. It replaces every integer the loop may modify with a fresh symbolic integer. It then assumes the invariants and checks an arbitrary iteration where the condition holds. Arithmetic must be safe, the invariants must hold again and the measure must start nonnegative and strictly decrease. At exit the invariants and the false guard imply `left==0` and `right==n`. The proof covers every permitted `n`, including zero. A termination proof places no practical time bound on a run.

Two simpler forms use dedicated rules. Genesis symbolically unrolls literal integer lists. It recognizes `for i:lo..hi {sum+=k}` where `k` is an invariant integer variable or literal, and `for i:0..n {sum+=i}`. Subtraction works too. For a nonnegative count `m` the total changes are `m*k` and `m*(m-1)/2`. Each prefix is monotone for a fixed input, so bounding the initial and final accumulator suffices. The compiler also checks the 10,000,000 element range limit and intermediate arithmetic in the replacements. Empty ranges contribute zero. Optimized builds emit arithmetic directly. The playground can turn folding off while proof checking stays on.

## Evidence and replay

```sh
./genesis check applications/certified
./genesis prove applications/certified -o out/certified.gproof
./genesis prove applications/certified --input out/certified.gproof --json
npm run proof
```

The output path must be new. A record holds the project digest, declaration summaries, source lines, rules and arithmetic evidence. Each entry or imported module contributes to the project identity. Replay rechecks the program and requires the regenerated record to match, then checks its arithmetic certificates. Changed sources or altered certificates fail. Replay trusts the Genesis front end and proof rules. A `.gproof` file alone cannot authorize compilation.

[Proof search](../compiler/proof.ts) evaluates a typed program symbolically. Integers use affine expressions, branches split the path conditions and calls expand checked bodies. Division by a positive integer constant is expressed using an integer quotient and signed remainder. Products of two symbolic values use conservative interval bounds. This can lose relationships and reject valid programs. Unmodeled operations on reachable paths, exhausted budgets and inconclusive required checks all fail closed.

[The arithmetic kernel](../compiler/kernel.ts) uses exact BigInt arithmetic. A row `[c,a,b]` denotes `c + ax + by ≥ 0`. Negating an integer inequality `e ≥ 0` adds the row `−e−1 ≥ 0`. Search first tries opposite bounds, then Fourier–Motzkin elimination. Two arithmetic evidence forms are accepted.

- **Contradiction.** Nonnegative integer weights must cancel every variable in the original rows and yield a strictly negative constant. For example, adding `x−1 ≥ 0` and `−x ≥ 0` gives `−1 ≥ 0`. Such a path is impossible.
- **Witness.** The proposed integer values must satisfy every row. A function with preconditions needs at least one inhabited input path in the modeled domain. This prevents a contradictory precondition from proving an arbitrary result.

A separate check validates the evidence produced by search. A constant expression or direct structural rule can finish an obligation without a certificate. Branch pruning can require several certificates. The counts therefore differ.

## Scope and trust

| Supported now | Limits |
|---|---|
| Integer and Boolean parameters, return values and local bindings | No floats, nonlinear theorem prover or arbitrary precision source integers |
| Branching, early returns, nonrecursive calls, assertions, `requires` and `ensures` | No recursion, foreign declarations, async code or higher-order callbacks |
| Text literals, concatenation, lengths, indexing, rendering of scalars, `unwrapOr(parseIntOpt(s), fallback)` | Unknown parsed text may represent any safe integer. Unknown text equality is generally unsupported |
| Integer lists, checked reads and writes, `fill`, `range`, `push`, `concat`, `reverse`, `sortInts`, `argmin`, `argmax` and `nth` | Some operations prove only length or index bounds. Sorting order and arbitrary element relationships generally need more rules |
| Inductive `while` and the `for` forms above | Only integers may be carried as modified bindings through inductive loops. No `break` or `continue` |
| `print` and the `solve(s:S)S` stdin adapter | Files, network, databases and general host effects remain outside the verified subset |

Preconditions on indexed containers should use lengths. List inputs must contain safe integers. String lengths use UTF-16 code units. Input list and text lengths are modeled up to 2³²−1. Runtime input and contract checks remain at the boundaries. A generated ES module snapshots integer list arguments during validation.

The trusted implementation includes parsing, type checking, symbolic semantics, loop rules, the arithmetic checker, built-in specifications, lowering, runtimes and the target toolchain. This is a source-level proof system. There is no machine-code correctness proof. The model assumes well-behaved host primitives, successful I/O and sufficient memory and stack. It makes no guarantee about resource exhaustion, latency, malicious host modifications or unstated specifications.

## Diagnosing failures

| Code | Meaning and response |
|---|---|
| `E_UNPROVED` | A required property did not follow. A reported assignment is a candidate in the symbolic model. Check it against the source, especially for abstract products and text. |
| `E_PROOF_FRAGMENT` | A reachable construct has no rule. Use a supported operation or isolate the verified calculation in a smaller project. |
| `E_PROOF_LIMIT` | Search exhausted a budget. Simplify paths and intermediate expressions. |
| `E_CERTIFICATE` | Replay differs from the checked project. Inspect the change before producing fresh evidence. |
| `E_PROOF_CHANGE` | An agent patch altered an existing contract or a function used to express it. Review specification changes directly in source control. |
