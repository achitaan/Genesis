#!/usr/bin/env python3
"""Work with regular languages over a small alphabet.

Layout:
  regex parsing   regex text -> postfix program, or the error position
  automata        NFA construction, subset construction, minimisation
  queries         counting, listing, comparing, nearest string
  commands        input validation and output

Letters are handled as indices 0..k-1 in alphabet order. Every named language
is stored as its canonical DFA: minimal, complete, numbered breadth-first from
the start state, so equal languages have identical tables.
"""

import heapq
import re
import sys
from collections import deque


class CommandError(Exception):
    """A command failed; the message is printed and nothing changes."""


# --- Regex parsing -----------------------------------------------------------

def parse_regex(text, alphabet):
    """Compile to postfix: ('set', letters) ('eps',) ('cat',) ('alt',)
    ('star',) ('plus',) ('opt',) ('rep', n).

    Characters are consumed only while the text so far can still be completed,
    so the failing position is the one the specification asks for. Explicit
    stacks keep deeply nested input from exhausting recursion.
    """
    program = []
    # One frame per open group: [items in current alternative, has earlier alt]
    frames = [[0, False]]
    position = 0
    length = len(text)

    def fail():
        raise CommandError(f"syntax at {position + 1}")

    def peek():
        return text[position] if position < length else ""

    def finish_alternative():
        items, has_earlier = frames[-1]
        if items == 0:
            fail()
        program.extend([("cat",)] * (items - 1))
        if has_earlier:
            program.append(("alt",))

    def parse_class():
        nonlocal position
        position += 1
        negated = peek() == "^"
        if negated:
            position += 1
        listed = set()
        while peek() in alphabet and peek():
            listed.add(alphabet.index(peek()))
            position += 1
        if not listed or peek() != "]":
            fail()
        everything = set(range(len(alphabet)))
        return frozenset(everything - listed if negated else listed)

    def parse_suffixes():
        nonlocal position
        operators = {"*": "star", "+": "plus", "?": "opt"}
        while True:
            char = peek()
            if char in operators:
                program.append((operators[char],))
                position += 1
            elif char == "{":
                position += 1
                if peek() not in tuple("0123456789"):
                    fail()
                count = int(peek())
                position += 1
                if peek() != "}":
                    fail()
                position += 1
                program.append(("rep", count))
            else:
                return

    while position < length:
        char = text[position]
        if char == "(":
            frames.append([0, False])
            position += 1
            continue
        if char == "|":
            finish_alternative()
            frames[-1] = [0, True]
            position += 1
            continue
        if char == ")":
            if len(frames) == 1:
                fail()
            finish_alternative()
            frames.pop()
        elif char == "[":
            program.append(("set", parse_class()))
        elif char == ".":
            program.append(("set", frozenset(range(len(alphabet)))))
        elif char == "_":
            program.append(("eps",))
        elif char in alphabet:
            program.append(("set", frozenset([alphabet.index(char)])))
        else:
            fail()
        position += 1            # past the atom (or its closing bracket)
        frames[-1][0] += 1
        parse_suffixes()

    finish_alternative()
    if len(frames) > 1:
        fail()
    return program


# --- Automata ----------------------------------------------------------------

class NFA:
    """States are integers; an edge label is a letter index or None (empty)."""

    def __init__(self):
        self.edges = []

    def state(self):
        self.edges.append([])
        return len(self.edges) - 1

    def connect(self, source, target, label=None):
        self.edges[source].append((label, target))

    def embed(self, dfa):
        """Copy a DFA in; return (start, accepting states)."""
        base = len(self.edges)
        for _ in dfa.table:
            self.state()
        for source, row in enumerate(dfa.table):
            for letter, target in enumerate(row):
                self.connect(base + source, base + target, letter)
        return base, [base + q for q, ok in enumerate(dfa.accept) if ok]

    def closure(self, states):
        seen = set(states)
        stack = list(seen)
        while stack:
            for label, target in self.edges[stack.pop()]:
                if label is None and target not in seen:
                    seen.add(target)
                    stack.append(target)
        return frozenset(seen)

    def determinize(self, starts, accepting, letters):
        """Subset construction followed by minimisation."""
        accepting = set(accepting)
        first = self.closure(starts)
        numbers = {first: 0}
        subsets = [first]
        table = []
        for subset in subsets:           # grows while iterating
            moves = [set() for _ in range(letters)]
            for source in subset:
                for label, target in self.edges[source]:
                    if label is not None:
                        moves[label].add(target)
            row = []
            for move in moves:
                target = self.closure(move)
                if target not in numbers:
                    numbers[target] = len(subsets)
                    subsets.append(target)
                row.append(numbers[target])
            table.append(row)
        accept = [not accepting.isdisjoint(s) for s in subsets]
        return DFA(table, accept).minimized()


class Builder:
    """Run a postfix regex program as Thompson's construction.

    A fragment is (entry, exit, low); its states are exactly those numbered
    from low up to the next fragment on the stack, so repetition can clone it.
    """

    def __init__(self):
        self.nfa = NFA()
        self.stack = []

    def new_fragment(self, low=None):
        entry, exit_ = self.nfa.state(), self.nfa.state()
        return entry, exit_, entry if low is None else low

    def build(self, program):
        for operation, *args in program:
            getattr(self, "op_" + operation)(*args)
        entry, exit_, _ = self.stack.pop()
        return entry, exit_

    def op_set(self, letters):
        fragment = self.new_fragment()
        for letter in letters:
            self.nfa.connect(fragment[0], fragment[1], letter)
        self.stack.append(fragment)

    def op_eps(self):
        fragment = self.new_fragment()
        self.nfa.connect(fragment[0], fragment[1])
        self.stack.append(fragment)

    def op_cat(self):
        second, first = self.stack.pop(), self.stack.pop()
        self.nfa.connect(first[1], second[0])
        self.stack.append((first[0], second[1], first[2]))

    def op_alt(self):
        second, first = self.stack.pop(), self.stack.pop()
        outer = self.new_fragment(first[2])
        for inner in (first, second):
            self.nfa.connect(outer[0], inner[0])
            self.nfa.connect(inner[1], outer[1])
        self.stack.append(outer)

    def wrap(self, skip, repeat):
        inner = self.stack.pop()
        outer = self.new_fragment(inner[2])
        self.nfa.connect(outer[0], inner[0])
        self.nfa.connect(inner[1], outer[1])
        if skip:
            self.nfa.connect(outer[0], outer[1])
        if repeat:
            self.nfa.connect(inner[1], inner[0])
        self.stack.append(outer)

    def op_star(self):
        self.wrap(skip=True, repeat=True)

    def op_plus(self):
        self.wrap(skip=False, repeat=True)

    def op_opt(self):
        self.wrap(skip=True, repeat=False)

    def op_rep(self, count):
        entry, exit_, low = self.stack.pop()
        if count == 0:
            del self.nfa.edges[low:]
            self.op_eps()
            return
        template = [list(edges) for edges in self.nfa.edges[low:]]
        last_exit = exit_
        for _ in range(count - 1):
            shift = len(self.nfa.edges) - low
            self.nfa.edges.extend(
                [(label, target + shift) for label, target in edges]
                for edges in template)
            self.nfa.connect(last_exit, entry + shift)
            last_exit = exit_ + shift
        self.stack.append((entry, last_exit, low))


class DFA:
    """Complete DFA with start state 0; table[state][letter] is a state."""

    def __init__(self, table, accept):
        self.table = table
        self.accept = accept

    def minimized(self):
        """Hopcroft's refinement, then breadth-first renumbering."""
        size = len(self.table)
        letters = len(self.table[0])
        inverse = [[[] for _ in range(size)] for _ in range(letters)]
        for source, row in enumerate(self.table):
            for letter, target in enumerate(row):
                inverse[letter][target].append(source)

        accepting = {q for q in range(size) if self.accept[q]}
        blocks = [b for b in (accepting, set(range(size)) - accepting) if b]
        block_of = [0] * size
        for index, block in enumerate(blocks):
            for q in block:
                block_of[q] = index
        pending = set(range(len(blocks)))
        while pending:
            splitter = list(blocks[pending.pop()])
            for letter in range(letters):
                touched = {}
                for target in splitter:
                    for source in inverse[letter][target]:
                        touched.setdefault(block_of[source], set()).add(source)
                for index, part in touched.items():
                    if len(part) == len(blocks[index]):
                        continue
                    blocks[index] -= part
                    new = len(blocks)
                    blocks.append(part)
                    for q in part:
                        block_of[q] = new
                    if index in pending or len(part) <= len(blocks[index]):
                        pending.add(new)
                    else:
                        pending.add(index)

        numbers = {block_of[0]: 0}
        representatives = [0]
        table = []
        for state in representatives:    # grows while iterating
            row = []
            for target in self.table[state]:
                block = block_of[target]
                if block not in numbers:
                    numbers[block] = len(representatives)
                    representatives.append(target)
                row.append(numbers[block])
            table.append(row)
        return DFA(table, [self.accept[q] for q in representatives])


def from_regex(text, alphabet):
    program = parse_regex(text, alphabet)
    builder = Builder()
    entry, exit_ = builder.build(program)
    return builder.nfa.determinize([entry], [exit_], len(alphabet))


def complement(a):
    return DFA(a.table, [not ok for ok in a.accept]).minimized()


def star(a):
    nfa = NFA()
    start, accepting = nfa.embed(a)
    hub = nfa.state()
    nfa.connect(hub, start)
    for q in accepting:
        nfa.connect(q, hub)
    return nfa.determinize([hub], [hub], len(a.table[0]))


def reverse(a):
    nfa = NFA()
    for _ in a.table:
        nfa.state()
    for source, row in enumerate(a.table):
        for letter, target in enumerate(row):
            nfa.connect(target, source, letter)
    accepting = [q for q, ok in enumerate(a.accept) if ok]
    return nfa.determinize(accepting, [0], len(a.table[0]))


def concatenate(a, b):
    nfa = NFA()
    a_start, a_accepting = nfa.embed(a)
    b_start, b_accepting = nfa.embed(b)
    for q in a_accepting:
        nfa.connect(q, b_start)
    return nfa.determinize([a_start], b_accepting, len(a.table[0]))


def product_walk(a, b):
    """Yield (state_a, state_b, word) for each reachable pair, the words
    being shortlex-first and produced in shortlex order."""
    seen = {(0, 0)}
    queue = deque([(0, 0, ())])
    while queue:
        p, q, word = queue.popleft()
        yield p, q, word
        for letter, pair in enumerate(zip(a.table[p], b.table[q])):
            if pair not in seen:
                seen.add(pair)
                queue.append((*pair, word + (letter,)))


def product(a, b, combine):
    pairs = [(p, q) for p, q, _ in product_walk(a, b)]
    numbers = {pair: i for i, pair in enumerate(pairs)}
    table = [[numbers[t] for t in zip(a.table[p], b.table[q])]
             for p, q in pairs]
    accept = [combine(a.accept[p], b.accept[q]) for p, q in pairs]
    return DFA(table, accept).minimized()


# --- Queries -----------------------------------------------------------------

def predecessors(dfa):
    result = [[] for _ in dfa.table]
    for source, row in enumerate(dfa.table):
        for target in row:
            result[target].append(source)
    return result


def measure(dfa):
    """None if empty, 'infinite', or (number of strings, longest length)."""
    before = predecessors(dfa)
    live = {q for q, ok in enumerate(dfa.accept) if ok}
    stack = list(live)
    while stack:
        for source in before[stack.pop()]:
            if source not in live:
                live.add(source)
                stack.append(source)
    if 0 not in live:
        return None
    # Peel live states whose live successors are all done; leftovers cycle.
    waiting = {q: sum(t in live for t in dfa.table[q]) for q in live}
    ready = [q for q in live if waiting[q] == 0]
    totals = {}                  # state -> (strings from it, longest)
    while ready:
        state = ready.pop()
        count, longest = (1, 0) if dfa.accept[state] else (0, -1)
        for target in dfa.table[state]:
            if target in live:
                count += totals[target][0]
                longest = max(longest, totals[target][1] + 1)
        totals[state] = count, longest
        for source in before[state]:
            if source in live:
                waiting[source] -= 1
                if waiting[source] == 0:
                    ready.append(source)
    return totals[0] if len(totals) == len(live) else "infinite"


def shortlex_strings(dfa, limit):
    """The first `limit` accepted strings, as tuples of letter indices."""
    size = measure(dfa)
    if size is None or limit == 0:
        return []
    longest = None if size == "infinite" else size[1]
    before = predecessors(dfa)
    # finishing[n]: states from which some string of length n is accepted
    finishing = [{q for q, ok in enumerate(dfa.accept) if ok}]
    found = []
    length = 0
    while len(found) < limit and (longest is None or length <= longest):
        if length == len(finishing):
            finishing.append({s for q in finishing[-1] for s in before[q]})
        if 0 in finishing[length]:
            collect_strings(dfa, finishing, length, limit, found)
        length += 1
    return found


def collect_strings(dfa, finishing, length, limit, found):
    """Append accepted strings of one length, in order, up to the limit."""
    word = []
    stack = [(0, 0, None)]       # (depth, state, letter leading here)
    while stack and len(found) < limit:
        depth, state, letter = stack.pop()
        if letter is not None:
            del word[depth - 1:]
            word.append(letter)
        if depth == length:
            found.append(tuple(word))
            continue
        usable = finishing[length - depth - 1]
        for next_letter in reversed(range(len(dfa.table[state]))):
            target = dfa.table[state][next_letter]
            if target in usable:
                stack.append((depth + 1, target, next_letter))


def compare(a, b):
    """(verdict, shortest differing string or None)."""
    only_a = only_b = both = False
    witness = None
    for p, q, word in product_walk(a, b):
        in_a, in_b = a.accept[p], b.accept[q]
        only_a |= in_a and not in_b
        only_b |= in_b and not in_a
        both |= in_a and in_b
        if witness is None and in_a != in_b:
            witness = word
    if witness is None:
        return "equal", None
    if not only_a:
        return "subset", witness
    if not only_b:
        return "superset", witness
    return ("overlap" if both else "disjoint"), witness


def nearest(dfa, source):
    """(edits, string) for the best accepted string, or None.

    Dijkstra over (letters of source used, state). Labels compare by edits,
    then length, then the string, and every step preserves that order.
    """
    queue = [(0, 0, (), 0, 0)]   # edits, length, string, used, state
    done = set()
    while queue:
        edits, length, word, used, state = heapq.heappop(queue)
        if (used, state) in done:
            continue
        done.add((used, state))
        if used == len(source) and dfa.accept[state]:
            return edits, word
        if used < len(source):   # delete a source letter
            heapq.heappush(queue, (edits + 1, length, word, used + 1, state))
        for letter, target in enumerate(dfa.table[state]):
            longer = word + (letter,)
            heapq.heappush(              # insert
                queue, (edits + 1, length + 1, longer, used, target))
            if used < len(source):       # keep or replace
                cost = edits + (letter != source[used])
                heapq.heappush(
                    queue, (cost, length + 1, longer, used + 1, target))
    return None


# --- Commands ----------------------------------------------------------------

UNARY = {"not": complement, "star": star, "reverse": reverse}
BINARY = {
    "and": lambda a, b: product(a, b, lambda x, y: x and y),
    "or": lambda a, b: product(a, b, lambda x, y: x or y),
    "minus": lambda a, b: product(a, b, lambda x, y: x and not y),
    "then": concatenate,
}


def require(condition):
    if not condition:
        raise CommandError("bad arguments")


def is_name(word):
    return re.fullmatch(r"[a-z]{1,8}", word) is not None


def check_let(args):
    require(len(args) >= 2 and is_name(args[0]))
    operator, operands = args[1], args[2:]
    require((operator in UNARY and len(operands) == 1)
            or (operator in BINARY and len(operands) == 2))
    require(all(map(is_name, operands)))


def shaped(*checks):
    """Argument checker for a fixed list of word predicates."""
    def check(args):
        require(len(args) == len(checks))
        require(all(test(word) for test, word in zip(checks, args)))
    return check


def is_string(word):
    return re.fullmatch(r"[a-z]+|-", word) is not None


def is_alphabet(word):
    return (re.fullmatch(r"[a-z]{1,6}", word) is not None
            and len(set(word)) == len(word))


class Session:
    def __init__(self):
        self.alphabet = None
        self.names = {}

    def language(self, name):
        if name not in self.names:
            raise CommandError("unknown name")
        return self.names[name]

    def symbols(self, text):
        if text == "-":
            return []
        if any(char not in self.alphabet for char in text):
            raise CommandError("bad symbol")
        return [self.alphabet.index(char) for char in text]

    def render(self, word):
        return "".join(self.alphabet[i] for i in word) or "-"

    def cmd_alphabet(self, letters):
        self.alphabet = letters
        self.names = {}
        return []

    def cmd_def(self, name, regex):
        self.names[name] = from_regex(regex, self.alphabet)
        return []

    def cmd_let(self, name, operator, *operands):
        values = [self.language(o) for o in operands]
        function = (UNARY if operator in UNARY else BINARY)[operator]
        self.names[name] = function(*values)
        return []

    def cmd_show(self, name):
        dfa = self.language(name)
        lines = []
        for state, row in enumerate(dfa.table):
            moves = [f"{c}:{t}" for c, t in zip(self.alphabet, row)]
            suffix = ["accept"] if dfa.accept[state] else []
            lines.append(" ".join([str(state), *moves, *suffix]))
        return lines

    def cmd_info(self, name):
        dfa = self.language(name)
        size = measure(dfa)
        if size is None:
            detail = "empty"
        elif size == "infinite":
            detail = "infinite"
        else:
            detail = f"finite {size[0]}, longest {size[1]}"
        return [f"{len(dfa.table)} states, {detail}"]

    def cmd_test(self, name, text):
        dfa = self.language(name)
        states = [0]
        for letter in self.symbols(text):
            states.append(dfa.table[states[-1]][letter])
        verdict = "yes" if dfa.accept[states[-1]] else "no"
        return [" ".join(map(str, states)) + " " + verdict]

    def cmd_list(self, name, count):
        words = shortlex_strings(self.language(name), int(count))
        return [self.render(w) for w in words] or ["none"]

    def cmd_compare(self, first, second):
        verdict, witness = compare(self.language(first), self.language(second))
        if witness is None:
            return [verdict]
        return [f"{verdict} {self.render(witness)}"]

    def cmd_nearest(self, name, text):
        dfa = self.language(name)
        best = nearest(dfa, self.symbols(text))
        if best is None:
            return ["none"]
        return [f"{best[0]} {self.render(best[1])}"]

    COMMANDS = {
        "alphabet": (cmd_alphabet, shaped(is_alphabet)),
        "def": (cmd_def, shaped(is_name, bool)),
        "let": (cmd_let, check_let),
        "show": (cmd_show, shaped(is_name)),
        "info": (cmd_info, shaped(is_name)),
        "test": (cmd_test, shaped(is_name, is_string)),
        "list": (cmd_list,
                 shaped(is_name, re.compile(r"[0-9]{1,2}").fullmatch)),
        "compare": (cmd_compare, shaped(is_name, is_name)),
        "nearest": (cmd_nearest, shaped(is_name, is_string)),
    }

    def execute(self, words):
        if not words or words[0] not in self.COMMANDS:
            raise CommandError("unknown command")
        handler, check = self.COMMANDS[words[0]]
        check(words[1:])
        if self.alphabet is None and words[0] != "alphabet":
            raise CommandError("no alphabet")
        return handler(self, *words[1:])


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)    # string counts can be very large
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in session.execute(words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
