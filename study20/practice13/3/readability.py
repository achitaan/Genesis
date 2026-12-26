"""Readability and style analysis of English prose.

The input is plain text. A line starting with '# ' opens a new section and
blank lines separate paragraphs. Optional settings may precede the text:

    !long N        sentences with more than N words are flagged
    !ignore WORD   leave a word out of the frequency table
    !top N         number of frequent words to list
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

WORD = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*|\d+(?:\.\d+)?")
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])")
ABBREVIATIONS = ("Dr.", "Mr.", "Mrs.", "Ms.", "Prof.", "St.", "e.g.", "i.e.", "etc.")
PLACEHOLDER = "\x00"

STOPWORDS = frozenset("""
a an and are as at be been but by for from had has have he her his i if in is
it its no not of on or our she so that the their them then there they this to
was we were will with you
""".split())

BE_FORMS = frozenset("am is are was were be been being".split())
IRREGULAR_PARTICIPLES = frozenset(
    "built done found given held kept known made seen sent shown taken told written".split()
)
WEASELS = frozenset(
    "very really quite basically actually simply just clearly obviously somewhat".split()
)


def syllables(word):
    """Estimate the syllable count of one English word."""
    word = word.lower()
    if not word.isalpha():
        word = re.sub(r"[^a-z]", "", word)
        if not word:
            return 1
    count = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith(("le", "ee")) and count > 1:
        count -= 1
    return max(count, 1)


def split_sentences(paragraph):
    protected = paragraph
    for abbreviation in ABBREVIATIONS:
        masked = abbreviation.replace(".", PLACEHOLDER)
        protected = re.sub(rf"\b{re.escape(abbreviation)}", masked, protected)
    return [
        part.replace(PLACEHOLDER, ".").strip()
        for part in SENTENCE_END.split(protected)
        if part.strip()
    ]


@dataclass
class Stats:
    sentences: int = 0
    words: int = 0
    syllables: int = 0
    complex_words: int = 0
    paragraphs: int = 0

    def add(self, other):
        for name in vars(self):
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def reading_ease(self):
        return (206.835 - 1.015 * self.words / self.sentences
                - 84.6 * self.syllables / self.words)

    def grade_level(self):
        return (0.39 * self.words / self.sentences
                + 11.8 * self.syllables / self.words - 15.59)

    def fog_index(self):
        return 0.4 * (self.words / self.sentences
                      + 100 * self.complex_words / self.words)


@dataclass
class Section:
    title: str
    paragraphs: list = field(default_factory=list)


@dataclass
class Options:
    long_sentence: int = 25
    top: int = 8
    ignored: set = field(default_factory=set)


def read_document(text, problems):
    options = Options()
    sections = [Section("(untitled)")]
    buffer = []

    def flush():
        if buffer:
            sections[-1].paragraphs.append(" ".join(buffer))
            buffer.clear()

    started = False
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("!") and not started:
            apply_option(options, line[1:].split(), number, problems)
        elif line.startswith("# "):
            started = True
            flush()
            sections.append(Section(line[2:].strip()))
        elif line:
            started = True
            buffer.append(line)
        else:
            flush()
    flush()
    if not sections[0].paragraphs:
        del sections[0]
    return options, sections


def apply_option(options, words, number, problems):
    match words:
        case ["long", value] if value.isdigit() and int(value) > 0:
            options.long_sentence = int(value)
        case ["top", value] if value.isdigit():
            options.top = int(value)
        case ["ignore", word]:
            options.ignored.add(word.lower())
        case _:
            problems.append(f"line {number}: bad setting")


def is_participle(word):
    return word in IRREGULAR_PARTICIPLES or (len(word) > 4 and word.endswith("ed"))


def passive_phrases(words):
    lowered = [w.lower() for w in words]
    for i, word in enumerate(lowered[:-1]):
        if word not in BE_FORMS:
            continue
        j = i + 1
        if lowered[j].endswith("ly") and j + 1 < len(lowered):
            j += 1
        if is_participle(lowered[j]):
            yield " ".join(lowered[i : j + 1])


def inspect_sentence(sentence, words, options):
    """Return the style notes for one sentence."""
    notes = []
    if len(words) > options.long_sentence:
        notes.append(f"long ({len(words)} words)")
    notes.extend(f"passive '{phrase}'" for phrase in passive_phrases(words))
    weak = [w.lower() for w in words if w.lower() in WEASELS]
    if weak:
        notes.append(f"filler: {', '.join(weak)}")
    for first, second in zip(words, words[1:]):
        if first.lower() == second.lower() and first.isalpha():
            notes.append(f"repeated '{first.lower()}'")
    if sentence[-1] not in ".!?\"')":
        notes.append("no end punctuation")
    return notes


def analyse(section, options, vocabulary, findings):
    stats = Stats()
    for paragraph_number, paragraph in enumerate(section.paragraphs, 1):
        counted = False
        for sentence_number, sentence in enumerate(split_sentences(paragraph), 1):
            words = WORD.findall(sentence)
            if not words:
                continue
            counted = True
            stats.sentences += 1
            stats.words += len(words)
            for word in words:
                count = syllables(word)
                stats.syllables += count
                stats.complex_words += count >= 3
                lowered = word.lower()
                if word[0].isalpha() and lowered not in STOPWORDS | options.ignored:
                    vocabulary[lowered] += 1
            where = f"{section.title} p{paragraph_number} s{sentence_number}"
            findings.extend(
                (where, note) for note in inspect_sentence(sentence, words, options)
            )
        stats.paragraphs += counted
    return stats


def describe(ease):
    bands = ((80, "easy"), (60, "plain"), (30, "difficult"))
    return next((label for floor, label in bands if ease >= floor), "very difficult")


def print_table(rows):
    width = max(len(title) for title, _ in rows)
    print(f"{'section':<{width}}  para sent words  w/s   ease grade  fog")
    for title, s in rows:
        if not s.sentences:
            print(f"{title:<{width}}  (no sentences)")
            continue
        print(f"{title:<{width}}  {s.paragraphs:>4} {s.sentences:>4} {s.words:>5} "
              f"{s.words / s.sentences:>4.1f} {s.reading_ease():>6.1f} "
              f"{s.grade_level():>5.1f} {s.fog_index():>4.1f}")


def main():
    problems = []
    options, sections = read_document(sys.stdin.read(), problems)
    for problem in problems:
        print(f"warning: {problem}")

    vocabulary, findings, rows, total = Counter(), [], [], Stats()
    for section in sections:
        stats = analyse(section, options, vocabulary, findings)
        rows.append((section.title, stats))
        total.add(stats)
    if not total.sentences:
        print("nothing to analyse")
        return

    print_table(rows + [("TOTAL", total)])
    print(f"overall: {describe(total.reading_ease())}")

    print(f"\nstyle notes ({len(findings)}):")
    for where, note in findings:
        print(f"  {where}: {note}")

    print("\nfrequent words:")
    ranked = sorted(vocabulary.items(), key=lambda item: (-item[1], item[0]))
    peak = ranked[0][1] if ranked else 0
    for word, count in ranked[: options.top]:
        bar = "#" * max(1, round(20 * count / peak))
        print(f"  {word:<12} {count:>3} {bar}")

    once = sum(1 for count in vocabulary.values() if count == 1)
    if vocabulary:
        print(f"\ndistinct content words: {len(vocabulary)}, used once: {once}")


if __name__ == "__main__":
    main()
