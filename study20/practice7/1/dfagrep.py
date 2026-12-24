"""Compile patterns to minimal automata and use them.

Commands, one per line:
    pattern NAME = REGEX     compile and remember a pattern
    show NAME                print the minimal automaton as a table
    test NAME TEXT           does the whole text match?
    find NAME TEXT           leftmost-longest matches inside the text
    samples NAME COUNT       shortest strings of the language, in order
    compare NAME NAME        equal, subset, or a string that tells them apart

Syntax: literals, . [a-z] [^a-z] \\d \\w \\s, grouping, | * + ? {m} {m,} {m,n},
& (intersection) and ! (complement).  `<name>` inserts an earlier pattern.
"""

import sys
from collections import deque
from string import ascii_letters, digits, printable

ALPHABET = frozenset(c for c in printable if c == " " or not c.isspace())
CLASSES = {"d": frozenset(digits), "w": frozenset(ascii_letters + digits + "_"), "s": frozenset(" ")}
MAX_STATES = 2000


class PatternError(Exception):
    pass


# Patterns are parsed straight into a Brzozowski-style term algebra.  Terms are
# nested tuples; the constructors below normalise them so that a pattern has
# only finitely many different derivatives.

EMPTY = ("set", frozenset())            # matches nothing
EPSILON = ("eps",)                      # matches only the empty string
ANYTHING = ("not", EMPTY)


def seq(left, right):
    if EMPTY in (left, right):
        return EMPTY
    if left == EPSILON:
        return right
    if right == EPSILON:
        return left
    if left[0] == "seq":                # keep sequences right-nested
        return ("seq", left[1], seq(left[2], right))
    return ("seq", left, right)


def members(tag, terms):
    for term in terms:
        if term[0] == tag:
            yield from term[1]
        else:
            yield term


def alt(*terms):
    found = set(members("alt", terms))
    if ANYTHING in found:
        return ANYTHING
    letters = frozenset().union(*(t[1] for t in found if t[0] == "set"))
    found = {t for t in found if t[0] != "set"}
    if letters:
        found.add(("set", letters))
    if len(found) == 1:
        return found.pop()
    return ("alt", frozenset(found)) if found else EMPTY


def both(*terms):
    found = set(members("and", terms)) - {ANYTHING}
    if EMPTY in found:
        return EMPTY
    if len(found) == 1:
        return found.pop()
    return ("and", frozenset(found)) if found else ANYTHING


def negate(term):
    return term[1] if term[0] == "not" else ("not", term)


def star(term):
    if term[0] == "star" or term in (EMPTY, EPSILON):
        return EPSILON if term == EMPTY else term
    return ("star", term)


def nullable(term):
    tag = term[0]
    if tag == "seq":
        return nullable(term[1]) and nullable(term[2])
    if tag == "alt":
        return any(map(nullable, term[1]))
    if tag == "and":
        return all(map(nullable, term[1]))
    if tag == "not":
        return not nullable(term[1])
    return tag in ("eps", "star")


def derive(term, ch):
    """The term matching what may follow `ch` in the language of `term`."""
    tag = term[0]
    if tag == "set":
        return EPSILON if ch in term[1] else EMPTY
    if tag == "eps":
        return EMPTY
    if tag == "seq":
        first = seq(derive(term[1], ch), term[2])
        return alt(first, derive(term[2], ch)) if nullable(term[1]) else first
    if tag == "star":
        return seq(derive(term[1], ch), term)
    if tag == "not":
        return negate(derive(term[1], ch))
    combine = alt if tag == "alt" else both
    return combine(*(derive(t, ch) for t in term[1]))


def partition(term):
    """Split the alphabet into blocks that `term` cannot tell apart."""
    blocks = {ALPHABET}
    stack = [term]
    while stack:
        node = stack.pop()
        if node[0] == "set":
            blocks = {part for b in blocks for part in (b & node[1], b - node[1]) if part}
        elif node[0] in ("alt", "and"):
            stack.extend(node[1])
        else:
            stack.extend(node[1:])
    return blocks


class Reader:
    """Recursive-descent parser for the pattern syntax."""

    def __init__(self, text, known):
        self.text, self.known, self.pos = text, known, 0

    def peek(self):
        return self.text[self.pos:self.pos + 1]

    def next(self, context="pattern"):
        ch = self.peek()
        if not ch:
            raise PatternError(f"{context} ends too early")
        self.pos += 1
        return ch

    def skip(self, ch):
        if self.peek() == ch:
            self.pos += 1
            return True
        return False

    def parse(self):
        term = self.alternatives()
        if self.peek():
            raise PatternError(f"unexpected {self.peek()!r} at position {self.pos + 1}")
        return term

    def alternatives(self):
        term = self.intersection()
        while self.skip("|"):
            term = alt(term, self.intersection())
        return term

    def intersection(self):
        term = self.sequence()
        while self.skip("&"):
            term = both(term, self.sequence())
        return term

    def sequence(self):
        items = []
        while self.peek() and self.peek() not in "|&)":
            items.append(self.repeated())
        term = EPSILON
        for item in reversed(items):
            term = seq(item, term)
        return term

    def repeated(self):
        if self.skip("!"):
            return negate(self.repeated())
        term = self.single()
        while self.peek() and self.peek() in "*+?{":
            op = self.next()
            if op == "*":
                term = star(term)
            elif op == "+":
                term = seq(term, star(term))
            elif op == "?":
                term = alt(term, EPSILON)
            else:
                term = self.counted(term)
        return term

    def counted(self, term):
        end = self.text.find("}", self.pos)
        low, comma, high = self.text[self.pos:end].partition(",")
        if end < 0 or not low.isdigit() or (high and not high.isdigit()):
            raise PatternError("a count looks like {2}, {2,} or {2,5}")
        self.pos = end + 1
        low, high = int(low), int(high) if high else None
        if max(low, high or 0) > 50 or (high is not None and high < low):
            raise PatternError("counts must be in order and at most 50")
        result = star(term) if comma and high is None else EPSILON
        for _ in range((high or low) - low):
            result = alt(EPSILON, seq(term, result))
        for _ in range(low):
            result = seq(term, result)
        return result

    def single(self):
        ch = self.next()
        if ch == "(":
            term = self.alternatives()
            if self.next("group") != ")":
                raise PatternError("missing )")
            return term
        if ch == "[":
            return ("set", self.char_class())
        if ch == "<":
            end = self.text.find(">", self.pos)
            name = self.text[self.pos:end]
            if end < 0 or name not in self.known:
                raise PatternError(f"no pattern called {name!r}")
            self.pos = end + 1
            return self.known[name].term
        if ch in "*+?{":
            raise PatternError(f"nothing to repeat before {ch!r}")
        return ("set", ALPHABET if ch == "." else self.escape() if ch == "\\" else frozenset(ch))

    def escape(self):
        ch = self.next("escape")
        return CLASSES.get(ch, frozenset(ch))

    def char_class(self):
        inverted = self.skip("^")
        found = frozenset()
        while not self.skip("]"):
            ch = self.next("character class")
            if ch == "\\":
                found |= self.escape()
            elif self.peek() == "-" and self.text[self.pos + 1:self.pos + 2] not in ("]", ""):
                self.next()
                last = self.next()
                if last < ch:
                    raise PatternError(f"range {ch}-{last} is backwards")
                found |= frozenset(map(chr, range(ord(ch), ord(last) + 1)))
            else:
                found |= {ch}
        return ALPHABET - found if inverted else found & ALPHABET


class Automaton:
    """Complete deterministic automaton: state 0 starts, `moves` are dicts by character."""

    def __init__(self, term):
        self.term = term
        self.moves, self.accepting = minimise(*explore(term))
        self.dead = {s for s, row in enumerate(self.moves)
                     if s not in self.accepting and set(row.values()) == {s}}

    def longest(self, text, start):
        """End of the longest match beginning at `start`, or None."""
        state, end = 0, start if 0 in self.accepting else None
        for index in range(start, len(text)):
            state = self.moves[state].get(text[index])
            if state is None or state in self.dead:
                break
            if state in self.accepting:
                end = index + 1
        return end

    def words(self):
        """Yield the language, shortest strings first, alphabetical within a length."""
        queue = deque([("", 0)] if 0 not in self.dead else [])
        while queue:
            word, state = queue.popleft()
            if state in self.accepting:
                yield word
            for ch, target in sorted(self.moves[state].items()):
                if target not in self.dead:
                    queue.append((word + ch, target))

    def table(self):
        for state, row in enumerate(self.moves):
            targets = {}
            for ch, target in row.items():
                targets.setdefault(target, set()).add(ch)
            mark = "*" if state in self.accepting else " "
            arrows = [f"{describe(chars)} -> {t}" for t, chars in sorted(targets.items())
                      if t not in self.dead]
            yield f"{mark}{state}: " + (", ".join(arrows) or ("dead" if state in self.dead else "no way out"))


def explore(term):
    """Build the automaton whose states are the derivatives of `term`."""
    numbers, moves = {term: 0}, []
    queue = deque([term])
    while queue:
        state = queue.popleft()
        row = {}
        for block in partition(state):
            target = derive(state, min(block))
            if target not in numbers:
                if len(numbers) >= MAX_STATES:
                    raise PatternError(f"needs more than {MAX_STATES} states")
                numbers[target] = len(numbers)
                queue.append(target)
            row.update(dict.fromkeys(block, numbers[target]))
        moves.append(row)
    return moves, {number for state, number in numbers.items() if nullable(state)}


def minimise(moves, accepting):
    """Moore's algorithm; states are renumbered in breadth-first order."""
    letters = sorted(ALPHABET)
    group = [int(s in accepting) for s in range(len(moves))]
    count = 0
    while len(set(group)) != count:
        count = len(set(group))
        keys = {}
        group = [keys.setdefault((group[s], *(group[row[c]] for c in letters)), len(keys))
                 for s, row in enumerate(moves)]
    order, queue, result = {group[0]: 0}, deque([0]), []
    while queue:
        row = {}
        state = queue.popleft()
        for c in letters:
            target = moves[state][c]
            if group[target] not in order:
                order[group[target]] = len(order)
                queue.append(target)
            row[c] = order[group[target]]
        result.append(row)
    return result, {order[group[s]] for s in accepting if group[s] in order}


def describe(chars):
    if len(chars) > len(ALPHABET) // 2:
        rest = ALPHABET - chars
        return f"not {describe(rest)}" if rest else "any"
    codes, parts = sorted(map(ord, chars)), []
    while codes:
        run = 1
        while run < len(codes) and codes[run] == codes[0] + run:
            run += 1
        run = run if run > 2 else 1
        first, last = chr(codes[0]), chr(codes[run - 1])
        parts.append(repr(first)[1:-1] if run == 1 else f"{first}-{last}")
        del codes[:run]
    return "".join(parts).replace(" ", "space")


def find_all(automaton, text):
    pos = 0
    while pos <= len(text):
        end = automaton.longest(text, pos)
        if end is not None and end > pos:
            yield f"{pos}-{end} {text[pos:end]!r}"
            pos = end
        else:
            pos += 1


def compare(a, b):
    only = [next(Automaton(both(x.term, negate(y.term))).words(), None) for x, y in ((a, b), (b, a))]
    match only:
        case [None, None]:
            return "equal"
        case [None, extra]:
            return f"first is a subset; only the second matches {extra!r}"
        case [extra, None]:
            return f"second is a subset; only the first matches {extra!r}"
    return f"different: {only[0]!r} only in the first, {only[1]!r} only in the second"


def execute(line, known):
    command, _, rest = line.partition(" ")
    if command == "pattern":
        name, equals, source = rest.partition(" = ")
        if not equals or not name.isidentifier():
            raise PatternError("write: pattern NAME = REGEX")
        known[name] = Automaton(Reader(source, known).parse())
        return [f"{len(known[name].moves)} state(s)"]
    name, _, argument = rest.partition(" ")
    if command not in ("show", "test", "find", "samples", "compare"):
        raise PatternError(f"unknown command {command!r}")
    for wanted in [name, argument] if command == "compare" else [name]:
        if wanted not in known:
            raise PatternError(f"no pattern called {wanted!r}")
    automaton = known[name]
    if command == "show":
        return automaton.table()
    if command == "test":
        return ["yes" if automaton.longest(argument, 0) == len(argument) else "no"]
    if command == "find":
        return list(find_all(automaton, argument)) or ["no match"]
    if command == "compare":
        return [compare(automaton, known[argument])]
    if not argument.isdigit():
        raise PatternError("samples needs a count")
    words = [repr(word) for word, _ in zip(automaton.words(), range(int(argument)))]
    return [", ".join(words) or "the language is empty"]


def main():
    known = {}
    for line in sys.stdin:
        line = line.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        print(f"> {line}")
        try:
            for answer in execute(line, known):
                print(f"  {answer}")
        except PatternError as exc:
            print(f"  error: {exc}")


if __name__ == "__main__":
    main()
