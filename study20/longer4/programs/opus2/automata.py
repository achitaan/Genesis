"""Work with regular languages over a small alphabet.

Commands are read from stdin. Every language is kept as its canonical minimal
automaton (`Dfa`), so equal languages are equal values. Operations describe the
automaton of their result by a start state and a step function over any hashable
states; `build_dfa` explores, minimises and numbers it. Regular expressions are
compiled with the same operations.
"""

import heapq
import re
import sys
from dataclasses import dataclass, field
from functools import cached_property
from itertools import islice


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Automata --------------------------------------------------------------


@dataclass(frozen=True)
class Dfa:
    """A minimal complete automaton; state 0 is the start.

    States are numbered breadth-first by letters in alphabet order, so a
    lower number means a shortlex-earlier first string leading to the state.
    """

    alphabet: str
    moves: tuple  # moves[state][letter index] -> state
    accepting: frozenset

    @cached_property
    def dead(self):
        """The state from which nothing is accepted, or None."""
        for state, row in enumerate(self.moves):
            if state not in self.accepting and all(to == state for to in row):
                return state
        return None

    @cached_property
    def predecessors(self):
        """predecessors[letter index][state] -> list of states."""
        return invert_moves(self.moves, len(self.alphabet))

    @property
    def is_empty(self):
        return not self.accepting

    def path(self, string):
        """The states visited while reading a string."""
        states = [0]
        for letter in string:
            states.append(self.moves[states[-1]][self.alphabet.index(letter)])
        return states

    def first_string(self):
        """The shortlex-first string of a language that is not empty."""
        arrival = {0: ""}
        for state, row in enumerate(self.moves):
            for letter, target in zip(self.alphabet, row):
                if target not in arrival:
                    arrival[target] = arrival[state] + letter
        return arrival[min(self.accepting)]

    def measure(self):
        """(number of strings, greatest length), or None if infinite.

        Visits the live states in topological order; a cycle among them, which
        makes the language infinite, leaves some unvisited.
        """
        if self.is_empty:
            return 0, 0
        live = [state for state in range(len(self.moves)) if state != self.dead]
        incoming = [0] * len(self.moves)
        for state in live:
            for target in self.moves[state]:
                incoming[target] += 1
        ways = [0] * len(self.moves)
        longest = [0] * len(self.moves)
        ways[0] = 1
        ready = [0] if incoming[0] == 0 else []
        visited = 0
        while ready:
            state = ready.pop()
            visited += 1
            for target in self.moves[state]:
                if target == self.dead:
                    continue
                ways[target] += ways[state]
                longest[target] = max(longest[target], longest[state] + 1)
                incoming[target] -= 1
                if incoming[target] == 0:
                    ready.append(target)
        if visited < len(live):
            return None
        return (
            sum(ways[state] for state in self.accepting),
            max(longest[state] for state in self.accepting),
        )

    def strings(self):
        """Yield the strings of the language in shortlex order."""
        # finishing[n]: states from which some string of length n is accepted.
        finishing = [self.accepting]
        while finishing[-1]:
            yield from self._strings_of_length(len(finishing) - 1, finishing)
            finishing.append(
                frozenset(
                    source
                    for sources in self.predecessors
                    for target in finishing[-1]
                    for source in sources[target]
                )
            )

    def _strings_of_length(self, length, finishing):
        pending = [(0, "")] if 0 in finishing[length] else []
        while pending:
            state, prefix = pending.pop()
            remaining = length - len(prefix)
            if remaining == 0:
                yield prefix
                continue
            for letter, target in reversed(list(zip(self.alphabet, self.moves[state]))):
                if target in finishing[remaining - 1]:
                    pending.append((target, prefix + letter))


def invert_moves(moves, letter_count):
    sources = [[[] for _ in moves] for _ in range(letter_count)]
    for state, row in enumerate(moves):
        for letter, target in enumerate(row):
            sources[letter][target].append(state)
    return sources


def build_dfa(alphabet, start, step, accepts):
    """Make the canonical automaton of an implicitly given deterministic one.

    States are any hashable values; `step(state, letter index)` gives the next
    one and `accepts(state)` tells whether it is accepting.
    """
    states, moves = explore(start, step, len(alphabet))
    accepting = {i for i, state in enumerate(states) if accepts(state)}
    block_of = equivalence_classes(moves, accepting, len(alphabet))

    # Rows of equivalent states agree once targets are read as blocks.
    block_row = {}
    for state, row in enumerate(moves):
        block_row.setdefault(block_of[state], [block_of[target] for target in row])
    accepting_blocks = {block_of[state] for state in accepting}

    blocks, canonical_moves = explore(
        block_of[0], lambda block, letter: block_row[block][letter], len(alphabet)
    )
    return Dfa(
        alphabet,
        tuple(canonical_moves),
        frozenset(i for i, block in enumerate(blocks) if block in accepting_blocks),
    )


def explore(start, step, letter_count):
    """Number the reachable states breadth-first; return them and their moves."""
    number = {start: 0}
    states = [start]
    moves = []
    for state in states:  # grows during the loop
        row = []
        for letter in range(letter_count):
            target = step(state, letter)
            if target not in number:
                number[target] = len(states)
                states.append(target)
            row.append(number[target])
        moves.append(tuple(row))
    return states, moves


def equivalence_classes(moves, accepting, letter_count):
    """Hopcroft's algorithm: a list giving each state's class number."""
    sources = invert_moves(moves, letter_count)
    rejecting = set(range(len(moves))) - accepting
    blocks = [set(group) for group in (accepting, rejecting) if group]
    block_of = [0] * len(moves)
    for index, block in enumerate(blocks):
        for state in block:
            block_of[state] = index
    pending = set(range(len(blocks)))
    while pending:
        splitter = list(blocks[pending.pop()])
        for letter in range(letter_count):
            touched = {}
            for target in splitter:
                for state in sources[letter][target]:
                    touched.setdefault(block_of[state], set()).add(state)
            for index, inside in touched.items():
                block = blocks[index]
                if len(inside) == len(block):
                    continue
                block -= inside
                # The smaller part becomes the new block. If the old one is
                # pending, both parts now are; if not, the smaller suffices.
                if len(inside) > len(block):
                    blocks[index], inside = inside, block
                for state in inside:
                    block_of[state] = len(blocks)
                pending.add(len(blocks))
                blocks.append(inside)
    return block_of


# --- Operations on languages -----------------------------------------------


def empty_string(alphabet):
    return build_dfa(alphabet, True, lambda state, letter: False, bool)


def one_letter(alphabet, letters):
    """The strings consisting of one letter among `letters`."""

    def step(state, letter):
        return "end" if state == "start" and alphabet[letter] in letters else "dead"

    return build_dfa(alphabet, "start", step, lambda state: state == "end")


def combine(a, b, keep):
    """Strings for which keep(is in a, is in b) holds."""
    return build_dfa(
        a.alphabet,
        (0, 0),
        lambda pair, letter: (a.moves[pair[0]][letter], b.moves[pair[1]][letter]),
        lambda pair: keep(pair[0] in a.accepting, pair[1] in b.accepting),
    )


def intersection(a, b):
    return combine(a, b, lambda in_a, in_b: in_a and in_b)


def union(a, b):
    return combine(a, b, lambda in_a, in_b: in_a or in_b)


def difference(a, b):
    return combine(a, b, lambda in_a, in_b: in_a and not in_b)


def symmetric_difference(a, b):
    return combine(a, b, lambda in_a, in_b: in_a != in_b)


def complement(a):
    return build_dfa(
        a.alphabet,
        0,
        lambda state, letter: a.moves[state][letter],
        lambda state: state not in a.accepting,
    )


def concatenation(a, b):
    # A state is a's state with the states of every run of b under way.
    def enter(state, runs):
        if state in a.accepting:
            runs = runs | {0}
        return state, frozenset(runs - {b.dead})

    def step(pair, letter):
        state, runs = pair
        return enter(a.moves[state][letter], {b.moves[run][letter] for run in runs})

    return build_dfa(
        a.alphabet,
        enter(0, set()),
        step,
        lambda pair: not b.accepting.isdisjoint(pair[1]),
    )


def star(a):
    # A state is the set of runs of a under way, and whether nothing was read.
    def step(state, letter):
        runs = {a.moves[run][letter] for run in state[1]} - {a.dead}
        if not a.accepting.isdisjoint(runs):
            runs.add(0)
        return False, frozenset(runs)

    return build_dfa(
        a.alphabet,
        (True, frozenset({0})),
        step,
        lambda state: state[0] or not a.accepting.isdisjoint(state[1]),
    )


def reversal(a):
    return build_dfa(
        a.alphabet,
        a.accepting,
        lambda states, letter: frozenset(
            source for state in states for source in a.predecessors[letter][state]
        ),
        lambda states: 0 in states,
    )


def power(a, exponent):
    result = empty_string(a.alphabet)
    for _ in range(exponent):
        result = concatenation(result, a)
    return result


# --- Regular expressions ---------------------------------------------------


@dataclass
class OpenGroup:
    """A parenthesised part, or the whole expression, still being read."""

    alternatives: list = field(default_factory=list)
    items: list = field(default_factory=list)  # of the current alternative

    def end_alternative(self):
        self.alternatives.append(merge_balanced(self.items, concatenation))
        self.items = []

    def finish(self):
        self.end_alternative()
        return merge_balanced(self.alternatives, union)


def merge_balanced(parts, operation):
    """Join parts pairwise, so that long expressions stay cheap."""
    while len(parts) > 1:
        pairs = [parts[i : i + 2] for i in range(0, len(parts), 2)]
        parts = [operation(*pair) if len(pair) == 2 else pair[0] for pair in pairs]
    return parts[0]


class RegexCompiler:
    """Compiles one expression, reading it once from left to right.

    Any text accepted so far can be completed to a valid expression, so the
    first character refused is the position to report.
    """

    def __init__(self, alphabet, text):
        self.alphabet = alphabet
        self.text = text
        self.position = 0  # characters accepted so far

    def compile(self):
        groups = [OpenGroup()]
        while self.position < len(self.text):
            items = groups[-1].items
            if self._accept("("):
                groups.append(OpenGroup())
            elif not items:
                items.append(self._atom())
            elif self._accept("|"):
                groups[-1].end_alternative()
            elif len(groups) > 1 and self._accept(")"):
                closed = groups.pop()
                groups[-1].items.append(closed.finish())
            elif self._accept("*"):
                items[-1] = star(items[-1])
            elif self._accept("+"):
                items[-1] = concatenation(items[-1], star(items[-1]))
            elif self._accept("?"):
                items[-1] = union(items[-1], empty_string(self.alphabet))
            elif self._accept("{"):
                exponent = int(self._expect("0123456789"))
                self._expect("}")
                items[-1] = power(items[-1], exponent)
            else:
                items.append(self._atom())
        if len(groups) > 1 or not groups[-1].items:
            raise self._error()
        return groups[-1].finish()

    def _atom(self):
        if self._accept("."):
            return one_letter(self.alphabet, self.alphabet)
        if self._accept("_"):
            return empty_string(self.alphabet)
        if self._accept("["):
            return one_letter(self.alphabet, self._letter_set())
        return one_letter(self.alphabet, self._expect(self.alphabet))

    def _letter_set(self):
        """The rest of a bracketed set, after its `[`."""
        negated = self._accept("^")
        listed = {self._expect(self.alphabet)}
        while not self._accept("]"):
            listed.add(self._expect(self.alphabet))
        return set(self.alphabet) - listed if negated else listed

    def _accept(self, character):
        if self.text[self.position : self.position + 1] != character:
            return False
        self.position += 1
        return True

    def _expect(self, characters):
        """Take one character, which must be among those given."""
        if self.position == len(self.text) or self.text[self.position] not in characters:
            raise self._error()
        self.position += 1
        return self.text[self.position - 1]

    def _error(self):
        return CommandError(f"syntax at {self.position + 1}")


# --- Nearest string --------------------------------------------------------


def nearest_string(dfa, source):
    """(edits, target): the string of a non-empty language closest to `source`.

    A node (state, i) means that the target so far leads to `state` and the
    first i letters of the source are used up. `remaining_costs` gives the
    least (edits, target letters) from each node to the end; following the
    moves that keep to it, smallest letter first, spells the target.
    """
    costs = remaining_costs(dfa, source)
    edits, length = costs[0, 0]
    nodes = {(0, 0)}
    target = ""
    while len(target) < length:
        nodes = with_deletions(nodes, costs, len(source))
        for index, letter in enumerate(dfa.alphabet):
            following = set()
            for state, i in nodes:
                goal_edits, goal_length = costs[state, i]
                reached = dfa.moves[state][index]
                options = [(reached, i, 1)]
                if i < len(source):
                    options.append((reached, i + 1, int(source[i] != letter)))
                for next_state, next_i, cost in options:
                    needed = (goal_edits - cost, goal_length - 1)
                    if costs.get((next_state, next_i)) == needed:
                        following.add((next_state, next_i))
            if following:
                nodes = following
                target += letter
                break
    return edits, target


def with_deletions(nodes, costs, source_length):
    """Add the nodes reached by deleting source letters at no loss."""
    result = set(nodes)
    for state, i in nodes:
        while i < source_length:
            edits, length = costs[state, i]
            i += 1
            if costs.get((state, i)) != (edits - 1, length):
                break
            result.add((state, i))
    return result


def remaining_costs(dfa, source):
    """Dijkstra's algorithm backwards from the accepting ends."""
    costs = {}
    queue = [((0, 0), (state, len(source))) for state in dfa.accepting]
    heapq.heapify(queue)
    while queue:
        cost, node = heapq.heappop(queue)
        if node in costs:
            continue
        costs[node] = cost
        edits, length = cost
        state, i = node
        if i > 0:
            heapq.heappush(queue, ((edits + 1, length), (state, i - 1)))
        for letter, sources in zip(dfa.alphabet, dfa.predecessors):
            for previous in sources[state]:
                heapq.heappush(queue, ((edits + 1, length + 1), (previous, i)))
                if i > 0:
                    changed = int(source[i - 1] != letter)
                    heapq.heappush(
                        queue, ((edits + changed, length + 1), (previous, i - 1))
                    )
    return costs


# --- Commands --------------------------------------------------------------

UNARY_OPERATIONS = {"not": complement, "star": star, "reverse": reversal}
BINARY_OPERATIONS = {
    "and": intersection,
    "or": union,
    "minus": difference,
    "then": concatenation,
}


def show_string(string):
    return string or "-"


class Workspace:
    """Carries out commands. Each method returns the list of lines to print."""

    def __init__(self):
        self.alphabet = None
        self.languages = {}

    def _require_alphabet(self):
        if self.alphabet is None:
            raise CommandError("no alphabet")

    def _require_language(self, name):
        self._require_alphabet()
        if name not in self.languages:
            raise CommandError("unknown name")
        return self.languages[name]

    def _require_symbols(self, string):
        if not set(string) <= set(self.alphabet):
            raise CommandError("bad symbol")

    def set_alphabet(self, letters):
        self.alphabet = letters
        self.languages = {}
        return []

    def define(self, name, regex):
        self._require_alphabet()
        self.languages[name] = RegexCompiler(self.alphabet, regex).compile()
        return []

    def let_unary(self, name, operation, operand):
        a = self._require_language(operand)
        self.languages[name] = UNARY_OPERATIONS[operation](a)
        return []

    def let_binary(self, name, operation, left, right):
        a = self._require_language(left)
        b = self._require_language(right)
        self.languages[name] = BINARY_OPERATIONS[operation](a, b)
        return []

    def show(self, name):
        dfa = self._require_language(name)
        lines = []
        for state, row in enumerate(dfa.moves):
            moves = [f"{a}:{target}" for a, target in zip(dfa.alphabet, row)]
            mark = ["accept"] if state in dfa.accepting else []
            lines.append(" ".join([str(state), *moves, *mark]))
        return lines

    def info(self, name):
        dfa = self._require_language(name)
        if dfa.is_empty:
            kind = "empty"
        elif (measure := dfa.measure()) is None:
            kind = "infinite"
        else:
            count, longest = measure
            kind = f"finite {count}, longest {longest}"
        return [f"{len(dfa.moves)} states, {kind}"]

    def test(self, name, string):
        dfa = self._require_language(name)
        self._require_symbols(string)
        states = dfa.path(string)
        verdict = "yes" if states[-1] in dfa.accepting else "no"
        return [" ".join([*map(str, states), verdict])]

    def list(self, name, count):
        dfa = self._require_language(name)
        return [show_string(s) for s in islice(dfa.strings(), count)] or ["none"]

    def compare(self, left, right):
        a = self._require_language(left)
        b = self._require_language(right)
        if a == b:
            return ["equal"]
        if difference(a, b).is_empty:
            verdict = "subset"
        elif difference(b, a).is_empty:
            verdict = "superset"
        elif intersection(a, b).is_empty:
            verdict = "disjoint"
        else:
            verdict = "overlap"
        witness = symmetric_difference(a, b).first_string()
        return [f"{verdict} {show_string(witness)}"]

    def nearest(self, name, string):
        dfa = self._require_language(name)
        self._require_symbols(string)
        if dfa.is_empty:
            return ["none"]
        edits, target = nearest_string(dfa, string)
        return [f"{edits} {show_string(target)}"]


# --- Command language ------------------------------------------------------


def word_parser(pattern, convert=str):
    """Make a parser for argument words that match a regular expression."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise CommandError("bad arguments")
        return convert(word)

    return parse


def parse_alphabet(word):
    if not re.fullmatch(r"[a-z]{1,6}", word) or len(set(word)) < len(word):
        raise CommandError("bad arguments")
    return word


parse_name = word_parser(r"[a-z]{1,8}")
parse_regex = word_parser(r".+")
parse_string = word_parser(r"-|[a-z]+", lambda word: "" if word == "-" else word)
parse_count = word_parser(r"[0-9]{1,2}", int)
parse_unary = word_parser("|".join(UNARY_OPERATIONS))
parse_binary = word_parser("|".join(BINARY_OPERATIONS))

# Command word -> its forms, each (method, parser of each argument). The forms
# of one command differ in their number of arguments.
COMMANDS = {
    "alphabet": [(Workspace.set_alphabet, (parse_alphabet,))],
    "def": [(Workspace.define, (parse_name, parse_regex))],
    "let": [
        (Workspace.let_unary, (parse_name, parse_unary, parse_name)),
        (Workspace.let_binary, (parse_name, parse_binary, parse_name, parse_name)),
    ],
    "show": [(Workspace.show, (parse_name,))],
    "info": [(Workspace.info, (parse_name,))],
    "test": [(Workspace.test, (parse_name, parse_string))],
    "list": [(Workspace.list, (parse_name, parse_count))],
    "compare": [(Workspace.compare, (parse_name, parse_name))],
    "nearest": [(Workspace.nearest, (parse_name, parse_string))],
}


def execute(workspace, words):
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    for method, parsers in COMMANDS[command]:
        if len(parsers) == len(arguments):
            values = [parse(word) for parse, word in zip(parsers, arguments)]
            return method(workspace, *values)
    raise CommandError("bad arguments")


def run(text):
    """Yield the output lines for a whole input."""
    workspace = Workspace()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(workspace, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    sys.set_int_max_str_digits(0)  # counts of strings can be very long
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
