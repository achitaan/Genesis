"""quarry: boolean search over documents, with a visible query planner.

Commands on standard input:

    doc ID [key=value ...] : text       add a document
    find QUERY                          run a query and list the hits
    explain QUERY                       show the chosen plan with costs

Query syntax, loosest binding first:

    a OR b      a AND b  (or just  a b)      NOT a      ( ... )
    "exact phrase"    prefix*    key:value

A query is parsed to a syntax tree, rewritten (NOT is pushed inwards, nested
operators are flattened, contradictions removed) and then turned into a tree
of plan operators.  Each operator estimates its cost from index statistics
and yields document numbers in increasing order.
"""

import heapq
import math
import re
import sys
from abc import ABC, abstractmethod
from array import array
from bisect import bisect_left, insort
from collections import defaultdict
from functools import cached_property
from itertools import groupby

MAX_NESTING = 40


class QueryError(Exception):
    pass


class Index:
    """Positional inverted index; postings are ordered by document number."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.texts: list[str] = []
        self.postings: defaultdict[str, dict[int, array]] = defaultdict(dict)
        self.vocabulary: list[str] = []

    def __len__(self) -> int:
        return len(self.names)

    def add(self, name: str, fields: dict[str, str], text: str) -> None:
        if name in self.names:
            raise QueryError(f"document {name} already exists")
        number = len(self.names)
        self.names.append(name)
        self.texts.append(text)
        for position, word in enumerate(tokenize(text)):
            self._post(word, number, position)
        for key, value in fields.items():
            self._post(f"{key}:{value}".lower(), number, 0)

    def _post(self, term: str, number: int, position: int) -> None:
        if term not in self.postings:
            insort(self.vocabulary, term)
        self.postings[term].setdefault(number, array("L")).append(position)

    def lookup(self, term: str) -> dict[int, array]:
        return self.postings.get(term, {})

    def expand(self, prefix: str) -> list[str]:
        start = bisect_left(self.vocabulary, prefix)
        stop = bisect_left(self.vocabulary, prefix + "\U0010ffff")
        return [term for term in self.vocabulary[start:stop] if ":" not in term]


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


# Syntax trees are plain tuples: ("term", t), ("prefix", p), ("phrase", w1, ...),
# ("not", x), ("and", x, ...), ("or", x, ...), and the constant ("nothing",).
type Node = tuple
NOTHING: Node = ("nothing",)


class QueryParser:
    TOKENS = re.compile(r'\s*(?:"([^"]*)"|([()])|([\w]+:[\w-]+|\w+\*?)|(\S))')

    def __init__(self, text: str) -> None:
        self.tokens: list[tuple[str, str]] = []
        for phrase, paren, word, bad in self.TOKENS.findall(text):
            if bad:
                raise QueryError("unbalanced quote" if bad == '"' else f"unexpected {bad!r}")
            if paren:
                self.tokens.append((paren, paren))
            elif word in ("AND", "OR", "NOT"):
                self.tokens.append((word, word))
            else:
                self.tokens.append(("word", word) if word else ("phrase", phrase))
        self.tokens.reverse()
        self.nesting = 0

    def peek(self) -> str:
        return self.tokens[-1][0] if self.tokens else "end"

    def parse(self) -> Node:
        node = self.disjunction()
        if self.tokens:
            raise QueryError(f"unexpected {self.tokens[-1][1]!r}")
        return node

    def disjunction(self) -> Node:
        parts = [self.conjunction()]
        while self.peek() == "OR":
            self.tokens.pop()
            parts.append(self.conjunction())
        return parts[0] if len(parts) == 1 else ("or", *parts)

    def conjunction(self) -> Node:
        parts = [self.unary()]
        while self.peek() not in ("OR", ")", "end"):
            if self.peek() == "AND":
                self.tokens.pop()
            parts.append(self.unary())
        return parts[0] if len(parts) == 1 else ("and", *parts)

    def unary(self) -> Node:
        kind, text = self.tokens.pop() if self.tokens else ("end", "")
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise QueryError("query is nested too deeply")
        try:
            if kind == "NOT":
                return ("not", self.unary())
            if kind == "(":
                node = self.disjunction()
                if self.peek() != ")":
                    raise QueryError("missing ')'")
                self.tokens.pop()
                return node
        finally:
            self.nesting -= 1
        if kind == "word":
            return ("prefix", text[:-1].lower()) if text.endswith("*") else ("term", text.lower())
        if kind == "phrase":
            words = tokenize(text)
            if not words:
                raise QueryError("empty phrase")
            return ("phrase", *words) if len(words) > 1 else ("term", words[0])
        raise QueryError("query ends too soon" if kind == "end" else f"unexpected {text!r}")


def rewrite(node: Node, negated: bool = False) -> Node:
    """Normalise a tree so that NOT only appears directly above leaves."""
    kind, *children = node
    if kind == "not":
        return rewrite(children[0], not negated)
    if kind not in ("and", "or"):
        return ("not", node) if negated else node
    if negated:
        kind = "or" if kind == "and" else "and"
    flat: list[Node] = []
    for child in children:
        child = rewrite(child, negated)
        flat.extend(child[1:] if child[0] == kind else [child])
    unique = list(dict.fromkeys(flat))
    if kind == "or":
        unique = [child for child in unique if child != NOTHING]
    elif NOTHING in unique or any(("not", child) in unique for child in unique):
        return NOTHING
    if not unique:
        return NOTHING
    return unique[0] if len(unique) == 1 else (kind, *unique)


class Plan(ABC):
    """A physical operator: estimated rows and cost, children, and results."""

    children: tuple["Plan", ...] = ()

    def __init__(self, index: Index) -> None:
        self.index = index

    @property
    @abstractmethod
    def rows(self) -> float: ...

    @property
    @abstractmethod
    def cost(self) -> float: ...

    @abstractmethod
    def label(self) -> str: ...

    @abstractmethod
    def __iter__(self): ...

    def accepts(self, number: int) -> bool:
        """Test one document without scanning; leaves override this."""
        return number in self.members

    @cached_property
    def members(self) -> frozenset[int]:
        return frozenset(self)

    def describe(self, indent: str = "") -> list[str]:
        lines = [f"{indent}{self.label()}  rows~{self.rows:.1f} cost~{self.cost:.1f}"]
        for child in self.children:
            lines += child.describe(indent + "  ")
        return lines


class TermScan(Plan):
    def __init__(self, index: Index, term: str) -> None:
        super().__init__(index)
        self.term = term
        self.found = index.lookup(term)

    rows = property(lambda self: len(self.found))
    cost = property(lambda self: 1 + len(self.found))

    def label(self) -> str:
        return f"scan {self.term}"

    def __iter__(self):
        return iter(self.found)

    def accepts(self, number: int) -> bool:
        return number in self.found


class FullScan(Plan):
    rows = property(lambda self: len(self.index))
    cost = property(lambda self: 2 * len(self.index))

    def label(self) -> str:
        return "all documents"

    def __iter__(self):
        return iter(range(len(self.index)))


class Empty(Plan):
    rows = cost = 0

    def label(self) -> str:
        return "nothing"

    def __iter__(self):
        return iter(())


class Union(Plan):
    """Merge sorted inputs, dropping repeats."""

    def __init__(self, index: Index, children: list[Plan], note: str = "") -> None:
        super().__init__(index)
        self.children = tuple(children)
        self.note = note

    @property
    def rows(self) -> float:
        missing = math.prod(1 - c.rows / max(len(self.index), 1) for c in self.children)
        return len(self.index) * (1 - missing)

    @property
    def cost(self) -> float:
        merge = sum(c.rows for c in self.children) * math.log2(len(self.children) + 1)
        return sum(c.cost for c in self.children) + merge

    def label(self) -> str:
        return f"union{self.note}"

    def __iter__(self):
        return (number for number, _ in groupby(heapq.merge(*self.children)))


class Filter(Plan):
    """Walk the driver and probe the other inputs, wanted or unwanted."""

    def __init__(self, driver: Plan, wanted: list[Plan], unwanted: list[Plan]) -> None:
        super().__init__(driver.index)
        self.children = (driver, *wanted, *unwanted)
        self.driver, self.wanted, self.unwanted = driver, wanted, unwanted

    @property
    def rows(self) -> float:
        total = max(len(self.index), 1)
        keep = math.prod(p.rows / total for p in self.wanted)
        return self.driver.rows * keep * math.prod(1 - p.rows / total for p in self.unwanted)

    @property
    def cost(self) -> float:
        probes = self.wanted + self.unwanted
        # Probing a term is a hash lookup; anything else is materialised.
        setup = sum(p.cost for p in probes if not isinstance(p, TermScan))
        return self.driver.cost + setup + self.driver.rows * len(probes)

    def label(self) -> str:
        return f"filter (1 driver, {len(self.wanted)} required, {len(self.unwanted)} excluded)"

    def __iter__(self):
        for number in self.driver:
            if all(p.accepts(number) for p in self.wanted) and not any(
                p.accepts(number) for p in self.unwanted
            ):
                yield number


class Phrase(Plan):
    """Check word positions in documents that contain every word."""

    def __init__(self, index: Index, words: list[str]) -> None:
        super().__init__(index)
        self.words = words
        self.children = (conjoin([TermScan(index, word) for word in dict.fromkeys(words)], []),)

    rows = property(lambda self: self.children[0].rows / 2)
    cost = property(lambda self: self.children[0].cost + self.children[0].rows * len(self.words))

    def label(self) -> str:
        return f'phrase "{" ".join(self.words)}"'

    def __iter__(self):
        for number in self.children[0]:
            starts = (
                {position - offset for position in self.index.lookup(word)[number]}
                for offset, word in enumerate(self.words)
            )
            if set.intersection(*starts):
                yield number


def conjoin(wanted: list[Plan], unwanted: list[Plan]) -> Plan:
    """Drive from the input giving fewest rows; probe the most selective next."""
    driver, *rest = sorted(wanted, key=lambda plan: (plan.rows, plan.cost))
    unwanted = sorted(unwanted, key=lambda plan: -plan.rows)
    return Filter(driver, rest, unwanted) if rest or unwanted else driver


def plan(node: Node, index: Index) -> Plan:
    kind, *args = node
    if kind == "term":
        return TermScan(index, args[0])
    if kind == "prefix":
        terms = index.expand(args[0])
        scans = [TermScan(index, term) for term in terms]
        return Union(index, scans, f" of {args[0]}*") if scans else Empty(index)
    if kind == "phrase":
        return Phrase(index, args)
    if kind == "not":
        return conjoin([FullScan(index)], [plan(args[0], index)])
    if kind == "or":
        return Union(index, [plan(child, index) for child in args])
    if kind == "and":
        wanted = [plan(child, index) for child in args if child[0] != "not"]
        unwanted = [plan(child[1], index) for child in args if child[0] == "not"]
        return conjoin(wanted or [FullScan(index)], unwanted)
    return Empty(index)


def show_node(node: Node) -> str:
    kind, *args = node
    if kind in ("and", "or"):
        return "(" + f" {kind.upper()} ".join(map(show_node, args)) + ")"
    formats = {"prefix": "{}*", "phrase": '"{}"', "nothing": "NOTHING"}
    if kind == "not":
        return f"NOT {show_node(args[0])}"
    return formats.get(kind, "{}").format(" ".join(args))


def execute(command: str, rest: str, index: Index) -> list[str]:
    if command == "doc":
        header, colon, text = rest.partition(" : ")
        name, *pairs = header.split() or [""]
        if not colon or not name or not all(re.fullmatch(r"\w+=[\w-]+", p) for p in pairs):
            raise QueryError("usage: doc ID [key=value ...] : text")
        index.add(name, dict(pair.split("=") for pair in pairs), text)
        return []
    if command not in ("find", "explain"):
        raise QueryError(f"unknown command {command!r}")
    tree = rewrite(QueryParser(rest).parse())
    chosen = plan(tree, index)
    if command == "explain":
        return [f"rewritten: {show_node(tree)}", *chosen.describe()]
    hits = [f"{index.names[number]}: {index.texts[number]}" for number in chosen]
    return [f"{len(hits)} of {len(index)} documents", *hits]


def main() -> None:
    index = Index()
    for number, line in enumerate(sys.stdin, start=1):
        command, _, rest = line.strip().partition(" ")
        if not command or command.startswith("#"):
            continue
        if command != "doc":
            print(f"> {line.strip()}")
        try:
            for text in execute(command, rest, index):
                print(f"  {text}")
        except QueryError as error:
            print(f"  error on line {number}: {error}")


if __name__ == "__main__":
    main()
