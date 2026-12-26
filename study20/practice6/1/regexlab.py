"""Compile regular expressions to minimal automata and study them.

Commands, one per line:

    let NAME = PATTERN      compile and remember a pattern
    show NAME               print the minimal automaton as a table
    match NAME TEXT         does the whole text match?
    find NAME TEXT          list the longest matches, left to right
    list NAME N             the N shortest strings, in alphabetical order
    same NAME NAME          do two patterns match the same strings?

Patterns have literals, . [a-z] [^...] \\d \\w \\s, grouping, | * + ? {m,n}.
Lines beginning with # are comments.
"""
from __future__ import annotations

import sys
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import reduce

ALPHABET = frozenset(map(chr, range(32, 127)))
DIGITS = frozenset("0123456789")
LETTERS = frozenset(c for c in ALPHABET if c.isalpha())
CLASSES = {"d": DIGITS, "w": LETTERS | DIGITS | {"_"}, "s": frozenset(" ")}
CLASSES |= {name.upper(): ALPHABET - chars for name, chars in CLASSES.items()}
MAX_REPEAT = 50
MAX_STATES = 2000


class PatternError(Exception):
    pass


# Syntax trees

@dataclass(frozen=True)
class Chars:
    chars: frozenset[str]


@dataclass(frozen=True)
class Empty:
    pass


@dataclass(frozen=True)
class Seq:
    first: Node
    second: Node


@dataclass(frozen=True)
class Alt:
    left: Node
    right: Node


@dataclass(frozen=True)
class Star:
    body: Node


Node = Chars | Empty | Seq | Alt | Star


class PatternParser:
    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        self.at = 0

    def parse(self) -> Node:
        node = self.alternatives()
        if self.at < len(self.pattern):
            raise self.error("unmatched ')'")
        return node

    def error(self, message: str) -> PatternError:
        return PatternError(f"{message} at column {self.at + 1}")

    def peek(self) -> str:
        return self.pattern[self.at:self.at + 1]

    def take(self) -> str:
        if self.at >= len(self.pattern):
            raise self.error("pattern ends too early")
        self.at += 1
        return self.pattern[self.at - 1]

    def alternatives(self) -> Node:
        node = self.sequence()
        while self.peek() == "|":
            self.take()
            node = Alt(node, self.sequence())
        return node

    def sequence(self) -> Node:
        parts: list[Node] = []
        while self.peek() not in ("", "|", ")"):
            parts.append(self.repeated())
        return reduce(Seq, parts) if parts else Empty()

    def repeated(self) -> Node:
        node = self.atom()
        while (mark := self.peek()) and mark in "*+?{":
            self.take()
            if mark == "*":
                node = Star(node)
            elif mark == "+":
                node = Seq(node, Star(node))
            elif mark == "?":
                node = Alt(node, Empty())
            else:
                node = self.counted(node)
        return node

    def counted(self, node: Node) -> Node:
        close = self.pattern.find("}", self.at)
        low_text, comma, high_text = self.pattern[self.at:max(close, self.at)].partition(",")
        if not low_text.isdecimal() or not (high_text.isdecimal() or not high_text):
            raise self.error("bad repeat count")
        low = int(low_text)
        high = int(high_text) if high_text else None if comma else low
        if max(low, high or 0) > MAX_REPEAT or (high is not None and high < low):
            raise self.error(f"repeat count out of order or above {MAX_REPEAT}")
        self.at = close + 1
        required: list[Node] = [node] * low
        if high is None:
            return reduce(Seq, [*required, Star(node)])
        optional: Node = Empty()
        for _ in range(high - low):
            optional = Alt(Seq(node, optional), Empty())
        return reduce(Seq, [*required, optional])

    def atom(self) -> Node:
        char = self.take()
        if char == "(":
            node = self.alternatives()
            if self.peek() != ")":
                raise self.error("missing ')'")
            self.take()
            return node
        if char == "[":
            return Chars(self.bracket())
        if char == ".":
            return Chars(ALPHABET)
        if char == "\\":
            return Chars(self.escaped())
        if char in "*+?{":
            self.at -= 1
            raise self.error(f"nothing to repeat before '{char}'")
        return Chars(frozenset(char))

    def escaped(self) -> frozenset[str]:
        char = self.take()
        if char in CLASSES:
            return CLASSES[char]
        if char.isalnum():
            raise self.error(f"unknown escape '\\{char}'")
        return frozenset(char)

    def bracket(self) -> frozenset[str]:
        negated = self.peek() == "^"
        if negated:
            self.take()
        members: set[str] = set()
        while (char := self.take()) != "]":
            if char == "\\":
                members |= self.escaped()
            elif self.peek() == "-" and self.pattern[self.at + 1:self.at + 2] not in ("", "]"):
                self.take()
                last = self.take()
                if last < char:
                    raise self.error(f"range {char}-{last} is backwards")
                members.update(map(chr, range(ord(char), ord(last) + 1)))
            else:
                members.add(char)
        return ALPHABET - members if negated else frozenset(members)


class Nfa:
    """Thompson's construction: one start and one accepting state."""

    def __init__(self, tree: Node) -> None:
        self.empty_moves: list[list[int]] = []
        self.moves: list[tuple[frozenset[str], int] | None] = []
        self.start, self.accept = self.build(tree)

    def state(self) -> int:
        self.empty_moves.append([])
        self.moves.append(None)
        return len(self.moves) - 1

    def build(self, node: Node) -> tuple[int, int]:
        match node:
            case Seq(first, second):
                start, middle = self.build(first)
                after, end = self.build(second)
                self.empty_moves[middle].append(after)
                return start, end
        start, end = self.state(), self.state()
        match node:
            case Chars(chars):
                self.moves[start] = chars, end
            case Empty():
                self.empty_moves[start].append(end)
            case Alt(left, right):
                for branch in (left, right):
                    inner_start, inner_end = self.build(branch)
                    self.empty_moves[start].append(inner_start)
                    self.empty_moves[inner_end].append(end)
            case Star(body):
                inner_start, inner_end = self.build(body)
                self.empty_moves[start] += [inner_start, end]
                self.empty_moves[inner_end] += [inner_start, end]
        return start, end

    def closure(self, states: set[int]) -> frozenset[int]:
        pending, reached = list(states), set(states)
        while pending:
            for target in self.empty_moves[pending.pop()]:
                if target not in reached:
                    reached.add(target)
                    pending.append(target)
        return frozenset(reached)


@dataclass
class Dfa:
    """State 0 is the start; a missing move means the match has failed."""
    moves: list[dict[str, int]]
    accepting: set[int]

    @classmethod
    def from_nfa(cls, nfa: Nfa) -> Dfa:
        start = nfa.closure({nfa.start})
        numbers = {start: 0}
        moves: list[dict[str, int]] = []
        queue = deque([start])
        while queue:
            targets: dict[str, set[int]] = {}
            for state in queue.popleft():
                if move := nfa.moves[state]:
                    for char in move[0]:
                        targets.setdefault(char, set()).add(move[1])
            row = {}
            for char in sorted(targets):
                group = nfa.closure(targets[char])
                if group not in numbers:
                    if len(numbers) >= MAX_STATES:
                        raise PatternError(f"automaton needs more than {MAX_STATES} states")
                    numbers[group] = len(numbers)
                    queue.append(group)
                row[char] = numbers[group]
            moves.append(row)
        return cls(moves, {n for group, n in numbers.items() if nfa.accept in group})

    def minimal(self) -> Dfa:
        """Merge states by refining a partition until it is stable (Moore)."""
        useful = self.live_states()
        block = [int(state in self.accepting) for state in range(len(self.moves))]
        while True:
            signatures: dict[object, int] = {}
            refined = []
            for state, row in enumerate(self.moves):
                outgoing = frozenset((c, block[t]) for c, t in row.items() if t in useful)
                refined.append(signatures.setdefault((block[state], outgoing), len(signatures)))
            if len(signatures) == len(set(block)):
                break
            block = refined
        return self.merged(refined, useful)

    def live_states(self) -> set[int]:
        live = set(self.accepting)
        while more := {s for s, row in enumerate(self.moves)
                       if s not in live and not live.isdisjoint(row.values())}:
            live |= more
        return live

    def merged(self, block: list[int], useful: set[int]) -> Dfa:
        numbers = {block[0]: 0}
        moves: list[dict[str, int]] = []
        accepting = set()
        queue = deque([0])
        while queue:        # breadth first, so equal languages get equal tables
            state = queue.popleft()
            if state in self.accepting:
                accepting.add(len(moves))
            row = {}
            for char, target in sorted(self.moves[state].items()):
                if target in useful:
                    if block[target] not in numbers:
                        numbers[block[target]] = len(numbers)
                        queue.append(target)
                    row[char] = numbers[block[target]]
            moves.append(row)
        return Dfa(moves, accepting)

    def longest(self, text: str, start: int = 0) -> int | None:
        """End of the longest match beginning at start, or None."""
        state, best = 0, start if 0 in self.accepting else None
        for position in range(start, len(text)):
            following = self.moves[state].get(text[position])
            if following is None:
                break
            state = following
            if state in self.accepting:
                best = position + 1
        return best

    def strings(self) -> Iterator[str]:
        queue = deque([("", 0)])
        while queue:
            text, state = queue.popleft()
            if state in self.accepting:
                yield text
            queue.extend((text + char, target) for char, target in self.moves[state].items())


def describe(chars: list[str]) -> str:
    """Write a sorted set of characters compactly, as in a-z or 'other'."""
    if len(chars) == len(ALPHABET):
        return "any"
    if len(chars) > len(ALPHABET) // 2 + 20:
        return "not " + describe(sorted(ALPHABET - set(chars)))
    runs: list[str] = []
    for char in chars:
        if runs and ord(runs[-1][-1]) + 1 == ord(char):
            runs[-1] += char
        else:
            runs.append(char)
    pieces = [run if len(run) < 4 else f"{run[0]}-{run[-1]}" for run in runs]
    return "".join(pieces).replace(" ", "\u2423")


class Lab:
    def __init__(self) -> None:
        self.automata: dict[str, Dfa] = {}

    def get(self, name: str) -> Dfa:
        if name not in self.automata:
            raise PatternError(f"no pattern called '{name}'")
        return self.automata[name]

    def let(self, rest: str) -> Iterator[str]:
        name, equals, pattern = rest.partition(" = ")
        if not equals or not name.isidentifier():
            raise PatternError("usage: let NAME = PATTERN")
        nfa = Nfa(PatternParser(pattern).parse())
        dfa = Dfa.from_nfa(nfa)
        self.automata[name] = small = dfa.minimal()
        yield f"{len(nfa.moves)} NFA states, {len(dfa.moves)} DFA states, {len(small.moves)} minimal"

    def show(self, rest: str) -> Iterator[str]:
        dfa = self.get(rest)
        for state, row in enumerate(dfa.moves):
            by_target: dict[int, list[str]] = {}
            for char, target in row.items():
                by_target.setdefault(target, []).append(char)
            edges = ", ".join(f"{describe(cs)} -> {t}" for t, cs in sorted(by_target.items()))
            yield f"{'*' if state in dfa.accepting else ' '}{state}: {edges or '(no moves)'}"

    def match(self, rest: str) -> Iterator[str]:
        name, _, text = rest.partition(" ")
        yield "yes" if self.get(name).longest(text) == len(text) else "no"

    def find(self, rest: str) -> Iterator[str]:
        name, _, text = rest.partition(" ")
        dfa, position, count = self.get(name), 0, 0
        while position < len(text):
            end = dfa.longest(text, position)
            if end is None or end == position:      # empty matches are not listed
                position += 1
                continue
            yield f"{position}-{end}: {text[position:end]!r}"
            position, count = end, count + 1
        if not count:
            yield "nothing found"

    def list(self, rest: str) -> Iterator[str]:
        name, _, count = rest.partition(" ")
        if not count.isdecimal() or int(count) > 1000:
            raise PatternError("usage: list NAME N, with N up to 1000")
        found = [text for text, _ in zip(self.get(name).strings(), range(int(count)))]
        yield " ".join(map(repr, found)) or "no strings at all"

    def same(self, rest: str) -> Iterator[str]:
        first, _, second = rest.partition(" ")
        yield "same" if self.get(first) == self.get(second) else "different"


def main() -> None:
    lab = Lab()
    commands: dict[str, Callable[[str], Iterator[str]]] = {
        "let": lab.let, "show": lab.show, "match": lab.match,
        "find": lab.find, "list": lab.list, "same": lab.same,
    }
    for line in sys.stdin.read().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        print("> " + line)
        word, _, rest = line.partition(" ")
        try:
            if word not in commands:
                raise PatternError(f"unknown command '{word}'")
            for answer in commands[word](rest):
                print("  " + answer)
        except PatternError as error:
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
