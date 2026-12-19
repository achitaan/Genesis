# Proving Genesis contracts in Lean 4

Use `check` for types and effects, `test` for named examples, `verify` for examples and finite contract samples, and `prove` for a universal claim about a supported function. A successful proof covers every input of the declared scalar types that satisfies the preconditions. An incorrect or weak specification can still have a valid proof.

## Run a proof

Install [Lean 4](https://lean-lang.org/install/) via elan. This repository pins `leanprover/lean4:v4.19.0` in `lean-toolchain`. Run from the project root. With a standalone toolchain, put its bin directory on PATH or set `LEAN` to the executable. No Mathlib, cloud service or API key is needed.

```sh
./genesis prove applications/verified --json
./genesis prove applications/verified -o out/Verified.lean
lean out/Verified.lean
npm run proof
```

The output path must be new. The command writes a file only after a successful Lean check. `npm run proof` regenerates the [checked module](../proofs/Verified.lean), compares it byte for byte to the saved file, and reruns Lean on it and the [native arithmetic lemma](../proofs/Fold.lean). This command fails when Lean is missing. The normal test suite can skip toolchain-dependent tests on systems without Lean or Rust.

## Read the claim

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
```

The first guarantee alone would allow a function that always returns zero. The other two specify the exact result for an accepted or rejected payment. The [example project](../applications/verified/main.gen) also proves a distance function and a predicate calling it.

1. The compiler checks the import graph. Proof roots are **all functions with an explicit `ensures`** in that graph. A project without a root fails. The JSON result lists the functions and counts. Unrelated code, tests and functions with only `requires` have no standalone theorem.
2. Genesis symbolically evaluates the checked syntax tree and inlines supported calls. Lean sees a definition named `g_debit` and argument names `p0`, `p1` in signature order. Integer arguments range from −9,007,199,254,740,991 through +9,007,199,254,740,991. Booleans are represented by propositions.
3. For a root with preconditions, `feasible_debit` requires an actual input satisfying them. A bounded search tries constants, neighbors and small tuples. Lean checks the witness. Search can fail even for a satisfiable domain.
4. The theorem `valid_debit` conjoins the postconditions and the safety obligations. Every evaluated addition, subtraction and multiplication must stay in range. Preconditions themselves must be safe to evaluate in order. Conditional execution and short-circuiting guard the corresponding obligations. Calls must satisfy callee preconditions. Callee bodies and postconditions are checked in context.
5. Lean checks the generated proof terms. The module reports dependencies with `#print axioms`. The supplied examples use Lean's standard logical foundations. No admitted proofs, user tactics or native decision procedures are inserted. A failed tactic, timeout, missing checker or unsupported expression never counts as success.

The generated comment includes the project digest used by the editor. Recompute the module and compare it to the saved file to check the source association. A digest written inside a file alone cannot authenticate it.

## Catch a failure between samples

Save the following as `bad.gen`.

```genesis
@identity(x:I)I ensures result==x {
  if x==123456 {return 1}
  x
}
```

`./genesis verify bad.gen` passes the current finite sample set. `./genesis prove bad.gen` exits unsuccessfully. Replace the body with `x` and rerun. Another useful check is `@next(x:I)I ensures result>x {x+1}`. Its mathematical result increases, but the maximum Genesis integer overflows. Add `requires x<9007199254740991` to bound the input.

For edits, use `genesis patch ENTRY --input plan.json --prove --verify --dry-run`. The proof gate checks the candidate before any file changes. Existing contracts, their signatures and functions referenced by contract expressions must stay intact. Body changes and new contracts can be proved. Remove `--dry-run` to commit a successful edit. The ordinary patch tests still run. Use version control and review to authorize deliberate changes to a specification.

## Scope and trust

Supported code is pure, synchronous and nonrecursive, with Int and Bool parameters and results. It includes expressions, branches, early returns, local bindings, scalar assignments, comparisons, Boolean logic, addition, subtraction, multiplication, min, max, abs and calls in this fragment. Automation works best on linear arithmetic. It can fail on nonlinear goals. Avoid shadowing and large branch expansions. Division, remainder, loops, collections, floating point, effects, foreign code, recursion and generics are outside this proof fragment. They remain available in executable programs.

Lean checks the generated mathematical statement. Trust the Genesis parser, type checker and translator to model the source faithfully, and the installed Lean environment to check it. Execution also depends on both backends, runtimes and hardware. No claim is made that every compiled binary refines its source. The separate fold lemma establishes the nonnegative remainder formula and an intermediate bound for each eligible bit width. Signed negative inputs still use Rust remainder. Tests exercise both paths. This lemma covers one arithmetic rewrite, not the entire compiler.
