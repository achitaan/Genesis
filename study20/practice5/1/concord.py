"""Build a searchable index of short documents.

Input lines:
    @doc ID TITLE          start a document; the following lines are its text
    ?QUERY                 search: words, "exact phrases", -excluded, prefix*, a|b
    @kwic WORD [WIDTH]     every occurrence of a word in context
    @top [N]               the most frequent words
    @similar ID            other documents ranked by shared vocabulary
    @stats                 figures for each document
"""

import math
import re
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

WORD = re.compile(r"[^\W_]+(?:['-][^\W_]+)*")
QUERY_PART = re.compile(r'(-?)(?:"([^"]*)"|(\S+))')
STOP_WORDS = frozenset(
    "a an and are as at be but by for from had has have he her his in is it its not of on or "
    "she that the their they this to was were will with".split()
)


@dataclass
class Document:
    id: str
    title: str
    words: list[str] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)
    text: str = ""
    sentence_ends: int = 0

    def append(self, line: str) -> Iterator[tuple[int, str]]:
        """Add a line of text, yielding (position, word) for each new word."""
        offset = len(self.text) + 1 if self.text else 0
        self.text = f"{self.text} {line}" if self.text else line
        self.sentence_ends += len(re.findall(r"[.!?](?=\s|$)", line))
        for match in WORD.finditer(line):
            word = match[0].lower()
            yield len(self.words), word
            self.words.append(word)
            self.spans.append((offset + match.start(), offset + match.end()))

    def context(self, position: int, width: int) -> str:
        """The word at a position centred between `width` characters on each side."""
        start, end = self.spans[position]
        before = self.text[max(0, start - width):start]
        after = self.text[end:end + width]
        return f"{before:>{width}}[{self.text[start:end]}]{after}".rstrip()


@dataclass(frozen=True)
class Clause:
    """One part of a query: a phrase, or alternatives that may be prefixes."""

    alternatives: tuple[tuple[str, ...], ...]
    excluded: bool


class RequestError(Exception):
    """A problem with a request, to be shown to the user."""


class Index:
    def __init__(self):
        self.documents: dict[str, Document] = {}
        self.postings: defaultdict[str, dict[str, list[int]]] = defaultdict(dict)
        self._vocabulary: list[str] | None = None

    def add_document(self, id: str, title: str) -> Document:
        if id in self.documents:
            raise RequestError(f"document '{id}' already exists")
        document = self.documents[id] = Document(id, title)
        return document

    def add_text(self, document: Document, line: str) -> None:
        for position, word in document.append(line):
            self.postings[word].setdefault(document.id, []).append(position)
        self._vocabulary = None

    def document(self, id: str) -> Document:
        if id not in self.documents:
            raise RequestError(f"no document '{id}'")
        return self.documents[id]

    def expand(self, term: str) -> list[str]:
        """The indexed words matching a term, which may end in '*'."""
        if not term.endswith("*"):
            return [term] if term in self.postings else []
        if self._vocabulary is None:
            self._vocabulary = sorted(self.postings)
        prefix = term[:-1]
        matches = []
        for word in self._vocabulary[bisect_left(self._vocabulary, prefix):]:
            if not word.startswith(prefix):
                break
            matches.append(word)
        return matches

    def phrase_hits(self, phrase: tuple[str, ...]) -> Counter[str]:
        """How often a phrase occurs in each document."""
        if len(phrase) == 1:
            hits: Counter[str] = Counter()
            for word in self.expand(phrase[0]):
                hits.update({id: len(found) for id, found in self.postings[word].items()})
            return hits
        if any(word not in self.postings for word in phrase):
            return Counter()
        hits = Counter()
        for id, starts in self.postings[phrase[0]].items():
            words = self.documents[id].words
            hits[id] = sum(tuple(words[p:p + len(phrase)]) == phrase for p in starts)
        return +hits

    def search(self, clauses: list[Clause]) -> list[tuple[float, Document]]:
        """Documents matching every clause, best first.

        Each clause adds its frequency in the document times its rarity.
        """
        candidates = set(self.documents)
        scores: Counter[str] = Counter()
        for clause in clauses:
            hits: Counter[str] = Counter()
            for phrase in clause.alternatives:
                hits += self.phrase_hits(phrase)
            if clause.excluded:
                candidates -= hits.keys()
                continue
            candidates &= hits.keys()
            if hits:
                rarity = math.log(1 + len(self.documents) / len(hits))
                for id, times in hits.items():
                    scores[id] += rarity * times / len(self.documents[id].words)
        ranked = sorted(candidates, key=lambda id: (-scores[id], id))
        return [(100 * scores[id], self.documents[id]) for id in ranked]

    def similar(self, target: Document) -> list[tuple[float, Document]]:
        vectors = {
            id: Counter(word for word in document.words if word not in STOP_WORDS)
            for id, document in self.documents.items()
        }
        own = vectors.pop(target.id)
        scored = [(cosine(own, other), self.documents[id]) for id, other in vectors.items()]
        return sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1].id))


def cosine(left: Counter[str], right: Counter[str]) -> float:
    shared = sum(left[word] * right[word] for word in left.keys() & right.keys())
    if not shared:
        return 0.0
    return shared / math.sqrt(squared_length(left) * squared_length(right))


def squared_length(counts: Counter[str]) -> int:
    return sum(count * count for count in counts.values())


def parse_query(text: str) -> list[Clause]:
    if text.count('"') % 2:
        raise RequestError("a quote is never closed")
    clauses = []
    for minus, quoted, plain in QUERY_PART.findall(text):
        if plain:
            alternatives = tuple((term.lower(),) for term in plain.split("|"))
            for (term,) in alternatives:
                if not WORD.fullmatch(term.removesuffix("*")):
                    raise RequestError(f"bad search term '{term}'")
        else:
            alternatives = (tuple(word.lower() for word in WORD.findall(quoted)),)
            if not alternatives[0]:
                raise RequestError("a phrase is empty")
        clauses.append(Clause(alternatives, bool(minus)))
    if all(clause.excluded for clause in clauses):
        raise RequestError("a query needs at least one word to look for")
    return clauses


def number(text: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        raise RequestError(f"'{text}' is not a number from {low} to {high}")
    return int(text)


class Shell:
    def __init__(self):
        self.index = Index()
        self.current: Document | None = None

    def handle(self, line: str) -> None:
        if line.startswith("?"):
            self.search(line[1:].strip())
        elif line.startswith("@"):
            self.command(line[1:].split())
        elif self.current is None:
            raise RequestError("text outside a document")
        else:
            self.index.add_text(self.current, line)

    def command(self, words: list[str]) -> None:
        match words:
            case ["doc", id, *title] if title:
                self.current = None
                self.current = self.index.add_document(id, " ".join(title))
            case ["doc", *_]:
                self.current = None
                raise RequestError("a document needs an id and a title")
            case ["kwic", word]:
                self.kwic(word, 24)
            case ["kwic", word, width]:
                self.kwic(word, number(width, 5, 60))
            case ["top"]:
                self.top(5)
            case ["top", limit]:
                self.top(number(limit, 1, 100))
            case ["similar", id]:
                document = self.index.document(id)
                print(f"similar to {id}")
                self.print_ranking(self.index.similar(document), "{:.2f}")
            case ["stats"]:
                self.stats()
            case _:
                raise RequestError(f"bad command '@{' '.join(words)}'")

    def search(self, query: str) -> None:
        clauses = parse_query(query)
        print(f"search {query}")
        self.print_ranking(self.index.search(clauses), "{:.1f}")

    @staticmethod
    def print_ranking(ranking: list[tuple[float, Document]], style: str) -> None:
        for score, document in ranking:
            print(f"  {style.format(score):>5}  {document.id}: {document.title}")
        if not ranking:
            print("  nothing found")

    def kwic(self, word: str, width: int) -> None:
        postings = self.index.postings.get(word.lower(), {})
        print(f"kwic {word}: {sum(map(len, postings.values()))} found")
        margin = max(map(len, postings), default=0)
        for id, positions in postings.items():
            for position in positions:
                print(f"  {id:<{margin}} {self.index.documents[id].context(position, width)}")

    def top(self, limit: int) -> None:
        totals = {
            word: sum(map(len, places.values()))
            for word, places in self.index.postings.items()
            if word not in STOP_WORDS
        }
        print(f"top {limit}")
        for word in sorted(totals, key=lambda word: (-totals[word], word))[:limit]:
            print(f"  {totals[word]:>3} {word} (in {len(self.index.postings[word])})")

    def stats(self) -> None:
        print(f"{'document':<10}{'words':>7}{'unique':>8}{'sentences':>11}{'avg word':>10}")
        for document in self.index.documents.values():
            total = len(document.words)
            average = sum(map(len, document.words)) / total if total else 0
            print(
                f"{document.id:<10}{total:>7}{len(set(document.words)):>8}"
                f"{document.sentence_ends:>11}{average:>10.1f}"
            )


def main() -> None:
    shell = Shell()
    for line_number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line:
            continue
        try:
            shell.handle(line)
        except RequestError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
