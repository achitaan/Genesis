"""Work with regular languages over a small alphabet.

Parts, from the bottom up:
  Dfa            a minimal complete automaton in canonical form; every language
                 is stored as one, so equal languages have equal automata
  Nfa            used to build Dfas for regular expressions and some operations
  regex          parser (to a postfix program) and compiler (program to Dfa)
  operations     combining languages
  analyses       counting, listing, comparing and nearest-string search
  Workspace      the alphabet and the named languages; one method per command
  COMMANDS       the command language: argument patterns and the method to call

Inside the automata letters are numbers: their positions in the alphabet.
"""

import heapq
import math
import operator
import re
import sys
from collections import deque
from dataclasses import dataclass
from itertools import islice
from typing import NamedTuple

EMPTY_STRING = "-"


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Deterministic automata ------------------------------------------------

@dataclass(frozen=True)
class Dfa:
    """A minimal complete automaton, states numbered breadth-first from 0.

    Make one with `build_dfa`, which establishes this form.
    """
    moves: tuple      # moves[state][letter] is the next state
    accepting: tuple  # accepting[state] is a bool

    @property
    def states(self):
        return range(len(self.moves))

    def is_dead(self, state):
        """Whether nothing is accepted from here (by minimality, a lone sink)."""
        return not self.accepting[state] and all(to == state for to in self.moves[state])

    def predecessors(self):
        """For each state, the states with a move to it (repeats possible)."""
        sources = [[] for _ in self.states]
        for state in self.states:
            for target in self.moves[state]:
                sources[target].append(state)
        return sources


def build_dfa(start, step, accepts, letter_count):
    """Make the canonical Dfa of an automaton given by functions.

    States may be any hashable values: `step(state, letter)` gives the next
    state and `accepts(state)` tells whether it accepts.
    """
    numbers = {start: 0}
    found = [start]
    moves = []
    for state in found:  # grows while being read
        row = []
        for letter in range(letter_count):
            target = step(state, letter)
            if target not in numbers:
                numbers[target] = len(found)
                found.append(target)
            row.append(numbers[target])
        moves.append(row)
    return _minimize(moves, [bool(accepts(state)) for state in found], letter_count)


def _minimize(moves, accepting, letter_count):
    """Merge equivalent states and number the result breadth-first from state 0."""
    group_of = _equivalence_groups(moves, accepting, letter_count)
    member = dict(zip(group_of, range(len(moves))))  # any member of each group
    numbers = {group_of[0]: 0}
    order = [group_of[0]]
    new_moves = []
    for group in order:  # grows while being read
        row = []
        for target in moves[member[group]]:
            target_group = group_of[target]
            if target_group not in numbers:
                numbers[target_group] = len(order)
                order.append(target_group)
            row.append(numbers[target_group])
        new_moves.append(tuple(row))
    return Dfa(tuple(new_moves), tuple(accepting[member[group]] for group in order))


def _equivalence_groups(moves, accepting, letter_count):
    """Hopcroft's algorithm: the group number of each state."""
    sources = [[[] for _ in moves] for _ in range(letter_count)]
    for state, row in enumerate(moves):
        for letter, target in enumerate(row):
            sources[letter][target].append(state)

    group_of = [int(flag) for flag in accepting]
    groups = [set(), set()]
    for state, group in enumerate(group_of):
        groups[group].add(state)

    waiting = {0, 1}
    while waiting:
        splitter = list(groups[waiting.pop()])
        for by_target in sources:
            entering = {}  # group -> its states that move into the splitter
            for target in splitter:
                for state in by_target[target]:
                    entering.setdefault(group_of[state], set()).add(state)
            for group, part in entering.items():
                if len(part) == len(groups[group]):
                    continue
                groups[group] -= part
                new_group = len(groups)
                groups.append(part)
                for state in part:
                    group_of[state] = new_group
                if group in waiting or len(part) <= len(groups[group]):
                    waiting.add(new_group)
                else:
                    waiting.add(group)
    return group_of


# --- Nondeterministic automata ---------------------------------------------

class Nfa:
    """A growing nondeterministic automaton with free (letterless) moves."""

    def __init__(self):
        self.moves = []  # per state, a list of (letters, target)
        self.free = []   # per state, a list of targets

    def add_state(self):
        self.moves.append([])
        self.free.append([])
        return len(self.moves) - 1

    def add_dfa(self, dfa):
        """Copy a Dfa in without its dead state's moves; return its offset."""
        offset = len(self.moves)
        for state in dfa.states:
            self.add_state()
            self.moves[-1].extend(((letter,), offset + target)
                                  for letter, target in enumerate(dfa.moves[state])
                                  if not dfa.is_dead(target))
        return offset

    def copy_from(self, first):
        """Duplicate all states from `first` on; return the shift to the copies."""
        last = len(self.moves)
        shift = last - first
        for state in range(first, last):
            self.moves.append([(letters, to + shift) for letters, to in self.moves[state]])
            self.free.append([to + shift for to in self.free[state]])
        return shift

    def determinize(self, starts, accepting, letter_count):
        accepting = frozenset(accepting)

        def step(states, letter):
            return self._closure(target for state in states
                                 for letters, target in self.moves[state] if letter in letters)

        return build_dfa(self._closure(starts), step,
                         lambda states: not accepting.isdisjoint(states), letter_count)

    def _closure(self, states):
        """The given states and all that free moves lead to."""
        reached = set(states)
        waiting = list(reached)
        while waiting:
            for target in self.free[waiting.pop()]:
                if target not in reached:
                    reached.add(target)
                    waiting.append(target)
        return frozenset(reached)


# --- Regular expressions: parsing ------------------------------------------
# A parsed regex is a postfix program: a list of (operation, argument) where
# LETTERS pushes a one-letter language and the others act on what was pushed.

LETTERS, EMPTY, CONCAT, UNION, STAR, PLUS, OPTIONAL, POWER = (
    "letters", "empty", "concat", "union", "star", "plus", "optional", "power")

SIMPLE_REPEATS = {"*": STAR, "+": PLUS, "?": OPTIONAL}


@dataclass
class OpenGroup:
    """Progress in a parenthesis, or in the whole regex, during parsing."""
    alternatives: int = 0  # finished ones
    items: int = 0         # in the current alternative


class RegexParser:
    """Reads left to right, failing at the first character that cannot follow.

    Every failure is reported at the current position, which is one past the
    end if the regex is incomplete. Nesting is kept on an explicit stack so
    that its depth is not limited.
    """

    def __init__(self, text, alphabet):
        self._text = text
        self._alphabet = alphabet
        self._position = 0
        self._program = []
        self._open = [OpenGroup()]

    def parse(self):
        while True:
            if self._take("("):
                self._open.append(OpenGroup())
                continue
            self._atom()
            self._finish_item()
            while len(self._open) > 1 and self._take(")"):
                self._finish_alternative()
                self._open.pop()
                self._finish_item()
            if self._take("|"):
                self._finish_alternative()
            elif self._position == len(self._text) and len(self._open) == 1:
                self._finish_alternative()
                return self._program

    # Characters

    def _peek(self):
        return self._text[self._position:self._position + 1]

    def _take(self, character):
        """Step over the character if it is next."""
        if self._peek() != character:
            return False
        self._position += 1
        return True

    def _take_one_of(self, characters):
        """Step over one of the characters, which must be next, and return it."""
        found = self._peek()
        if not found or found not in characters:
            raise CommandError(f"syntax at {self._position + 1}")
        self._position += 1
        return found

    # Structure

    def _emit(self, operation, argument=None):
        self._program.append((operation, argument))

    def _finish_item(self):
        """Read the repeats after an atom and join it to the alternative."""
        while (character := self._peek()) and character in "*+?{":
            self._position += 1
            if character == "{":
                self._emit(POWER, int(self._take_one_of("0123456789")))
                self._take_one_of("}")
            else:
                self._emit(SIMPLE_REPEATS[character])
        group = self._open[-1]
        group.items += 1
        if group.items > 1:
            self._emit(CONCAT)

    def _finish_alternative(self):
        group = self._open[-1]
        group.items = 0
        group.alternatives += 1
        if group.alternatives > 1:
            self._emit(UNION)

    def _atom(self):
        """Read any atom but a parenthesis."""
        character = self._take_one_of(self._alphabet + "._[")
        if character == "_":
            self._emit(EMPTY)
        elif character == ".":
            self._emit(LETTERS, frozenset(range(len(self._alphabet))))
        elif character == "[":
            self._emit(LETTERS, self._bracket())
        else:
            self._emit(LETTERS, frozenset([self._alphabet.index(character)]))

    def _bracket(self):
        negated = self._take("^")
        listed = {self._take_one_of(self._alphabet)}
        while not self._take("]"):
            listed.add(self._take_one_of(self._alphabet + "]"))
        return frozenset(number for number, letter in enumerate(self._alphabet)
                         if (letter in listed) != negated)


# --- Regular expressions: compiling ----------------------------------------

class Fragment(NamedTuple):
    """A part of the Nfa under construction, from `start` to `end`.

    Its states are those numbered from `first` up to the next fragment's.
    """
    first: int
    start: int
    end: int


class RegexCompiler:
    """Runs a postfix program, by Thompson's construction."""

    def __init__(self):
        self._nfa = Nfa()
        self._stack = []

    def compile(self, program, letter_count):
        for operation, argument in program:
            if operation == LETTERS:
                self._push_letters(argument)
            elif operation == EMPTY:
                self._wrap([], skip=True)
            elif operation == CONCAT:
                second, first = self._stack.pop(), self._stack.pop()
                self._stack.append(self._chain(first, second))
            elif operation == UNION:
                second, first = self._stack.pop(), self._stack.pop()
                self._wrap([first, second])
            elif operation == POWER:
                self._push_power(self._stack.pop(), argument)
            else:
                self._wrap([self._stack.pop()], skip=operation in (STAR, OPTIONAL),
                           loop=operation in (STAR, PLUS))
        (whole,) = self._stack
        return self._nfa.determinize([whole.start], [whole.end], letter_count)

    def _push_letters(self, letters):
        start, end = self._nfa.add_state(), self._nfa.add_state()
        self._nfa.moves[start].append((letters, end))
        self._stack.append(Fragment(start, start, end))

    def _wrap(self, parts, skip=False, loop=False):
        """Push a fragment that passes through any one of the parts.

        With `skip` it may also pass by them, with `loop` repeat them.
        """
        start, end = self._nfa.add_state(), self._nfa.add_state()
        free = self._nfa.free
        for part in parts:
            free[start].append(part.start)
            free[part.end].append(end)
            if loop:
                free[part.end].append(part.start)
        if skip:
            free[start].append(end)
        self._stack.append(Fragment(parts[0].first if parts else start, start, end))

    def _chain(self, first, second):
        self._nfa.free[first.end].append(second.start)
        return Fragment(first.first, first.start, second.end)

    def _push_power(self, part, count):
        if count == 0:
            self._wrap([], skip=True)
            return
        copies = [part]
        for _ in range(count - 1):
            previous = copies[-1]
            shift = self._nfa.copy_from(previous.first)
            copies.append(Fragment(*(state + shift for state in previous)))
        whole = copies[0]
        for copy in copies[1:]:
            whole = self._chain(whole, copy)
        self._stack.append(whole)


def compile_regex(text, alphabet):
    program = RegexParser(text, alphabet).parse()
    return RegexCompiler().compile(program, len(alphabet))


# --- Operations on languages -----------------------------------------------

def letter_count_of(dfa):
    return len(dfa.moves[0])


def complement(dfa):
    return Dfa(dfa.moves, tuple(not flag for flag in dfa.accepting))


def star(dfa):
    nfa = Nfa()
    hub = nfa.add_state()
    offset = nfa.add_dfa(dfa)
    nfa.free[hub].append(offset)
    for state in dfa.states:
        if dfa.accepting[state]:
            nfa.free[offset + state].append(hub)
    return nfa.determinize([hub], [hub], letter_count_of(dfa))


def reverse(dfa):
    nfa = Nfa()
    for _ in dfa.states:
        nfa.add_state()
    for state in dfa.states:
        for letter, target in enumerate(dfa.moves[state]):
            nfa.moves[target].append(((letter,), state))
    ends = [state for state in dfa.states if dfa.accepting[state]]
    return nfa.determinize(ends, [0], letter_count_of(dfa))


def concatenate(a, b):
    nfa = Nfa()
    a_offset = nfa.add_dfa(a)
    b_offset = nfa.add_dfa(b)
    for state in a.states:
        if a.accepting[state]:
            nfa.free[a_offset + state].append(b_offset)
    ends = [b_offset + state for state in b.states if b.accepting[state]]
    return nfa.determinize([a_offset], ends, letter_count_of(a))


def combine(keep):
    """Make the operation that keeps strings by `keep(in_a, in_b)`."""
    def operation(a, b):
        return build_dfa(
            (0, 0),
            lambda pair, letter: (a.moves[pair[0]][letter], b.moves[pair[1]][letter]),
            lambda pair: keep(a.accepting[pair[0]], b.accepting[pair[1]]),
            letter_count_of(a))
    return operation


intersection = combine(operator.and_)
union = combine(operator.or_)
difference = combine(operator.gt)
symmetric_difference = combine(operator.ne)

UNARY_OPERATIONS = {"not": complement, "star": star, "reverse": reverse}
BINARY_OPERATIONS = {
    "and": intersection, "or": union, "minus": difference, "then": concatenate}


# --- Analyses --------------------------------------------------------------
# Strings are sequences of letter numbers here.

def is_empty(dfa):
    return dfa.is_dead(0)


def measure(dfa):
    """Return (number of strings, greatest length), or None if infinite.

    The language must not be empty.
    """
    pending = [sum(not dfa.is_dead(to) for to in row) for row in dfa.moves]
    counts = [int(flag) for flag in dfa.accepting]
    longest = [0] * len(counts)
    sources = dfa.predecessors()
    # Take states whose live successors are all done; a cycle never gets done.
    ready = [state for state in dfa.states if pending[state] == 0 and not dfa.is_dead(state)]
    done = 0
    while ready:
        state = ready.pop()
        done += 1
        for source in sources[state]:
            counts[source] += counts[state]
            longest[source] = max(longest[source], longest[state] + 1)
            pending[source] -= 1
            if pending[source] == 0:
                ready.append(source)
    live = sum(not dfa.is_dead(state) for state in dfa.states)
    return (counts[0], longest[0]) if done == live else None


def strings_in_order(dfa):
    """Yield the strings of the language in shortlex order."""
    sources = dfa.predecessors()
    # hopeful[n] holds the states from which some string of length n is accepted.
    hopeful = [{state for state in dfa.states if dfa.accepting[state]}]
    while hopeful[-1]:
        if 0 in hopeful[-1]:
            yield from _strings_of_length(dfa, hopeful)
        hopeful.append({source for state in hopeful[-1] for source in sources[state]})


def _strings_of_length(dfa, hopeful):
    """Yield the strings of length len(hopeful) - 1 in alphabet order."""
    waiting = [(0, ())]
    while waiting:
        state, string = waiting.pop()
        remaining = len(hopeful) - 1 - len(string)
        if remaining == 0:
            yield string
            continue
        for letter in reversed(range(letter_count_of(dfa))):
            target = dfa.moves[state][letter]
            if target in hopeful[remaining - 1]:
                waiting.append((target, string + (letter,)))


def classify(a, b):
    """Name the relation of two different languages."""
    if is_empty(difference(a, b)):
        return "subset"
    if is_empty(difference(b, a)):
        return "superset"
    if is_empty(intersection(a, b)):
        return "disjoint"
    return "overlap"


class Effort(NamedTuple):
    """What it takes to finish a string: edits first, then letters written."""
    edits: float
    letters: int

    def plus(self, edits, letters):
        return Effort(self.edits + edits, self.letters + letters)


IMPOSSIBLE = Effort(math.inf, 0)


class NearestSearch:
    """Finds the string of a non-empty language nearest to a given one.

    A node (used, state) means that the first `used` letters of the given
    string are dealt with and the string written so far leads to `state`.
    """

    def __init__(self, dfa, given):
        self._dfa = dfa
        self._given = given
        self._efforts = self._least_efforts()

    def _least_efforts(self):
        """efforts[used][state]: the least effort from each node to the end."""
        sources = self._dfa.predecessors()
        rows = [self._spread([Effort(0, 0) if flag else IMPOSSIBLE
                              for flag in self._dfa.accepting], sources)]
        for letter in reversed(self._given):
            after = rows[-1]
            row = [min(after[state].plus(1, 0),
                       *(after[target].plus(written != letter, 1)
                         for written, target in enumerate(self._dfa.moves[state])))
                   for state in self._dfa.states]
            rows.append(self._spread(row, sources))
        rows.reverse()
        return rows

    @staticmethod
    def _spread(row, sources):
        """Improve the efforts of one row by insertions (Dijkstra's algorithm)."""
        waiting = [(effort, state) for state, effort in enumerate(row) if effort != IMPOSSIBLE]
        heapq.heapify(waiting)
        while waiting:
            effort, state = heapq.heappop(waiting)
            if effort > row[state]:
                continue
            through = effort.plus(1, 1)
            for source in sources[state]:
                if through < row[source]:
                    row[source] = through
                    heapq.heappush(waiting, (through, source))
        return row

    def result(self):
        """Return (edits, string), the shortlex-first of the nearest strings."""
        best = self._efforts[0][0]
        nodes = self._with_deletions({(0, 0)})
        string = []
        while len(string) < best.letters:
            for letter in range(letter_count_of(self._dfa)):
                following = {node for start in nodes for node in self._write(start, letter)}
                if following:
                    break
            string.append(letter)
            nodes = self._with_deletions(following)
        return best.edits, string

    def _with_deletions(self, nodes):
        """Add the nodes reached by deleting letters without wasted effort."""
        reached = set()
        for used, state in nodes:
            while (used, state) not in reached:
                reached.add((used, state))
                if used < len(self._given) and self._is_optimal((used, state),
                                                                (used + 1, state), 1, 0):
                    used += 1
        return reached

    def _write(self, node, letter):
        """Yield the nodes reached by writing a letter without wasted effort."""
        used, state = node
        target = self._dfa.moves[state][letter]
        if self._is_optimal(node, (used, target), 1, 1):
            yield used, target
        if used < len(self._given):
            changed = self._given[used] != letter
            if self._is_optimal(node, (used + 1, target), changed, 1):
                yield used + 1, target

    def _is_optimal(self, node, following, edits, letters):
        used, state = node
        next_used, next_state = following
        return (self._efforts[used][state]
                == self._efforts[next_used][next_state].plus(edits, letters))


# --- The workspace ---------------------------------------------------------

class Workspace:
    """The alphabet and the named languages, and the commands on them."""

    def __init__(self):
        self._alphabet = ""
        self._languages = {}

    @property
    def has_alphabet(self):
        return bool(self._alphabet)

    def _language(self, name):
        if name not in self._languages:
            raise CommandError("unknown name")
        return self._languages[name]

    def _encode(self, text):
        if not set(text) <= set(self._alphabet):
            raise CommandError("bad symbol")
        return [self._alphabet.index(letter) for letter in text]

    def _decode(self, string):
        return "".join(self._alphabet[number] for number in string) or EMPTY_STRING

    # Commands

    def set_alphabet(self, letters):
        self._alphabet = letters
        self._languages = {}
        return []

    def define(self, name, regex):
        self._languages[name] = compile_regex(regex, self._alphabet)
        return []

    def let(self, name, operation, *operand_names):
        operands = [self._language(operand) for operand in operand_names]
        self._languages[name] = operation(*operands)
        return []

    def show(self, name):
        dfa = self._language(name)
        output = []
        for state in dfa.states:
            moves = [f"{letter}:{target}"
                     for letter, target in zip(self._alphabet, dfa.moves[state])]
            ending = ["accept"] if dfa.accepting[state] else []
            output.append(" ".join([str(state), *moves, *ending]))
        return output

    def info(self, name):
        dfa = self._language(name)
        if is_empty(dfa):
            size = "empty"
        elif (measured := measure(dfa)) is None:
            size = "infinite"
        else:
            size = "finite {}, longest {}".format(*measured)
        return [f"{len(dfa.states)} states, {size}"]

    def test(self, name, text):
        dfa = self._language(name)
        path = [0]
        for letter in self._encode(text):
            path.append(dfa.moves[path[-1]][letter])
        verdict = "yes" if dfa.accepting[path[-1]] else "no"
        return [" ".join([*map(str, path), verdict])]

    def list(self, name, count):
        strings = islice(strings_in_order(self._language(name)), count)
        return [self._decode(string) for string in strings] or ["none"]

    def compare(self, a_name, b_name):
        a = self._language(a_name)
        b = self._language(b_name)
        if a == b:
            return ["equal"]
        witness = next(strings_in_order(symmetric_difference(a, b)))
        return [f"{classify(a, b)} {self._decode(witness)}"]

    def nearest(self, name, text):
        dfa = self._language(name)
        given = self._encode(text)
        if is_empty(dfa):
            return ["none"]
        edits, string = NearestSearch(dfa, given).result()
        return [f"{edits} {self._decode(string)}"]


# --- Command language ------------------------------------------------------
# An argument parser turns a word into a value or raises ValueError.

def matching(pattern, convert=str):
    """Make a parser for words that match a regular expression entirely."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise ValueError(word)
        return convert(word)

    return parse


def one_of(table):
    """Make a parser for the keys of a table, giving their values."""
    def parse(word):
        if word not in table:
            raise ValueError(word)
        return table[word]

    return parse


def distinct_letters(word):
    if len(set(word)) != len(word):
        raise ValueError(word)
    return word


NAME = matching(r"[a-z]{1,8}")
ALPHABET = matching(r"[a-z]{1,6}", distinct_letters)
REGEX = str
STRING = matching(r"-|[a-z]+", lambda word: "" if word == EMPTY_STRING else word)
COUNT = matching(r"[0-9]{1,2}", int)
UNARY = one_of(UNARY_OPERATIONS)
BINARY = one_of(BINARY_OPERATIONS)

# Command name -> (accepted argument lists, method)
COMMANDS = {
    "alphabet": ([(ALPHABET,)], Workspace.set_alphabet),
    "def": ([(NAME, REGEX)], Workspace.define),
    "let": ([(NAME, UNARY, NAME), (NAME, BINARY, NAME, NAME)], Workspace.let),
    "show": ([(NAME,)], Workspace.show),
    "info": ([(NAME,)], Workspace.info),
    "test": ([(NAME, STRING)], Workspace.test),
    "list": ([(NAME, COUNT)], Workspace.list),
    "compare": ([(NAME, NAME)], Workspace.compare),
    "nearest": ([(NAME, STRING)], Workspace.nearest),
}


def parse_arguments(signatures, words):
    """Parse words by the signature that has as many arguments."""
    for parsers in signatures:
        if len(parsers) == len(words):
            try:
                return [parse(word) for parse, word in zip(parsers, words)]
            except ValueError:
                break
    raise CommandError("bad arguments")


def execute(workspace, words):
    """Carry out one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    signatures, method = COMMANDS[words[0]]
    arguments = parse_arguments(signatures, words[1:])
    if not workspace.has_alphabet and method is not Workspace.set_alphabet:
        raise CommandError("no alphabet")
    return method(workspace, *arguments)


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
    sys.set_int_max_str_digits(0)  # string counts can be very long numbers
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
