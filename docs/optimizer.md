> **Historical reference.** This page describes earlier releases. Genesis 0.6 requires [compiler proofs](proofs.md) and supports a smaller language. See the [current syntax guide](agent.md).

# Local collection optimization

Genesis lists and dictionaries have value semantics. An update must preserve any earlier version that the program can still read. The compiler can reuse a private container for certain updates. The same analysis runs for Node and browser functions.

```genesis
fn prefix(xs: List<Int>) -> List<Int> {
    var sums = [0];
    for x in xs {
        sums = push(sums, sums[len(sums)-1] + x);
    }
    sums
}

fn counts(words: List<Str>) -> Dict<Int> {
    var totals: Dict<Int> = dict();
    for word in words {
        totals = put(totals, word, getOr(totals, word, 0) + 1);
    }
    totals
}
```

The list loop appends in place. Its cumulative copying work drops from a triangular number of elements to the amortized growth cost of a JavaScript array. The dictionary loop updates one own property at a time, including keys such as `"__proto__"`. Returning the container ends local ownership, so the caller sees the completed value. Indexed writes such as `sums[i] = total;` still check bounds and evaluate the assigned value before the bounds check.

## Where it applies

- A mutable local starts at a fresh list literal, `range(...)`, or `dict()`. A named type annotation, when present, must be the matching List or Dict type. A collection received from a caller has no ownership guarantee.
- The compiler recognizes `xs = push(xs, item)`, `xs[i] = value`, and `d = put(d, key, value)`. Nested values and values read from a collection can remain shared.
- Indexes and length reads are safe. The first argument to the builtins `len`, `get`, `lookup`, `getOr`, `contains`, `keys` and `hasField` can also be read without ending ownership. A user function or local with a builtin's name always retains its own behavior.
- Storing, returning, iterating over or capturing the container, passing it to unknown code and rebinding it all end optimization for that binding. An escape inside a loop can be visible on the next iteration. The compiler then cancels tentative in-place writes in all enclosing loops that share the same binding. Locals allocated afresh within a loop still get a new ownership window per iteration.
- The analysis is conservative across branch joins. An escape in one branch can disable optimizations in another. Passing data through an identity function or reinitializing an existing variable can also forgo optimization.

```genesis
fn snapshots() -> List<List<Int>> {
    var xs = [0];
    var versions: List<List<Int>> = [];
    for i in range(0, 3) {
        xs[0] = i;
        versions = push(versions, xs);
    }
    versions
}
```

This returns `[[0], [1], [2]]`. Appending to `versions` can reuse its storage. The assignment to `xs[0]` keeps the earlier snapshots intact by copying.

## Checking the optimization

The compiler API accepts `compile(entry, { optimize: false })` to emit the copy-based reference path. The default enables optimization. After building, run `node --test tests/optimizer.test.mjs` to compare both modes, exercise escaping references and test shadowed names. The analysis in `compiler/optimizer.ts` operates on lexical bindings and never mutates cached syntax trees.
