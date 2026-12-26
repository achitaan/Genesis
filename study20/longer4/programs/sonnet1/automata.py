#!/usr/bin/env python3
"""Regular languages over a small alphabet.

Reads commands from stdin and writes results to stdout.

Every named language is held as its canonical DFA: minimal, complete, and with
states numbered breadth-first from the start state.  Letters are represented
by their index in the alphabet, so comparing indices gives alphabet order.
Regular expressions are compiled to an NFA, which is determinised and
minimised.
"""

import heapq
import re
import sys

POSTFIX_OPERATORS = "*+?{"


class CommandError(Exception):
    """A command that cannot be carried out; the message is shown to the user."""


# -- deterministic automata ------------------------------------------------

class DFA:
    """A complete DFA with start state 0.

    delta[state][letter] is the next state; accept[state] is a bool.
    """

    def __init__(self, delta, accept):
        self.delta = delta
        self.accept = accept

    def __len__(self):
        return len(self.delta)

    def __eq__(self, other):
        # Canonical automata are equal exactly when their languages are.
        return self.delta == other.delta and self.accept == other.accept

    def complement(self):
        return DFA(self.delta, [not flag for flag in self.accept])

    def live_states(self):
        """States from which an accepting state can be reached."""
        sources = [[] for _ in self.delta]
        for state, row in enumerate(self.delta):
            for target in row:
                sources[target].append(state)
        live = {s for s, flag in enumerate(self.accept) if flag}
        pending = list(live)
        while pending:
            for source in sources[pending.pop()]:
                if source not in live:
                    live.add(source)
                    pending.append(source)
        return live

    def is_empty(self):
        return not any(self.accept)  # every state is reachable

    def census(self):
        """(number of strings, longest length), or None if infinite."""
        live = self.live_states()
        if not live:
            return 0, 0
        # Topologically sort the live part; a leftover state means a cycle.
        incoming = dict.fromkeys(live, 0)
        for state in live:
            for target in self.delta[state]:
                if target in live:
                    incoming[target] += 1
        order = [s for s in live if incoming[s] == 0]
        for state in order:  # grows while being traversed
            for target in self.delta[state]:
                if target in live:
                    incoming[target] -= 1
                    if incoming[target] == 0:
                        order.append(target)
        if len(order) < len(live):
            return None
        count = {}
        longest = {}
        for state in reversed(order):
            targets = [t for t in self.delta[state] if t in live]
            count[state] = self.accept[state] + sum(count[t] for t in targets)
            longest[state] = max((longest[t] + 1 for t in targets), default=0)
        return count[0], longest[0]

    def shortlex(self, limit):
        """The first `limit` accepted words, as tuples of letter indices."""
        words = []
        if limit == 0 or self.is_empty():
            return words
        finite = self.census() is not None
        # exact[r]: states that can accept after exactly r more letters.
        exact = [frozenset(s for s, flag in enumerate(self.accept) if flag)]
        length = 0
        # A finite language has no word as long as the number of states.
        while not (finite and length >= len(self)):
            if 0 in exact[length]:
                for word in self._words_of_length(length, exact):
                    words.append(word)
                    if len(words) == limit:
                        return words
            exact.append(frozenset(
                state for state, row in enumerate(self.delta)
                if any(target in exact[length] for target in row)))
            length += 1
        return words

    def _words_of_length(self, length, exact):
        word = []
        stack = [(0, 0, None)]  # (depth, state, letter leading here)
        while stack:
            depth, state, letter = stack.pop()
            if depth:
                del word[depth - 1:]
                word.append(letter)
            if depth == length:
                yield tuple(word)
                continue
            viable = exact[length - depth - 1]
            for index in range(len(self.delta[state]) - 1, -1, -1):
                target = self.delta[state][index]
                if target in viable:
                    stack.append((depth + 1, target, index))

    def trace(self, word):
        states = [0]
        for letter in word:
            states.append(self.delta[states[-1]][letter])
        return states

    def nearest(self, word):
        """(edits, member) closest to `word`, or None if the language is empty.

        Searches the graph of (state, letters of `word` consumed).  Costs are
        pairs (edits, output length), so among the closest members the
        shortest is found first, then the first in alphabet order.
        """
        if self.is_empty():
            return None
        size = len(word)

        def moves(node):
            """Yield (next node, edit cost, emitted letter or None)."""
            state, used = node
            for letter, target in enumerate(self.delta[state]):
                yield (target, used), 1, letter  # insert
                if used < size:  # keep or replace
                    yield (target, used + 1), int(letter != word[used]), letter
            if used < size:
                yield (state, used + 1), 1, None  # delete

        nodes = [(s, i) for s in range(len(self)) for i in range(size + 1)]
        reverse = {node: [] for node in nodes}
        for node in nodes:
            for target, cost, letter in moves(node):
                reverse[target].append((node, cost, int(letter is not None)))

        # Dijkstra backwards from the goals gives the cost still to be paid.
        best = {(s, size): (0, 0) for s, flag in enumerate(self.accept) if flag}
        queue = [(value, node) for node, value in best.items()]
        heapq.heapify(queue)
        while queue:
            value, node = heapq.heappop(queue)
            if value > best[node]:
                continue
            for source, cost, emitted in reverse[node]:
                candidate = (value[0] + cost, value[1] + emitted)
                if source not in best or candidate < best[source]:
                    best[source] = candidate
                    heapq.heappush(queue, (candidate, source))

        def optimal(node):
            """The moves from `node` that lie on a best completion."""
            for target, cost, letter in moves(node):
                if target in best:
                    edits, length = best[target]
                    total = (edits + cost, length + (letter is not None))
                    if total == best[node]:
                        yield target, letter

        start = (0, 0)
        edits, length = best[start]
        frontier = {start}
        member = []
        while len(member) < length:
            pending = list(frontier)  # close under deletions
            while pending:
                for target, letter in optimal(pending.pop()):
                    if letter is None and target not in frontier:
                        frontier.add(target)
                        pending.append(target)
            steps = [(letter, target) for node in frontier
                     for target, letter in optimal(node) if letter is not None]
            chosen = min(letter for letter, _ in steps)
            member.append(chosen)
            frontier = {target for letter, target in steps if letter == chosen}
        return edits, tuple(member)


def explore(start, successors, accepts):
    """Build a DFA over the states reachable from `start`, breadth-first.

    `successors(key)` lists the next key for each letter in alphabet order.
    """
    number = {start: 0}
    keys = [start]
    delta = []
    for key in keys:  # grows while being traversed
        row = []
        for target in successors(key):
            if target not in number:
                number[target] = len(keys)
                keys.append(target)
            row.append(number[target])
        delta.append(tuple(row))
    return DFA(delta, [accepts(key) for key in keys])


def refine(dfa):
    """Hopcroft's algorithm: the equivalence class of each state."""
    letters = range(len(dfa.delta[0]))
    sources = [[[] for _ in dfa.delta] for _ in letters]
    for state, row in enumerate(dfa.delta):
        for letter, target in enumerate(row):
            sources[letter][target].append(state)
    accepting = {s for s, flag in enumerate(dfa.accept) if flag}
    blocks = [b for b in (accepting, set(range(len(dfa))) - accepting) if b]
    owner = [0] * len(dfa)
    for index, block in enumerate(blocks):
        for state in block:
            owner[state] = index
    pending = set(range(len(blocks)))
    while pending:
        splitter = list(blocks[pending.pop()])
        for letter in letters:
            hits = {}
            for target in splitter:
                for source in sources[letter][target]:
                    hits.setdefault(owner[source], set()).add(source)
            for index, inside in hits.items():
                if len(inside) == len(blocks[index]):
                    continue
                blocks[index] -= inside
                fresh = len(blocks)
                blocks.append(inside)
                for state in inside:
                    owner[state] = fresh
                if index in pending or len(inside) <= len(blocks[index]):
                    pending.add(fresh)
                else:
                    pending.add(index)
    return owner


def minimise(dfa):
    """The canonical DFA for a DFA whose states are all reachable."""
    owner = refine(dfa)
    member = {}
    for state, block in enumerate(owner):
        member.setdefault(block, state)
    return explore(
        owner[0],
        lambda block: [owner[t] for t in dfa.delta[member[block]]],
        lambda block: dfa.accept[member[block]])


def combine(left, right, keep):
    """Product automaton accepting where keep(in left, in right) holds."""
    return minimise(explore(
        (0, 0),
        lambda pair: list(zip(left.delta[pair[0]], right.delta[pair[1]])),
        lambda pair: keep(left.accept[pair[0]], right.accept[pair[1]])))


# -- nondeterministic automata ---------------------------------------------

class NFA:
    """A growing pool of states from which fragments are assembled.

    A fragment is (first, start, end): its states are numbered from `first`
    up to wherever it ended when built, and it matches the paths from `start`
    to `end`.
    """

    def __init__(self, width):
        self.width = width
        self.epsilon = []  # state -> list of states
        self.edges = []  # state -> list of (letter, state)

    def state(self):
        self.epsilon.append([])
        self.edges.append([])
        return len(self.epsilon) - 1

    def symbol(self, letters):
        start, end = self.state(), self.state()
        self.edges[start].extend((letter, end) for letter in letters)
        return start, start, end

    def empty_string(self):
        start = self.state()
        return start, start, start

    def concat(self, left, right):
        self.epsilon[left[2]].append(right[1])
        return left[0], left[1], right[2]

    def union(self, parts):
        if len(parts) == 1:
            return parts[0]
        start, end = self.state(), self.state()
        for _, part_start, part_end in parts:
            self.epsilon[start].append(part_start)
            self.epsilon[part_end].append(end)
        return parts[0][0], start, end

    def quantify(self, fragment, skippable, repeatable):
        first, inner_start, inner_end = fragment
        start, end = self.state(), self.state()
        self.epsilon[start].append(inner_start)
        self.epsilon[inner_end].append(end)
        if skippable:
            self.epsilon[start].append(end)
        if repeatable:
            self.epsilon[inner_end].append(inner_start)
        return first, start, end

    def power(self, fragment, count):
        """`count` copies in a row; `fragment` must be the newest one."""
        first, start, end = fragment
        if count == 0:
            return first, *self.empty_string()[1:]
        size = len(self.epsilon) - first
        epsilon = [list(row) for row in self.epsilon[first:]]
        edges = [list(row) for row in self.edges[first:]]
        result = fragment
        for copy in range(1, count):
            shift = copy * size
            self.epsilon.extend([t + shift for t in row] for row in epsilon)
            self.edges.extend([(c, t + shift) for c, t in row]
                              for row in edges)
            result = self.concat(result, (first, start + shift, end + shift))
        return result

    def add_dfa(self, dfa):
        """Embed a DFA and return it as a fragment."""
        first = len(self.epsilon)
        for _ in dfa.delta:
            self.state()
        end = self.state()
        for index, row in enumerate(dfa.delta):
            self.edges[first + index] = [
                (letter, first + target) for letter, target in enumerate(row)]
            if dfa.accept[index]:
                self.epsilon[first + index].append(end)
        return first, first, end

    def closure(self, states):
        seen = set(states)
        pending = list(seen)
        while pending:
            for target in self.epsilon[pending.pop()]:
                if target not in seen:
                    seen.add(target)
                    pending.append(target)
        return frozenset(seen)

    def determinise(self, starts, end):
        def successors(states):
            moved = [set() for _ in range(self.width)]
            for state in states:
                for letter, target in self.edges[state]:
                    moved[letter].add(target)
            return [self.closure(targets) for targets in moved]

        return minimise(explore(
            self.closure(starts), successors, lambda states: end in states))


def concatenation(left, right):
    nfa = NFA(len(left.delta[0]))
    fragment = nfa.concat(nfa.add_dfa(left), nfa.add_dfa(right))
    return nfa.determinise([fragment[1]], fragment[2])


def star(dfa):
    nfa = NFA(len(dfa.delta[0]))
    fragment = nfa.quantify(nfa.add_dfa(dfa), True, True)
    return nfa.determinise([fragment[1]], fragment[2])


def reversal(dfa):
    nfa = NFA(len(dfa.delta[0]))
    for _ in dfa.delta:
        nfa.state()
    for source, row in enumerate(dfa.delta):
        for letter, target in enumerate(row):
            nfa.edges[target].append((letter, source))
    return nfa.determinise(
        [s for s, flag in enumerate(dfa.accept) if flag], 0)


# -- regular expressions ---------------------------------------------------

class Group:
    """Parser state for one level of parentheses."""

    def __init__(self):
        self.choices = []  # finished alternatives
        self.sequence = None  # fragment of the alternative being read
        self.item = None  # last item, still open to postfix operators

    def push(self, nfa, item):
        self.flush(nfa)
        self.item = item

    def flush(self, nfa):
        if self.item is not None:
            self.sequence = (self.item if self.sequence is None
                             else nfa.concat(self.sequence, self.item))
            self.item = None

    def end_alternative(self, nfa):
        self.flush(nfa)
        self.choices.append(self.sequence)
        self.sequence = None


class RegexCompiler:
    """One left-to-right pass with an explicit stack of open groups.

    The first character that cannot continue any valid expression is the one
    reported in `syntax at P`.
    """

    def __init__(self, text, alphabet):
        self.text = text
        self.alphabet = alphabet
        self.position = 0
        self.nfa = NFA(len(alphabet))

    def peek(self):
        return self.text[self.position: self.position + 1]

    def take(self):
        char = self.peek()
        self.position += 1
        return char

    def fail(self):
        """Reject the character just taken (or the premature end)."""
        raise CommandError(f"syntax at {self.position}")

    def compile(self):
        stack = [Group()]
        while self.position < len(self.text):
            group = stack[-1]
            char = self.take()
            if char == "(":
                stack.append(Group())
            elif char in "|)":
                if group.item is None:
                    self.fail()
                group.end_alternative(self.nfa)
                if char == ")":
                    if len(stack) == 1:
                        self.fail()
                    stack.pop()
                    stack[-1].push(self.nfa, self.nfa.union(group.choices))
            elif char in POSTFIX_OPERATORS:
                if group.item is None:
                    self.fail()
                group.item = self.postfix(char, group.item)
            else:
                # Flush first so that the new item's states are the newest.
                group.flush(self.nfa)
                group.item = self.atom(char)
        group = stack[-1]
        if len(stack) > 1 or group.item is None:
            self.position = len(self.text) + 1
            self.fail()
        group.end_alternative(self.nfa)
        _, start, end = self.nfa.union(group.choices)
        return self.nfa.determinise([start], end)

    def atom(self, char):
        if char == ".":
            return self.nfa.symbol(range(len(self.alphabet)))
        if char == "_":
            return self.nfa.empty_string()
        if char == "[":
            return self.letter_class()
        if char not in self.alphabet:
            self.fail()
        return self.nfa.symbol([self.alphabet.index(char)])

    def letter_class(self):
        negated = self.peek() == "^"
        if negated:
            self.take()
        listed = set()
        while True:
            char = self.take()
            if char == "]" and listed:
                break
            if not char or char not in self.alphabet:
                self.fail()
            listed.add(self.alphabet.index(char))
        if negated:
            listed = set(range(len(self.alphabet))) - listed
        return self.nfa.symbol(sorted(listed))

    def postfix(self, operator, item):
        if operator == "*":
            return self.nfa.quantify(item, True, True)
        if operator == "+":
            return self.nfa.quantify(item, False, True)
        if operator == "?":
            return self.nfa.quantify(item, True, False)
        digit = self.take()
        if not digit.isdigit():
            self.fail()
        if self.take() != "}":
            self.fail()
        return self.nfa.power(item, int(digit))


# -- session and commands --------------------------------------------------

UNARY_OPERATIONS = {"not": DFA.complement, "star": star, "reverse": reversal}
BINARY_OPERATIONS = {
    "and": lambda a, b: combine(a, b, lambda x, y: x and y),
    "or": lambda a, b: combine(a, b, lambda x, y: x or y),
    "minus": lambda a, b: combine(a, b, lambda x, y: x and not y),
    "then": concatenation,
}


class Session:
    def __init__(self):
        self.alphabet = None
        self.names = {}

    def spell(self, word):
        return "".join(self.alphabet[i] for i in word) or "-"

    def lookup(self, name):
        if name not in self.names:
            raise CommandError("unknown name")
        return self.names[name]

    def encode(self, text):
        if text == "-":
            return ()
        if any(char not in self.alphabet for char in text):
            raise CommandError("bad symbol")
        return tuple(self.alphabet.index(char) for char in text)


def cmd_alphabet(session, letters):
    session.alphabet = letters
    session.names = {}


def cmd_def(session, name, regex):
    session.names[name] = RegexCompiler(regex, session.alphabet).compile()


def cmd_let(session, name, operation, *operands):
    languages = [session.lookup(operand) for operand in operands]
    table = UNARY_OPERATIONS if len(languages) == 1 else BINARY_OPERATIONS
    session.names[name] = table[operation](*languages)


def cmd_show(session, name):
    dfa = session.lookup(name)
    lines = []
    for state, row in enumerate(dfa.delta):
        parts = [str(state)]
        parts += [f"{letter}:{target}"
                  for letter, target in zip(session.alphabet, row)]
        if dfa.accept[state]:
            parts.append("accept")
        lines.append(" ".join(parts))
    return lines


def cmd_info(session, name):
    dfa = session.lookup(name)
    census = dfa.census()
    if census is None:
        detail = "infinite"
    elif census[0] == 0:
        detail = "empty"
    else:
        detail = f"finite {census[0]}, longest {census[1]}"
    return [f"{len(dfa)} states, {detail}"]


def cmd_test(session, name, text):
    dfa = session.lookup(name)
    states = dfa.trace(session.encode(text))
    verdict = "yes" if dfa.accept[states[-1]] else "no"
    return [" ".join(map(str, states)) + " " + verdict]


def cmd_list(session, name, count):
    words = session.lookup(name).shortlex(int(count))
    return [session.spell(word) for word in words] or ["none"]


def cmd_compare(session, first, second):
    a, b = session.lookup(first), session.lookup(second)
    if a == b:
        return ["equal"]
    if BINARY_OPERATIONS["minus"](a, b).is_empty():
        relation = "subset"
    elif BINARY_OPERATIONS["minus"](b, a).is_empty():
        relation = "superset"
    elif BINARY_OPERATIONS["and"](a, b).is_empty():
        relation = "disjoint"
    else:
        relation = "overlap"
    difference = combine(a, b, lambda x, y: x != y)
    return [f"{relation} {session.spell(difference.shortlex(1)[0])}"]


def cmd_nearest(session, name, text):
    dfa = session.lookup(name)
    found = dfa.nearest(session.encode(text))
    if found is None:
        return ["none"]
    edits, member = found
    return [f"{edits} {session.spell(member)}"]


def is_alphabet(word):
    return bool(re.fullmatch(r"[a-z]{1,6}", word)) and len(set(word)) == len(word)


def matching(pattern):
    return re.compile(pattern).fullmatch


NAME = matching(r"[a-z]{1,8}")
STRING = matching(r"[a-z]+|-")
COUNT = matching(r"[0-9]{1,2}")
ANY = matching(r".+")

COMMANDS = {
    "alphabet": (cmd_alphabet, (is_alphabet,)),
    "def": (cmd_def, (NAME, ANY)),
    "show": (cmd_show, (NAME,)),
    "info": (cmd_info, (NAME,)),
    "test": (cmd_test, (NAME, STRING)),
    "list": (cmd_list, (NAME, COUNT)),
    "compare": (cmd_compare, (NAME, NAME)),
    "nearest": (cmd_nearest, (NAME, STRING)),
}


def let_signature(args):
    """The argument checks for `let`, which depend on its operation."""
    operation = args[1] if len(args) > 1 else None
    if operation in UNARY_OPERATIONS:
        arity = 1
    elif operation in BINARY_OPERATIONS:
        arity = 2
    else:
        raise CommandError("bad arguments")
    return (NAME, matching(operation)) + (NAME,) * arity


def execute(session, words):
    """Run one command and return its output lines."""
    command, args = words[0], words[1:]
    if command == "let":
        handler, checks = cmd_let, let_signature(args)
    elif command in COMMANDS:
        handler, checks = COMMANDS[command]
    else:
        raise CommandError("unknown command")
    if len(args) != len(checks) or not all(
            check(arg) for check, arg in zip(checks, args)):
        raise CommandError("bad arguments")
    if command != "alphabet" and session.alphabet is None:
        raise CommandError("no alphabet")
    return handler(session, *args) or []


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # string counts can be enormous
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in execute(session, words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
