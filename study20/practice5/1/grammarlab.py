"""LL(1) grammar workbench.

    expr -> term rest | ...     add productions (_ is the empty string)
    :first  :follow  :table     show the computed sets or the parse table
    :nullable                   show the symbols that can be empty
    :check                      report unreachable, unproductive and conflicting rules
    :parse TOKENS               parse with the current grammar and print the tree
    :clear                      forget the grammar

The left side of the first rule is the start symbol. Names that never appear on
a left side are terminals.
"""

import sys
from itertools import count

EMPTY = "_"
END = "$"


class GrammarError(Exception):
    pass


# A grammar is a dict from nonterminal to a list of right sides (tuples).

def parse_rule(line):
    left, _, right = line.partition("->")
    names = left.split()
    if len(names) != 1:
        raise GrammarError("the left side must be a single name")
    if names[0] in (EMPTY, END, "|"):
        raise GrammarError(f"'{names[0]}' cannot be defined")
    alternatives = []
    for option in right.split("|"):
        symbols = tuple(option.split())
        if not symbols:
            raise GrammarError(f"an alternative is blank; write {EMPTY} for the empty string")
        if END in symbols:
            raise GrammarError(f"'{END}' is reserved for the end of input")
        if EMPTY in symbols:
            if len(symbols) > 1:
                raise GrammarError(f"{EMPTY} must stand alone")
            symbols = ()
        alternatives.append(symbols)
    return names[0], alternatives


def add_rule(grammar, line):
    name, alternatives = parse_rule(line)
    known = grammar.get(name, [])
    repeated = [a for i, a in enumerate(alternatives) if a in known or a in alternatives[:i]]
    if repeated:
        raise GrammarError(f"duplicate rule: {show_rule(name, repeated[0])}")
    grammar[name] = known + alternatives


def show_rule(name, symbols):
    return f"{name} -> {' '.join(symbols) or EMPTY}"


def rules(grammar):
    return [(name, right) for name, options in grammar.items() for right in options]


def terminals(grammar):
    found = dict.fromkeys(s for _, right in rules(grammar) for s in right if s not in grammar)
    return list(found)


# Set computations. Each repeats a pass over the rules until nothing changes.

def closure(grammar, seed, grows):
    """Grow a set of names: add a rule's name when grows(right side, set) holds."""
    found = set(seed)
    while True:
        new = {name for name, right in rules(grammar) if grows(right, found)} - found
        if not new:
            return found
        found |= new


def nullable_names(grammar):
    return closure(grammar, (), lambda right, found: all(s in found for s in right))


def productive_names(grammar):
    return closure(
        grammar, (), lambda right, found: all(s in found or s not in grammar for s in right)
    )


def reachable_names(grammar, start):
    seen = {start}
    pending = [start]
    while pending:
        for right in grammar[pending.pop()]:
            for symbol in right:
                if symbol in grammar and symbol not in seen:
                    seen.add(symbol)
                    pending.append(symbol)
    return seen


def first_of(symbols, first, nullable):
    """FIRST of a sequence, and whether the whole sequence can be empty."""
    result = set()
    for symbol in symbols:
        result |= first.get(symbol, {symbol})
        if symbol not in nullable:
            return result, False
    return result, True


def first_sets(grammar, nullable):
    first = {name: set() for name in grammar}
    changed = True
    while changed:
        changed = False
        for name, right in rules(grammar):
            found, _ = first_of(right, first, nullable)
            if not found <= first[name]:
                first[name] |= found
                changed = True
    return first


def follow_sets(grammar, start, first, nullable):
    follow = {name: set() for name in grammar}
    follow[start].add(END)
    changed = True
    while changed:
        changed = False
        for name, right in rules(grammar):
            for index, symbol in enumerate(right):
                if symbol not in grammar:
                    continue
                found, can_vanish = first_of(right[index + 1:], first, nullable)
                if can_vanish:
                    found |= follow[name]
                if not found <= follow[symbol]:
                    follow[symbol] |= found
                    changed = True
    return follow


def analyse(grammar):
    """Return everything the reports and the parser need, as one dictionary."""
    if not grammar:
        raise GrammarError("the grammar is empty")
    start = next(iter(grammar))
    nullable = nullable_names(grammar)
    first = first_sets(grammar, nullable)
    follow = follow_sets(grammar, start, first, nullable)
    table = {}
    for name, right in rules(grammar):
        lookahead, can_vanish = first_of(right, first, nullable)
        if can_vanish:
            lookahead = lookahead | follow[name]
        for token in lookahead:
            table.setdefault((name, token), []).append(right)
    return {
        "start": start,
        "nullable": nullable,
        "first": first,
        "follow": follow,
        "table": table,
        "conflicts": {cell: options for cell, options in table.items() if len(options) > 1},
    }


# Table-driven parsing

def parse_tokens(grammar, facts, tokens):
    """Return the parse tree as nested (symbol, children) pairs."""
    if facts["conflicts"]:
        raise GrammarError("the grammar is not LL(1); see :check")
    table = facts["table"]
    tokens = [*tokens, END]
    position = 0
    root = (facts["start"], [])
    stack = [root]
    while stack:
        symbol, children = stack.pop()
        token = tokens[position]
        if symbol not in grammar:
            if symbol != token:
                raise GrammarError(syntax_message(position, token, [symbol]))
            position += 1
            continue
        if (symbol, token) not in table:
            expected = sorted(t for name, t in table if name == symbol)
            raise GrammarError(syntax_message(position, token, expected))
        children.extend((part, []) for part in table[symbol, token][0])
        stack.extend(reversed(children))
    if tokens[position] != END:
        raise GrammarError(syntax_message(position, tokens[position], [END]))
    return root


def syntax_message(position, token, expected):
    found = "end of input" if token == END else f"'{token}'"
    wanted = " ".join("end of input" if t == END else t for t in expected)
    return f"syntax error at token {position + 1}: found {found}, expected {wanted}"


def tree_lines(grammar, node, prefix=""):
    symbol, children = node
    if symbol in grammar and not children:
        children = [(EMPTY, [])]
    for index, child in enumerate(children, start=1):
        last = index == len(children)
        yield f"{prefix}{'`-' if last else '|-'} {child[0]}"
        yield from tree_lines(grammar, child, prefix + ("   " if last else "|  "))


# Reports. Each takes the grammar and its facts, and yields lines.

def report_sets(kind):
    def report(grammar, facts):
        width = max(map(len, grammar))
        for name in grammar:
            members = sorted(facts[kind][name])
            if kind == "first" and name in facts["nullable"]:
                members.append(EMPTY)
            yield f"{name:<{width}} : {' '.join(members)}".rstrip()
    return report


def report_nullable(grammar, facts):
    yield " ".join(name for name in grammar if name in facts["nullable"]) or "none"


def report_table(grammar, facts):
    numbered = dict(zip(rules(grammar), count(1)))
    for (name, right), number in numbered.items():
        yield f"{number:>3}. {show_rule(name, right)}"
    columns = [*terminals(grammar), END]
    rows = [["", *columns]]
    for name in grammar:
        cells = (facts["table"].get((name, token), []) for token in columns)
        choices = ("/".join(str(numbered[name, right]) for right in cell) for cell in cells)
        rows.append([name, *(choice or "." for choice in choices)])
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        yield "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()


def report_check(grammar, facts):
    clean = True
    reachable = reachable_names(grammar, facts["start"])
    productive = productive_names(grammar)
    for name in grammar:
        if name not in reachable:
            clean = False
            yield f"{name} is unreachable from {facts['start']}"
        if name not in productive:
            clean = False
            yield f"{name} can never produce a finished string"
    for name, token in sorted(facts["conflicts"]):
        clean = False
        options = " and ".join(show_rule(name, r) for r in facts["conflicts"][name, token])
        yield f"conflict on '{token}': {options}"
    if clean:
        yield "the grammar is LL(1) with no useless rules"


REPORTS = {
    ":first": report_sets("first"),
    ":follow": report_sets("follow"),
    ":nullable": report_nullable,
    ":table": report_table,
    ":check": report_check,
}


def handle(grammar, line):
    """Carry out one input line and return the lines to print."""
    command, *args = line.split()
    if not command.startswith(":"):
        if "->" not in line.split():
            raise GrammarError("expected a rule 'name -> symbols' or a :command")
        add_rule(grammar, line)
        return []
    if command == ":parse":
        tree = parse_tokens(grammar, analyse(grammar), args)
        return [tree[0], *tree_lines(grammar, tree)]
    if command != ":clear" and command not in REPORTS:
        raise GrammarError(f"unknown command '{command}'")
    if args:
        raise GrammarError(f"{command} takes no arguments")
    if command == ":clear":
        grammar.clear()
        return []
    return list(REPORTS[command](grammar, analyse(grammar)))


def main():
    grammar = {}
    for number, line in enumerate(sys.stdin, start=1):
        line = line.partition("#")[0].strip()
        if not line:
            continue
        try:
            output = handle(grammar, line)
        except GrammarError as error:
            print(f"line {number}: {error}")
            continue
        if line.startswith(":"):
            print(line)
            for text in output:
                print(f"  {text}")


if __name__ == "__main__":
    main()
