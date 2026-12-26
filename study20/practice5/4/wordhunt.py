#!/usr/bin/env python3
"""Word puzzle assistant working from a word list given on standard input.

Lines of the form "+word word ..." add to the dictionary. Queries:

    anagram LETTERS         single words using exactly these letters
    phrase LETTERS          two or three word anagrams
    build RACK              best scoring words from tiles ('?' is a blank)
    pattern P               '.' is one letter, '*' any run of letters
    ladder FROM TO          change one letter at a time
    caesar TEXT...          find the shift that yields the most known words
    boggle ROW ROW ...      words traceable through a letter grid
    forget WORD
"""

import sys
from collections import Counter, deque
from functools import cache
from string import ascii_lowercase

TILE_SCORES = {
    letter: score
    for score, group in [
        (1, "aeilnorstu"), (2, "dg"), (3, "bcmp"), (4, "fhvwy"),
        (5, "k"), (8, "jx"), (10, "qz"),
    ]
    for letter in group
}

END = "$"


class Lexicon:
    def __init__(self):
        self.words = set()
        self.trie = {}

    def add(self, word):
        self.words.add(word)
        node = self.trie
        for letter in word:
            node = node.setdefault(letter, {})
        node[END] = True

    def remove(self, word):
        self.words.remove(word)
        path = [self.trie]
        for letter in word:
            path.append(path[-1][letter])
        del path[-1][END]
        # Prune branches that no longer lead anywhere.
        for parent, letter in zip(reversed(path[:-1]), reversed(word)):
            if parent[letter]:
                break
            del parent[letter]


def signature(word):
    return "".join(sorted(word))


def anagrams(lexicon, letters):
    wanted = signature(letters)
    return sorted(w for w in lexicon.words if signature(w) == wanted and w != letters)


def phrases(lexicon, letters, max_words=3):
    """Yield tuples of words, in alphabetical order, that use every letter."""
    counts = {w: Counter(w) for w in lexicon.words if len(w) > 1}
    candidates = sorted(w for w, c in counts.items() if c <= Counter(letters))

    def extend(remaining, start, chosen):
        if not remaining:
            if len(chosen) > 1:
                yield tuple(chosen)
            return
        if len(chosen) == max_words:
            return
        for index in range(start, len(candidates)):
            word = candidates[index]
            if counts[word] <= remaining:
                yield from extend(remaining - counts[word], index, chosen + [word])

    yield from extend(Counter(letters), 0, [])


def from_rack(node, rack, prefix="", score=0):
    """Walk the trie, spending tiles from the rack as we go."""
    if END in node:
        yield prefix, score
    for letter, child in node.items():
        if letter == END:
            continue
        for tile, value in ((letter, TILE_SCORES[letter]), ("?", 0)):
            if rack[tile] > 0:
                rack[tile] -= 1
                yield from from_rack(child, rack, prefix + letter, score + value)
                rack[tile] += 1
                break


def matches(pattern, word):
    @cache
    def go(i, j):
        if i == len(pattern):
            return j == len(word)
        if pattern[i] == "*":
            return go(i + 1, j) or (j < len(word) and go(i, j + 1))
        return j < len(word) and pattern[i] in (".", word[j]) and go(i + 1, j + 1)

    return go(0, 0)


def neighbours(word, words):
    for index in range(len(word)):
        for letter in ascii_lowercase:
            candidate = word[:index] + letter + word[index + 1:]
            if candidate != word and candidate in words:
                yield candidate


def ladder(words, start, goal):
    previous = {start: None}
    queue = deque([start])
    while queue:
        word = queue.popleft()
        if word == goal:
            path = []
            while word is not None:
                path.append(word)
                word = previous[word]
            return path[::-1]
        for step in neighbours(word, words):
            if step not in previous:
                previous[step] = word
                queue.append(step)
    return None


def shift_text(text, amount):
    table = str.maketrans(
        ascii_lowercase, ascii_lowercase[amount:] + ascii_lowercase[:amount]
    )
    return text.translate(table)


def crack_caesar(lexicon, text):
    def known(shift):
        return sum(w.strip(".,!?") in lexicon.words for w in shift_text(text, shift).split())

    best = max(range(26), key=known)
    return best, known(best), shift_text(text, best)


def boggle(lexicon, grid):
    height, width = len(grid), len(grid[0])
    found = set()

    def visit(row, col, node, prefix, used):
        letter = grid[row][col]
        if letter not in node:
            return
        node, prefix = node[letter], prefix + letter
        if END in node and len(prefix) >= 3:
            found.add(prefix)
        used.add((row, col))
        for r in range(max(0, row - 1), min(height, row + 2)):
            for c in range(max(0, col - 1), min(width, col + 2)):
                if (r, c) not in used:
                    visit(r, c, node, prefix, used)
        used.remove((row, col))

    for row in range(height):
        for col in range(width):
            visit(row, col, lexicon.trie, "", set())
    return sorted(found, key=lambda w: (-len(w), w))


def require_letters(text, extra=""):
    text = text.lower()
    if not text or any(ch not in ascii_lowercase + extra for ch in text):
        raise ValueError(f"{text!r} should contain only letters {extra}".rstrip())
    return text


def listing(items, limit=12):
    if not items:
        return "(none)"
    shown = ", ".join(items[:limit])
    hidden = len(items) - limit
    return f"{shown} (+{hidden} more)" if hidden > 0 else shown


def answer(lexicon, command, args):
    if command == "caesar":
        if not args:
            raise ValueError("caesar needs some text")
        shift, hits, plain = crack_caesar(lexicon, " ".join(args).lower())
        if not hits:
            return "caesar: no shift produces a known word"
        return f"caesar: shift {shift} gives '{plain}' ({hits} known)"

    if command == "boggle":
        if not args:
            raise ValueError("boggle needs at least one row")
        grid = [require_letters(row) for row in args]
        if len({len(row) for row in grid}) > 1:
            raise ValueError("boggle rows differ in length")
        return f"boggle: {listing(boggle(lexicon, grid))}"

    if command == "ladder":
        if len(args) != 2:
            raise ValueError("ladder needs two words")
        start, goal = map(require_letters, args)
        if len(start) != len(goal):
            raise ValueError("ladder words must be the same length")
        for word in (start, goal):
            if word not in lexicon.words:
                raise ValueError(f"{word!r} is not in the dictionary")
        path = ladder(lexicon.words, start, goal)
        return " > ".join(path) if path else f"no ladder from {start} to {goal}"

    if len(args) != 1:
        raise ValueError(f"{command} takes exactly one argument")

    match command:
        case "anagram":
            letters = require_letters(args[0])
            return f"anagrams of {letters}: {listing(anagrams(lexicon, letters))}"
        case "phrase":
            letters = require_letters(args[0])
            if len(letters) > 15:
                raise ValueError("phrase is limited to 15 letters")
            found = [" ".join(p) for p in phrases(lexicon, letters)]
            return f"phrases from {letters}: {listing(found, 8)}"
        case "build":
            rack = require_letters(args[0], "?")
            if len(rack) > 10:
                raise ValueError("a rack holds at most 10 tiles")
            best = {}
            for word, score in from_rack(lexicon.trie, Counter(rack)):
                best[word] = max(score, best.get(word, 0))
            ranked = sorted(best.items(), key=lambda item: (-item[1], item[0]))
            return f"from {rack}: {listing([f'{w}={s}' for w, s in ranked], 8)}"
        case "pattern":
            pattern = require_letters(args[0], ".*")
            found = sorted(w for w in lexicon.words if matches(pattern, w))
            return f"{pattern}: {listing(found)}"
        case "forget":
            word = require_letters(args[0])
            if word not in lexicon.words:
                raise ValueError(f"{word!r} is not in the dictionary")
            lexicon.remove(word)
            return f"forgot {word}"
    raise ValueError(f"unknown query {command!r}")


def main():
    lexicon = Lexicon()
    for number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("+"):
                for word in line[1:].split():
                    lexicon.add(require_letters(word))
            else:
                command, *args = line.split()
                print(answer(lexicon, command, args))
        except ValueError as error:
            print(f"line {number}: {error}")
    print(f"dictionary holds {len(lexicon.words)} words")


if __name__ == "__main__":
    main()
