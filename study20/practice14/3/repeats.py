"""Find repeated passages in a collection of documents with a suffix array.

Input:
    =option NAME VALUE      min_words, top, or ignore_case (yes/no)
    =stopphrase some words  repeats made only of this phrase are not reported
    =doc TITLE              starts a document; following lines are its text

The report lists maximal repeated word sequences, how much of each document is
covered by them, and which pairs of documents share the most.
"""

import re
import sys
from dataclasses import dataclass, field
from itertools import combinations

WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")


@dataclass
class Options:
    min_words: int = 4
    top: int = 10
    ignore_case: bool = True


@dataclass
class Document:
    title: str
    words: list = field(default_factory=list)      # as written
    lines: list = field(default_factory=list)      # source line of each word


@dataclass
class Corpus:
    options: Options = field(default_factory=Options)
    documents: list = field(default_factory=list)
    stopphrases: list = field(default_factory=list)
    problems: list = field(default_factory=list)


@dataclass(frozen=True)
class Repeat:
    length: int
    positions: tuple   # sorted start offsets in the token stream


def set_option(options, name, value):
    if name in ("min_words", "top"):
        if not value.isdecimal() or int(value) < 1:
            raise ValueError(f"{name} needs a positive whole number")
        setattr(options, name, int(value))
    elif name == "ignore_case":
        if value not in ("yes", "no"):
            raise ValueError("ignore_case must be yes or no")
        options.ignore_case = value == "yes"
    else:
        raise ValueError(f"unknown option {name!r}")


def read_corpus(text):
    corpus = Corpus()
    current = None
    titles = set()
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("="):
            found = WORD.findall(line)
            if current is None:
                if found:
                    corpus.problems.append(f"line {number}: text before first =doc ignored")
                continue
            current.words += found
            current.lines += [number] * len(found)
            continue
        command, _, rest = line[1:].partition(" ")
        rest = rest.strip()
        try:
            if command == "doc":
                if not rest:
                    raise ValueError("=doc needs a title")
                if rest in titles:
                    raise ValueError(f"duplicate title {rest!r}; text appended")
                titles.add(rest)
                current = Document(rest)
                corpus.documents.append(current)
            elif command == "option":
                name, _, value = rest.partition(" ")
                set_option(corpus.options, name, value.strip())
            elif command == "stopphrase":
                if not WORD.search(rest):
                    raise ValueError("=stopphrase needs words")
                corpus.stopphrases.append(WORD.findall(rest))
            else:
                raise ValueError(f"unknown command ={command}")
        except ValueError as error:
            corpus.problems.append(f"line {number}: {error}")
            if command == "doc":
                current = next((d for d in corpus.documents if d.title == rest), current)
    return corpus


class Index:
    """All documents as one stream of word ids, plus its suffix and LCP arrays."""

    def __init__(self, corpus):
        self.fold = str.casefold if corpus.options.ignore_case else str
        vocabulary = {}
        self.tokens = []
        self.owner = []      # document number for each token, None for separators
        self.starts = []
        for number, doc in enumerate(corpus.documents):
            self.starts.append(len(self.tokens))
            for word in doc.words:
                key = self.fold(word)
                self.tokens.append(vocabulary.setdefault(key, len(vocabulary)))
                self.owner.append(number)
            # A unique negative id stops matches running across documents.
            self.tokens.append(-1 - number)
            self.owner.append(None)
        self.suffixes = suffix_array(self.tokens)
        self.lcp = lcp_array(self.tokens, self.suffixes)

    def maximal_repeats(self, min_words):
        """Repeats that cannot be extended left or right without losing a copy."""
        found = []
        # Stack of (depth, first suffix index) for the open LCP intervals.
        stack = [(0, 0)]
        for i in range(1, len(self.suffixes) + 1):
            depth = self.lcp[i] if i < len(self.suffixes) else 0
            left = i - 1
            while depth < stack[-1][0]:
                length, left = stack.pop()
                if length >= min_words:
                    positions = sorted(self.suffixes[left:i])
                    if self.left_diverse(positions):
                        found.append(Repeat(length, tuple(positions)))
            if depth > stack[-1][0]:
                stack.append((depth, left))
        return found

    def left_diverse(self, positions):
        preceding = {self.tokens[p - 1] if p else None for p in positions}
        return len(preceding) > 1 or None in preceding


def suffix_array(tokens):
    """Prefix doubling: sort by the first 1, 2, 4, ... tokens of each suffix."""
    size = len(tokens)
    order = list(range(size))
    rank = list(tokens)
    span = 1
    while size > 1:
        def key(i):
            return rank[i], rank[i + span] if i + span < size else -10**9

        order.sort(key=key)
        fresh = [0] * size
        for previous, current in zip(order, order[1:]):
            fresh[current] = fresh[previous] + (key(previous) != key(current))
        rank = fresh
        if rank[order[-1]] == size - 1:
            break
        span *= 2
    return order


def lcp_array(tokens, suffixes):
    """Kasai's algorithm: lcp[i] is the common prefix of suffixes i-1 and i."""
    position = [0] * len(tokens)
    for i, start in enumerate(suffixes):
        position[start] = i
    lcp = [0] * len(tokens)
    height = 0
    for start, place in enumerate(position):
        if place == 0:
            height = 0
            continue
        other = suffixes[place - 1]
        limit = len(tokens) - max(start, other)
        while height < limit and tokens[start + height] == tokens[other + height]:
            height += 1
        lcp[place] = height
        height = max(0, height - 1)
    return lcp


def is_stock_phrase(words, stopphrases):
    """True when the words are just a stop phrase repeated or cut short."""
    for phrase in stopphrases:
        if all(word == phrase[i % len(phrase)] for i, word in enumerate(words)):
            return True
    return False


def select_repeats(corpus, index):
    stop = [[index.fold(w) for w in phrase] for phrase in corpus.stopphrases]
    chosen = []
    for repeat in index.maximal_repeats(corpus.options.min_words):
        words = [index.fold(w) for w in passage(corpus, index, repeat.positions[0], repeat.length)]
        if not is_stock_phrase(words, stop):
            chosen.append(repeat)
    chosen.sort(key=lambda r: (-r.length * (len(r.positions) - 1), -r.length, r.positions))
    return chosen


def passage(corpus, index, position, length):
    number = index.owner[position]
    offset = position - index.starts[number]
    return corpus.documents[number].words[offset : offset + length]


def locate(corpus, index, position):
    number = index.owner[position]
    doc = corpus.documents[number]
    return f"{doc.title}:{doc.lines[position - index.starts[number]]}"


def coverage(index, repeats):
    """Token positions that belong to at least one reported repeat."""
    covered = set()
    for repeat in repeats:
        for start in repeat.positions:
            covered.update(range(start, start + repeat.length))
    return covered


def shared_words(index, repeats):
    """For each document pair, how many words of the first also occur in the second."""
    shared = {}
    for repeat in repeats:
        by_doc = {}
        for start in repeat.positions:
            by_doc.setdefault(index.owner[start], []).append(start)
        for a, b in combinations(sorted(by_doc), 2):
            spots = shared.setdefault((a, b), set())
            for start in by_doc[a]:
                spots.update(range(start, start + repeat.length))
    return {pair: len(spots) for pair, spots in shared.items()}


def report(corpus):
    yield from (f"problem: {p}" for p in corpus.problems)
    if not corpus.documents:
        yield "no documents"
        return
    index = Index(corpus)
    repeats = select_repeats(corpus, index)
    total = sum(len(d.words) for d in corpus.documents)
    yield f"{len(corpus.documents)} documents, {total} words, {len(repeats)} repeated passages"

    for rank, repeat in enumerate(repeats[: corpus.options.top], 1):
        text = " ".join(passage(corpus, index, repeat.positions[0], repeat.length))
        yield ""
        yield f"{rank}. {repeat.length} words x {len(repeat.positions)}"
        yield f'   "{text}"'
        yield "   at " + ", ".join(locate(corpus, index, p) for p in repeat.positions)

    covered = coverage(index, repeats)
    yield ""
    yield "Coverage"
    for number, doc in enumerate(corpus.documents):
        if not doc.words:
            yield f"  {doc.title}: empty"
            continue
        hits = sum(index.owner[p] == number for p in covered)
        share = hits / len(doc.words)
        yield f"  {doc.title:<14}{share:>6.1%} {'#' * round(share * 30)}"

    pairs = shared_words(index, repeats)
    yield ""
    yield "Closest pairs"
    ranked = sorted(pairs.items(), key=lambda item: (-item[1], item[0]))[:5]
    for (a, b), count in ranked:
        yield (f"  {corpus.documents[a].title} ~ {corpus.documents[b].title}: "
               f"{count} shared words")
    if not ranked:
        yield "  none"


def main():
    print("\n".join(report(read_corpus(sys.stdin.read()))))


if __name__ == "__main__":
    main()
