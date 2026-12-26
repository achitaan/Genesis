# Index a small collection of texts and answer search queries about it.
#
# Input: documents, each started by a line "# TITLE", then a line "?" and one
# query per line. A query may combine
#
#     words (stemmed)      "exact phrases"      pre*         word NEAR/3 word
#     AND  OR  NOT  ( )    and adjacent terms, which mean AND
#
# and results are ranked by tf-idf. Two other commands may stand among the
# queries: "kwic WORD" lists a word in context, "top N" the commonest stems.

import math
import re
import sys
from bisect import bisect_left
from collections import Counter, defaultdict, namedtuple

STOP_WORDS = frozenset("""a an and are as at be but by for from has he in is it its of on or she
    that the their they this to was were will with""".split())
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
QUERY_TOKEN = re.compile(r'\s*(?:"([^"]*)"|(NEAR/\d+)|([()])|([^\s()"]+))')
CONTEXT = 28

Token = namedtuple("Token", "word stem start")
Document = namedtuple("Document", "title text tokens")
Hit = namedtuple("Hit", "documents terms")     # matching documents, stems to rank by


class QueryError(Exception):
    pass


# --- stemming: the plural, -ed/-ing and -y steps of Porter's algorithm ----

def has_vowel(stem):
    return re.search(r"[aeiou]|[^aeiou]y", stem) is not None


def measure(stem):
    """How many vowel-consonant sequences the stem has."""
    shape = re.sub(r"(?<=[^aeiou])y", "i", stem)
    return len(re.findall(r"[aeiou]+[^aeiou]+", shape))


def ends_cvc(stem):
    return re.search(r"[^aeiou][aeiouy][^aeiouwxy]$", stem) is not None


def tidy(stem):
    """Repair a stem after -ed or -ing has been removed."""
    if stem.endswith(("at", "bl", "iz")):
        return stem + "e"
    if re.search(r"([^aeioulsz])\1$", stem):
        return stem[:-1]
    if measure(stem) == 1 and ends_cvc(stem):
        return stem + "e"
    return stem


def stem_of(word):
    word = word.lower().removesuffix("'s").replace("'", "")
    if len(word) <= 2 or not word.isalpha():
        return word
    if word.endswith("sses") or word.endswith("ies"):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if word.endswith("eed"):
        if measure(word[:-3]) > 0:
            word = word[:-1]
    else:
        for ending in ("ed", "ing"):
            if word.endswith(ending) and has_vowel(word[:-len(ending)]):
                word = tidy(word[:-len(ending)])
                break
    if word.endswith("y") and has_vowel(word[:-1]):
        word = word[:-1] + "i"
    for ending, replacement in (("fulness", "ful"), ("ization", "ize"), ("ation", "ate"),
                                ("ement", ""), ("ness", ""), ("li", "")):
        if word.endswith(ending) and measure(word[:-len(ending)]) > 0:
            word = word[:-len(ending)] + replacement
            break
    if word.endswith("e") and (measure(word[:-1]) > 1
                               or measure(word[:-1]) == 1 and not ends_cvc(word[:-1])):
        word = word[:-1]
    return word


# --- the index ------------------------------------------------------------

class Index:
    def __init__(self, documents):
        self.documents = documents
        self.postings = defaultdict(lambda: defaultdict(list))   # stem -> doc -> positions
        self.words = defaultdict(set)                            # surface word -> stems
        for number, document in enumerate(documents):
            for position, token in enumerate(document.tokens):
                self.postings[token.stem][number].append(position)
                self.words[token.word].add(token.stem)
        self.sorted_words = sorted(self.words)

    def everything(self):
        return set(range(len(self.documents)))

    def positions(self, stem):
        return self.postings[stem] if stem in self.postings else {}

    def lookup(self, word):
        stem = stem_of(word)
        return Hit(set(self.positions(stem)), {stem})

    def prefix(self, start):
        """Find words with a given beginning by bisecting the sorted list."""
        stems = set()
        for word in self.sorted_words[bisect_left(self.sorted_words, start):]:
            if not word.startswith(start):
                break
            stems |= self.words[word]
        return Hit({n for stem in stems for n in self.postings[stem]}, stems)

    def phrase(self, text):
        words = [match[0].lower() for match in WORD.finditer(text)]
        if not words:
            raise QueryError("empty phrase")
        first, *_ = stems = [stem_of(word) for word in words]
        found = set()
        for number, places in self.positions(first).items():
            tokens = self.documents[number].tokens
            if any([t.word for t in tokens[p:p + len(words)]] == words for p in places):
                found.add(number)
        return Hit(found, set(stems))

    def near(self, left, right, distance):
        found = set()
        for a in left.terms:
            for b in right.terms:
                for number in self.positions(a).keys() & self.positions(b).keys():
                    if any(0 < abs(p - q) <= distance for p in self.postings[a][number]
                           for q in self.postings[b][number]):
                        found.add(number)
        return Hit(found, left.terms | right.terms)

    def rank(self, hit):
        """Order the documents of a hit by tf-idf, normalised for length."""
        total = len(self.documents)
        scores = []
        for number in hit.documents:
            score = 0
            for stem in hit.terms:
                places = self.positions(stem).get(number)
                if places:
                    rarity = math.log(1 + total / len(self.postings[stem]))
                    score += (1 + math.log(len(places))) * rarity
            length = len(self.documents[number].tokens)
            scores.append((-score / math.sqrt(length or 1), number))
        return [(number, abs(score)) for score, number in sorted(scores)]


# --- queries: each parsing function returns the Hit for what it has read --

class QueryParser:
    def __init__(self, index, text):
        self.index = index
        self.tokens = []
        position = 0
        while match := QUERY_TOKEN.match(text, position):
            phrase, near, bracket, word = match.groups()
            if phrase is not None:
                self.tokens.append(("phrase", phrase))
            elif near or bracket or word in ("AND", "OR", "NOT"):
                self.tokens.append((near or bracket or word, None))
            else:
                self.tokens.append(("word", word))
            position = match.end()
        if text[position:].strip():
            raise QueryError("quotation mark is never closed")
        self.tokens.reverse()

    def kind(self):
        return self.tokens[-1][0] if self.tokens else "end"

    def run(self):
        hit = self.any_of()
        if self.tokens:
            raise QueryError(f"unexpected {self.kind()}")
        return hit

    def any_of(self):
        hit = self.all_of()
        while self.kind() == "OR":
            self.tokens.pop()
            other = self.all_of()
            hit = Hit(hit.documents | other.documents, hit.terms | other.terms)
        return hit

    def all_of(self):
        hit = self.negated()
        while self.kind() not in ("end", "OR", ")"):
            if self.kind() == "AND":
                self.tokens.pop()
            other = self.negated()
            hit = Hit(hit.documents & other.documents, hit.terms | other.terms)
        return hit

    def negated(self):
        if self.kind() != "NOT":
            return self.nearby()
        self.tokens.pop()
        return Hit(self.index.everything() - self.negated().documents, set())

    def nearby(self):
        left = self.term()
        while self.kind().startswith("NEAR/"):
            distance = int(self.tokens.pop()[0][5:])
            left = self.index.near(left, self.term(), distance)
        return left

    def term(self):
        kind, text = self.tokens.pop() if self.tokens else ("end", None)
        if kind == "phrase":
            return self.index.phrase(text)
        if kind == "(":
            hit = self.any_of()
            if self.kind() != ")":
                raise QueryError("missing )")
            self.tokens.pop()
            return hit
        if kind != "word":
            raise QueryError(f"expected a word but found {kind}")
        if text.endswith("*") and len(text) > 1:
            return self.index.prefix(text[:-1].lower())
        if not WORD.fullmatch(text):
            raise QueryError(f"cannot search for '{text}'")
        if text.lower() in STOP_WORDS:
            print(f"  note: '{text}' is a very common word")
        return self.index.lookup(text)


# --- reports --------------------------------------------------------------

def snippet(document, terms, width=64):
    """Cut out the stretch of text with the most distinct query terms."""
    spots = [token for token in document.tokens if token.stem in terms]
    if not spots:
        return document.text[:width].rstrip()

    def richness(first):
        return len({t.stem for t in spots if first.start <= t.start < first.start + width - 12})

    best = max(spots, key=richness)
    start = max(0, best.start - 12)
    if start:
        start = document.text.find(" ", start, best.start) + 1 or best.start
    end = start + width
    if end < len(document.text):
        end = document.text.rfind(" ", start, end)
    piece = document.text[start:end]
    marked = WORD.sub(lambda m: f"[{m[0]}]" if stem_of(m[0]) in terms else m[0], piece)
    return "..." * (start > 0) + marked + "..." * (end < len(document.text))


def show_results(index, query):
    hit = QueryParser(index, query).run()
    ranked = index.rank(hit)
    if not ranked:
        print("  no matches")
    for number, score in ranked:
        document = index.documents[number]
        print(f"  {score:5.2f}  {document.title}")
        print(f"         {snippet(document, hit.terms) or '(no text)'}")


def show_kwic(index, word):
    if not WORD.fullmatch(word):
        raise QueryError("usage: kwic WORD")
    lines = []
    for number, places in index.positions(stem_of(word)).items():
        document = index.documents[number]
        for place in places:
            token = document.tokens[place]
            end = token.start + len(token.word)
            before = document.text[max(0, token.start - CONTEXT):token.start]
            after = document.text[end:end + CONTEXT]
            shown = document.text[token.start:end]
            lines.append((after.lower(), f"  {before:>{CONTEXT}}{shown}{after:<{CONTEXT}}  "
                                         f"({number + 1})"))
    print("\n".join(line for _, line in sorted(lines)) or "  no matches")


def show_top(index, count):
    if not count.isdecimal():
        raise QueryError("usage: top N")
    totals = Counter({stem: sum(map(len, places.values()))
                      for stem, places in index.postings.items() if stem not in STOP_WORDS})
    for stem, total in sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))[:int(count)]:
        forms = sorted(word for word, stems in index.words.items() if stem in stems)
        print(f"  {total:3} {stem} ({', '.join(forms)})")


def read_documents(lines):
    title, body = None, []
    for line in [*lines, "# "]:
        if not line.startswith("# "):
            body.append(line)
            continue
        text = " ".join(" ".join(body).split())
        if title is not None:
            tokens = [Token(m[0].lower(), stem_of(m[0]), m.start()) for m in WORD.finditer(text)]
            yield Document(title, text, tokens)
        elif text:
            print("warning: text before the first title is ignored")
        title, body = line[2:].strip() or "(untitled)", []


def main():
    text, _, queries = sys.stdin.read().replace("\u2019", "'").partition("\n?\n")
    index = Index(list(read_documents(text.splitlines())))
    size = sum(len(document.tokens) for document in index.documents)
    print(f"{len(index.documents)} documents, {size} words, {len(index.postings)} stems")
    for query in filter(None, map(str.strip, queries.splitlines())):
        print(f"> {query}")
        command, _, rest = query.partition(" ")
        try:
            if command == "kwic":
                show_kwic(index, rest)
            elif command == "top":
                show_top(index, rest)
            else:
                show_results(index, query)
        except QueryError as error:
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
