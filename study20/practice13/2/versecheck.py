"""Verse checker: tests poems against their forms.

Syllables and rhymes are estimated from English spelling.  Where spelling
misleads, the input can say better.  Commands start with a full stop:

    .form haiku 5 7 5                   syllables wanted on each line
    .form couplet 10 10 / aa            and the rhyme scheme
    .form triolet 8 8 8 8 8 8 8 8 / ABaAabAB
                                        lines with one capital are identical
    .form ballad 8 6 8 6 / abcb *       '*': poem repeats the stanza
    .say fire 1                         syllable count of a word
    .rhyme love move                    words to be taken as rhyming
    .poem haiku Morning                 a poem follows, up to the next command

A wanted count may be a range such as 8-9.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass

WORD = re.compile(r"[a-z]+(?:'[a-z]+)*")
VOWEL_GROUP = re.compile(r"[aeiouy]+")

# Spellings which stand for more syllables than they have vowel groups.
EXTRA_SYLLABLES = [re.compile(pattern) for pattern in (
    r"[^cstgq]i[ao](?!u)",      # di-al, vi-olet, but not so-cial, na-tion
    r"[aeiouy]ing",             # see-ing
    r"eo(?!u|pl)",          # vide-o
    r"[^gq]u[ao]",              # du-al
    r"[dst]nt$",                # did-n't
    r"iet",            # qui-et
    r"sms?$",                   # pris-m
)]

# Spelling at the end of a word -> sound.  The first match wins; '\1' keeps
# the following consonants.  C stands for any run of consonants.
RHYME_SOUNDS = [(re.compile(pattern.replace("C", "[^aeiouy]") + "$"), sound)
                for pattern, sound in (
    (r"tions?|sions?", "SHUN"),
    (r"ight(s?)", r"Yt\1"),
    (r"ighs?|(?<=[^aeiouy])ie", "Y"),
    (r"eigh|ey|ay", "A"),
    (r"(?:ei|ai)gh(t)", r"A\1"),
    (r"(?:ough|augh)(t)", r"AW\1"),
    (r"(?:ea|ee|ie)(C+)e?", r"EE\1"),
    (r"(?:ea|ee)", "EE"),
    (r"(?:ai|ay)(C+)e?", r"A\1"),
    (r"(?:oa)(C+)", r"O\1"),
    (r"(?:ow|oe|(?<=C)o)", "O"),
    (r"(?:oo|ue|ew|ou)", "OO"),
    (r"oo(C+)e?", r"OO\1"),
    (r"(?:ou|ow)(C+)e?", r"OW\1"),
    (r"a(C)e", r"A\1"),
    (r"i(C)e", r"Y\1"),
    (r"o(C)e", r"O\1"),
    (r"u(C)e", r"OO\1"),
    (r"(?:er|ir|ur)(C*)", r"ER\1"),
)]
SOUND_ALIKE = [("ck", "k"), ("ll", "l"), ("ss", "s"), ("ff", "f"), ("gn", "n"),
               ("mb", "m"), ("lk", "k"), ("se", "s"), ("c", "k")]


class VerseError(Exception):
    pass


@dataclass(frozen=True)
class Form:
    name: str
    syllables: list[tuple[int, int]]
    scheme: str
    repeating: bool

    def fits_length(self, lines: int) -> bool:
        size = len(self.syllables)
        return lines == size or (self.repeating and lines > 0 and lines % size == 0)


@dataclass
class Poem:
    title: str
    form: Form
    lines: list[str]


def words_of(line: str) -> list[str]:
    return WORD.findall(line.lower().replace("\u2019", "'"))


# ---------------------------------------------------------------- the ear

class Ear:
    """Judges how words sound, taking corrections into account."""

    def __init__(self) -> None:
        self.known_syllables: dict[str, int] = {}
        self.known_rhymes: list[set[str]] = []

    def syllables(self, word: str) -> int:
        if word in self.known_syllables:
            return self.known_syllables[word]
        stem = word.replace("'", "")
        if re.search(r"[^aeiouytd]ed$", stem):
            stem = stem[:-2]            # walk(ed)
        elif re.search(r"[^aeiouycghsxz]es$", stem):
            stem = stem[:-2]            # lin(es), but not hous-es
        elif len(stem) > 2 and re.search(r"[^aeiouy]e$", stem):
            stem = stem[:-1]            # lin(e)
        stem = re.sub(r"[^aeiouy]e(?=(ly|less|ness|ful|ment)$)",
                      lambda match: match[0][0], stem)
        count = len(VOWEL_GROUP.findall(stem))
        if re.search(r"[^aeiouyl]les?$", word):
            count += 1                  # ta-ble, whose e was taken off above
        count += sum(bool(pattern.search(stem)) for pattern in EXTRA_SYLLABLES)
        return max(count, 1)

    def line_syllables(self, line: str) -> int:
        return sum(map(self.syllables, words_of(line)))

    def ending(self, word: str) -> str:
        """An approximate spelling of the sound from the last vowel on."""
        stem = word.replace("'", "")
        for pattern, sound in RHYME_SOUNDS:
            match = pattern.search(stem)
            if match:
                result = match.expand(sound)
                break
        else:
            vowels = list(VOWEL_GROUP.finditer(stem))
            result = stem[vowels[-1].start():] if vowels else stem
            if result == "y":
                result = "Y" if len(vowels) == 1 else "EE"
            elif result == "e":
                result = "EE"
        for spelling, sound in SOUND_ALIKE:
            result = result.replace(spelling, sound)
        return result

    def rhymes(self, first: str, second: str) -> bool:
        if first == second:
            return True
        if any(first in group and second in group for group in self.known_rhymes):
            return True
        return self.ending(first) == self.ending(second)


# ----------------------------------------------------------------- checking

def check_syllables(poem: Poem, counts: list[int]) -> list[str]:
    faults = []
    for number, count in enumerate(counts, 1):
        low, high = poem.form.syllables[(number - 1) % len(poem.form.syllables)]
        if not low <= count <= high:
            wanted = str(low) if low == high else f"{low}-{high}"
            faults.append(f"line {number} has {count} syllables, wants {wanted}")
    return faults


def check_stanza_rhymes(ear: Ear, scheme: str, stanza: list[str], offset: int) -> list[str]:
    """Compare every line with the first one that has the same letter."""
    faults = []
    first_with: dict[str, int] = {}
    for index, letter in enumerate(scheme):
        here = offset + index + 1
        sound = letter.lower()
        last = words_of(stanza[index])[-1]
        if sound in first_with:
            other = first_with[sound]
            partner = words_of(stanza[other])[-1]
            if not ear.rhymes(last, partner):
                faults.append(f"line {here} should rhyme with line {offset + other + 1}: "
                              f"{last} / {partner}")
        else:
            first_with[sound] = index
        if letter.isupper():
            original = scheme.index(letter)
            if words_of(stanza[index]) != words_of(stanza[original]):
                faults.append(f"line {here} should repeat line {offset + original + 1}")
    return faults


def check_rhymes(ear: Ear, poem: Poem) -> list[str]:
    scheme = poem.form.scheme
    if not scheme:
        return []
    faults = []
    for start in range(0, len(poem.lines), len(scheme)):
        stanza = poem.lines[start:start + len(scheme)]
        faults += check_stanza_rhymes(ear, scheme, stanza, start)
    return faults


def heard_scheme(ear: Ear, lines: list[str]) -> str:
    """Name the rhymes actually heard, '-' for a line rhyming with nothing."""
    endings = [words_of(line)[-1] for line in lines]
    letters: list[str] = []
    fresh = iter("abcdefghijklmnopqrstuvwxyz")
    for index, word in enumerate(endings):
        earlier = next((i for i in range(index) if ear.rhymes(endings[i], word)), None)
        later = any(ear.rhymes(word, other) for other in endings[index + 1:])
        if earlier is not None:
            letters.append(letters[earlier])
        else:
            letters.append(next(fresh, "?") if later else "-")
    return "".join(letters)


def alliteration(line: str) -> str | None:
    """Return the sound that starts three or more neighbouring words."""
    initials = "".join(word[0] for word in words_of(line))
    match = re.search(r"([^aeiou])\1\1+", initials)
    return match[1] if match else None


def report(ear: Ear, poem: Poem) -> bool:
    """Print the verdict on a poem and return whether it keeps its form."""
    print(f"== {poem.title} ({poem.form.name}) ==")
    if not poem.lines:
        print("the poem is empty\n")
        return False
    counts = [ear.line_syllables(line) for line in poem.lines]
    letters = heard_scheme(ear, poem.lines)
    for line, count, letter in zip(poem.lines, counts, letters):
        print(f"{count:>3} {letter} {line}")

    if poem.form.fits_length(len(poem.lines)):
        faults = check_syllables(poem, counts) + check_rhymes(ear, poem)
    else:
        wanted = "a multiple of " * poem.form.repeating + str(len(poem.form.syllables))
        faults = [f"{len(poem.lines)} lines, the form wants {wanted}"]

    vocabulary = Counter(word for line in poem.lines for word in words_of(line))
    print(f"    {sum(vocabulary.values())} words, {len(vocabulary)} different, "
          f"{sum(counts)} syllables")
    for number, line in enumerate(poem.lines, 1):
        if sound := alliteration(line):
            print(f"    line {number} alliterates on {sound}")
    for fault in faults:
        print(f"  ! {fault}")
    if not faults:
        print("    keeps the form")
    print()
    return not faults


# ------------------------------------------------------------------ parsing

def parse_form(text: str) -> Form:
    match = re.fullmatch(r"(\w+)((?: \d+(?:-\d+)?)+)(?: / ([A-Za-z]+))?( \*)?", text)
    if not match:
        raise VerseError("write '.form NAME COUNTS / SCHEME'")
    syllables = []
    for wanted in match[2].split():
        low, _, high = wanted.partition("-")
        syllables.append((int(low), int(high or low)))
        if syllables[-1][0] > syllables[-1][1]:
            raise VerseError(f"range {wanted} is backwards")
    scheme = match[3] or ""
    if scheme and len(scheme) != len(syllables):
        raise VerseError(f"{len(syllables)} lines but {len(scheme)} rhyme letters")
    return Form(match[1], syllables, scheme, bool(match[4]))


class Reader:
    """Carries out commands and hands every finished poem to the report."""

    def __init__(self) -> None:
        self.ear = Ear()
        self.forms: dict[str, Form] = {}
        self.poem: Poem | None = None
        self.skipping = False       # inside a poem whose heading was wrong
        self.verdicts: list[bool] = []

    def finish_poem(self) -> None:
        if self.poem:
            self.verdicts.append(report(self.ear, self.poem))
        self.poem = None
        self.skipping = False

    def read_line(self, line: str) -> None:
        if line.startswith("."):
            self.finish_poem()
            command, _, rest = line[1:].partition(" ")
            self.command(command, " ".join(rest.split()))
        elif self.poem:
            if words_of(line):      # blank lines only part the stanzas
                self.poem.lines.append(line)
        elif line and not self.skipping:
            raise VerseError("text outside a poem")

    def command(self, name: str, rest: str) -> None:
        words = rest.lower().split()
        match name:
            case "form":
                form = parse_form(rest)
                self.forms[form.name] = form
            case "say":
                if len(words) != 2 or not words[1].isdigit() or words[1] == "0":
                    raise VerseError("write '.say WORD SYLLABLES'")
                self.ear.known_syllables[words[0]] = int(words[1])
            case "rhyme":
                if len(words) < 2:
                    raise VerseError("a rhyme needs at least two words")
                self.ear.known_rhymes.append(set(words))
            case "poem":
                self.skipping = True
                form_name, _, title = rest.partition(" ")
                if form_name not in self.forms:
                    raise VerseError(f"unknown form '{form_name}', poem skipped")
                self.poem = Poem(title or "untitled", self.forms[form_name], [])
            case _:
                raise VerseError(f"unknown command '.{name}'")


def main() -> None:
    reader = Reader()
    for number, raw in enumerate(sys.stdin, 1):
        try:
            reader.read_line(raw.strip())
        except VerseError as error:
            print(f"line {number}: {error}")
    reader.finish_poem()
    kept = sum(reader.verdicts)
    print(f"{len(reader.verdicts)} poems, {kept} keep their form")


if __name__ == "__main__":
    main()
