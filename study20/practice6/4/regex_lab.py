"""Compile small regular expressions to minimal automata and query them.

Commands, one per line:
    def NAME REGEX        compile a pattern (operators | * + ? () [a-z] . \\x)
    test NAME WORD...     say whether each word is accepted ("" is the empty word)
    table NAME            print the minimal transition table
    count NAME N          number of accepted words of each length 0..N
    list NAME K           the first K accepted words, shortest first
    equal NAME NAME       compare languages, giving a shortest witness if different
    subset NAME NAME      is the first language contained in the second?
"""
import string
import sys
from collections import defaultdict, deque
from itertools import count, islice

ALPHABET = string.ascii_lowercase + string.digits + "_-@"


class PatternError(ValueError):
    pass


# --- Parsing -------------------------------------------------------------
# The tree is made of tuples: ("set", chars), ("cat", l, r), ("alt", l, r),
# ("star", x) and ("empty",).

def parse(pattern):
    tree, rest = parse_alternatives(pattern, 0)
    if rest != len(pattern):
        raise PatternError(f"unmatched ')' at column {rest + 1}")
    return tree


def parse_alternatives(p, i):
    tree, i = parse_sequence(p, i)
    while i < len(p) and p[i] == "|":
        right, i = parse_sequence(p, i + 1)
        tree = ("alt", tree, right)
    return tree, i


def parse_sequence(p, i):
    tree = ("empty",)
    while i < len(p) and p[i] not in "|)":
        item, i = parse_repeat(p, i)
        tree = item if tree == ("empty",) else ("cat", tree, item)
    return tree, i


def parse_repeat(p, i):
    tree, i = parse_atom(p, i)
    while i < len(p) and p[i] in "*+?":
        if p[i] == "*":
            tree = ("star", tree)
        elif p[i] == "+":
            tree = ("cat", tree, ("star", tree))
        else:
            tree = ("alt", tree, ("empty",))
        i += 1
    return tree, i


def parse_atom(p, i):
    c = p[i]
    if c == "(":
        tree, end = parse_alternatives(p, i + 1)
        if end >= len(p):
            raise PatternError(f"unclosed '(' at column {i + 1}")
        return tree, end + 1
    if c == "[":
        return parse_class(p, i)
    if c == ".":
        return ("set", frozenset(ALPHABET)), i + 1
    if c in "*+?":
        raise PatternError(f"nothing to repeat at column {i + 1}")
    if c == "\\":
        i += 1
        if i == len(p):
            raise PatternError("pattern ends with a backslash")
        if p[i] == "d":
            return ("set", frozenset(string.digits)), i + 1
        c = p[i]
    if c not in ALPHABET:
        raise PatternError(f"{c!r} is not in the alphabet")
    return ("set", frozenset(c)), i + 1


def parse_class(p, start):
    end = p.find("]", start)
    if end < 0:
        raise PatternError(f"unclosed '[' at column {start + 1}")
    body = p[start + 1:end]
    negated = body.startswith("^")
    if negated:
        body = body[1:]
    chars = set()
    i = 0
    while i < len(body):
        if body[i + 1:i + 2] == "-" and i + 2 < len(body):
            low, high = body[i], body[i + 2]
            if low > high:
                raise PatternError(f"backwards range {low}-{high}")
            chars.update(map(chr, range(ord(low), ord(high) + 1)))
            i += 3
        else:
            chars.add(body[i])
            i += 1
    if bad := chars - set(ALPHABET):
        raise PatternError(f"{min(bad)!r} is not in the alphabet")
    if negated:
        chars = set(ALPHABET) - chars
    if not chars:
        raise PatternError("empty character class")
    return ("set", frozenset(chars)), end + 1


# --- Thompson construction ----------------------------------------------

class Nfa:
    def __init__(self, tree):
        self.numbers = count()
        self.moves = defaultdict(list)
        self.silent = defaultdict(list)
        self.start = next(self.numbers)
        self.final = self.build(tree, self.start)

    def build(self, tree, source):
        """Add states for the tree beginning at source; return its end state."""
        match tree:
            case ("empty",):
                return source
            case ("set", chars):
                target = next(self.numbers)
                self.moves[source].append((chars, target))
                return target
            case ("cat", left, right):
                return self.build(right, self.build(left, source))
            case ("alt", left, right):
                target = next(self.numbers)
                for branch in (left, right):
                    entry = next(self.numbers)
                    self.silent[source].append(entry)
                    self.silent[self.build(branch, entry)].append(target)
                return target
            case ("star", body):
                hub = next(self.numbers)
                entry = next(self.numbers)
                self.silent[source].append(hub)
                self.silent[hub].append(entry)
                self.silent[self.build(body, entry)].append(hub)
                return hub

    def closure(self, states):
        seen = set(states)
        stack = list(states)
        while stack:
            for target in self.silent[stack.pop()]:
                if target not in seen:
                    seen.add(target)
                    stack.append(target)
        return frozenset(seen)


# --- Deterministic automata ----------------------------------------------

class Dfa:
    """A complete automaton: delta[state][char] always exists, state 0 starts."""

    def __init__(self, delta, accepting):
        self.delta = delta
        self.accepting = accepting

    @classmethod
    def from_nfa(cls, nfa):
        first = nfa.closure([nfa.start])
        index = {first: 0}
        delta = []
        queue = deque([first])
        while queue:
            subset = queue.popleft()
            targets = defaultdict(set)
            for state in subset:
                for chars, target in nfa.moves[state]:
                    for c in chars:
                        targets[c].add(target)
            row = {}
            for c in ALPHABET:
                reached = nfa.closure(targets.get(c, ()))
                if reached not in index:
                    index[reached] = len(index)
                    queue.append(reached)
                row[c] = index[reached]
            delta.append(row)
        return cls(delta, {n for subset, n in index.items() if nfa.final in subset})

    def minimized(self):
        """Moore's refinement, then renumbering in breadth-first order."""
        block = [int(s in self.accepting) for s in range(len(self.delta))]
        while True:
            signatures = {}
            refined = [
                signatures.setdefault(
                    (block[s], *(block[t] for t in row.values())), len(signatures))
                for s, row in enumerate(self.delta)
            ]
            if len(signatures) == len(set(block)):
                break
            block = refined
        order = {block[0]: 0}
        representatives = [0]
        delta = []
        for state in representatives:       # grows while we walk it
            row = {}
            for c, target in self.delta[state].items():
                if block[target] not in order:
                    order[block[target]] = len(order)
                    representatives.append(target)
                row[c] = order[block[target]]
            delta.append(row)
        return Dfa(delta, {order[block[s]] for s in self.accepting})

    def accepts(self, word):
        state = 0
        for c in word:
            if c not in ALPHABET:
                return False
            state = self.delta[state][c]
        return state in self.accepting

    def live_states(self):
        """States from which an accepting state can still be reached."""
        live = set(self.accepting)
        changed = True
        while changed:
            changed = False
            for state, row in enumerate(self.delta):
                if state not in live and not live.isdisjoint(row.values()):
                    live.add(state)
                    changed = True
        return live

    def counts(self, longest):
        ways = {0: 1}
        for _ in range(longest + 1):
            yield sum(n for state, n in ways.items() if state in self.accepting)
            following = defaultdict(int)
            for state, n in ways.items():
                for target in self.delta[state].values():
                    following[target] += n
            ways = following

    def words(self):
        live = self.live_states()
        queue = deque([("", 0)] if 0 in live else [])
        while queue:
            word, state = queue.popleft()
            if state in self.accepting:
                yield word
            for c in sorted(ALPHABET):
                target = self.delta[state][c]
                if target in live:
                    queue.append((word + c, target))


def find_witness(a, b, wanted):
    """Shortest word whose (accepted by a, accepted by b) satisfies wanted."""
    seen = {(0, 0)}
    queue = deque([("", 0, 0)])
    while queue:
        word, s, t = queue.popleft()
        if wanted(s in a.accepting, t in b.accepting):
            return word
        for c in sorted(ALPHABET):
            pair = a.delta[s][c], b.delta[t][c]
            if pair not in seen:
                seen.add(pair)
                queue.append((word + c, *pair))
    return None


# --- Output --------------------------------------------------------------

def compact(chars):
    """Write a set of characters as ranges: {a,b,c,x} -> a-cx."""
    runs = []
    for c in sorted(chars, key=ALPHABET.index):
        if runs and ord(c) == ord(runs[-1][1]) + 1:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    return "".join(a if a == b else a + b if ord(b) == ord(a) + 1 else f"{a}-{b}"
                   for a, b in runs)


def show_table(dfa):
    live = dfa.live_states()
    if 0 not in live:
        print("  accepts nothing")
    for state, row in enumerate(dfa.delta):
        if state not in live:
            continue
        mark = "*" if state in dfa.accepting else " "
        edges = defaultdict(list)
        for c, target in row.items():
            if target in live:
                edges[target].append(c)
        text = "  ".join(f"{compact(cs)}:{t}" for t, cs in sorted(edges.items()))
        print(f"  {mark}{state}  {text}".rstrip())


def quoted(word):
    return f'"{word}"'


class Lab:
    def __init__(self):
        self.patterns = {}

    def lookup(self, name):
        try:
            return self.patterns[name]
        except KeyError:
            raise PatternError(f"no pattern called {name}") from None

    def execute(self, command, args):
        match command, args:
            case "def", [name, pattern]:
                dfa = Dfa.from_nfa(Nfa(parse(pattern)))
                small = dfa.minimized()
                self.patterns[name] = small
                print(f"  {len(dfa.delta)} states, {len(small.delta)} after minimizing")
            case "test", [name, _, *_]:
                dfa = self.lookup(name)
                for word in args[1:]:
                    word = "" if word == '""' else word
                    print(f"  {quoted(word)}: {'yes' if dfa.accepts(word) else 'no'}")
            case "table", [name]:
                show_table(self.lookup(name))
            case "count", [name, limit] if limit.isdecimal() and int(limit) <= 50:
                print("  " + " ".join(map(str, self.lookup(name).counts(int(limit)))))
            case "list", [name, limit] if limit.isdecimal() and int(limit) <= 100:
                found = islice(self.lookup(name).words(), int(limit))
                print("  " + (" ".join(map(quoted, found)) or "nothing"))
            case "equal", [left, right]:
                word = find_witness(self.lookup(left), self.lookup(right), bool.__ne__)
                print("  equal" if word is None else f"  differ on {quoted(word)}")
            case "subset", [left, right]:
                word = find_witness(self.lookup(left), self.lookup(right),
                                    lambda x, y: x and not y)
                print("  yes" if word is None else f"  no, because of {quoted(word)}")
            case ("def" | "test" | "table" | "count" | "list" | "equal" | "subset"), _:
                raise PatternError(f"bad arguments for {command}")
            case _:
                raise PatternError(f"unknown command {command}")


def main():
    lab = Lab()
    for line in sys.stdin:
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        print("$", *words)
        try:
            lab.execute(words[0], words[1:])
        except PatternError as error:
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
