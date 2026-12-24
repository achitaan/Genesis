"""Estimate syllables, rhyme scheme and fixed form of poems.

The input holds one or more poems. Each starts with a "= Title" line.
A blank line separates stanzas. Lines beginning with "%" are directives:

    %rhyme WORD SOUND     force the rhyme sound of a word
    %syllables WORD N     force the syllable count of a word

Spelling-based rules are only a heuristic, which is why both can be
overridden.
"""
import re
import string
import sys

VOWELS = "aeiouy"

# Spelling endings that commonly share a sound, longest first.
SOUND_ENDINGS = [
    ("ough", "uff"), ("ight", "ite"), ("eigh", "ay"), ("tion", "shun"),
    ("ould", "ood"), ("ear", "eer"), ("air", "air"), ("are", "air"),
    ("ere", "eer"), ("oar", "or"), ("ore", "or"), ("our", "or"),
    ("ain", "ane"), ("ay", "ay"), ("ey", "ay"), ("ee", "ee"),
    ("ea", "ee"), ("oe", "oh"), ("ow", "oh"), ("ew", "oo"), ("ue", "oo"),
]

FORMS = {
    "Shakespearean sonnet": "ABABCDCDEFEFGG",
    "Petrarchan sonnet": "ABBAABBACDECDE",
    "limerick": "AABBA",
    "terza rima (5 tercets)": "ABABCBCDCDEDEFE",
    "ballad stanza": "ABCB",
    "envelope quatrain": "ABBA",
    "alternate quatrain": "ABAB",
    "couplets": "AABB",
}


def normalise(word):
    return word.lower().replace("\u2019", "'").strip(string.punctuation)


class Lexicon:
    def __init__(self):
        self.sounds = {}
        self.counts = {}

    def syllables(self, word):
        word = normalise(word)
        if word in self.counts:
            return self.counts[word]
        letters = re.sub(r"[^a-z]", "", word)
        if not letters:
            return 0
        groups = len(re.findall(rf"[{VOWELS}]+", letters))
        silent_e = (letters.endswith("e")
                    and not letters.endswith(("le", "ee", "ye", "oe")))
        silent_ed = (letters.endswith("ed") and len(letters) > 3
                     and letters[-3] not in "td" + VOWELS)
        silent_es = (letters.endswith("es") and len(letters) > 3
                     and letters[-3] not in "szxcgh" + VOWELS)
        if silent_e or silent_ed or silent_es:
            groups -= 1
        return max(groups, 1)

    def rhyme_sound(self, word):
        word = normalise(word)
        if word in self.sounds:
            return self.sounds[word]
        letters = re.sub(r"[^a-z]", "", word)
        for ending, sound in SOUND_ENDINGS:
            stem = letters.removesuffix(ending)
            if stem != letters:
                return sound
        # Otherwise: the last vowel group and everything after it,
        # treating a final silent "e" as part of that tail.
        match = re.search(rf"[{VOWELS}]+[^{VOWELS}]+e$", letters)
        if not match:
            match = re.search(rf"[{VOWELS}]+[^{VOWELS}]*$", letters)
        return match.group() if match else letters


class Poem:
    def __init__(self, title):
        self.title = title
        self.stanzas = [[]]

    def add(self, line):
        self.stanzas[-1].append(line)

    def break_stanza(self):
        if self.stanzas[-1]:
            self.stanzas.append([])

    @property
    def lines(self):
        return [line for stanza in self.stanzas for line in stanza]


def last_word(line):
    words = [w for w in map(normalise, line.split()) if re.search("[a-z]", w)]
    return words[-1] if words else ""


def scheme_letters(sounds):
    letters = {}
    result = []
    for sound in sounds:
        if sound not in letters:
            index = len(letters)
            suffix = str(index // 26) if index >= 26 else ""
            letters[sound] = string.ascii_uppercase[index % 26] + suffix
        result.append(letters[sound])
    return result


def match_score(scheme, pattern):
    """Fraction of line pairs whose rhyme/no-rhyme relation agrees."""
    if len(scheme) != len(pattern):
        return 0.0
    pairs = [(i, j) for i in range(len(scheme)) for j in range(i)]
    agree = sum((scheme[i] == scheme[j]) == (pattern[i] == pattern[j])
                for i, j in pairs)
    return agree / len(pairs)


def identify(scheme, counts):
    if len(counts) == 3 and all(
            abs(n - want) <= 1 for n, want in zip(counts, (5, 7, 5))):
        if counts == [5, 7, 5]:
            return "haiku"
        return "near haiku"
    score, name = max((match_score(scheme, p), n) for n, p in FORMS.items())
    if score == 1.0:
        return name
    if score >= 0.9:
        return f"loose {name} ({score:.0%})"
    return "no fixed form recognised"


def alliteration(line):
    initials = [w[0] for w in map(normalise, line.split())
                if len(w) > 3 and w[0] not in VOWELS]
    for letter in dict.fromkeys(initials):
        if initials.count(letter) >= 3:
            return letter
    return None


def analyse(poem, lexicon):
    lines = poem.lines
    print(f"--- {poem.title} ---")
    if not lines:
        print("  (empty poem)")
        return
    scheme = scheme_letters(
        [lexicon.rhyme_sound(last_word(line)) for line in lines])
    counts = [sum(map(lexicon.syllables, line.split())) for line in lines]

    position = 0
    for stanza in filter(None, poem.stanzas):
        for line in stanza:
            mark = alliteration(line)
            note = f"  [alliterates on {mark}]" if mark else ""
            print(f"  {position + 1:3} {scheme[position]:2} "
                  f"{counts[position]:3}  {line}{note}")
            position += 1
        print()

    stanza_sizes = [len(s) for s in poem.stanzas if s]
    print(f"  stanzas: {'+'.join(map(str, stanza_sizes))}")
    print(f"  scheme:  {''.join(scheme)}")
    print(f"  form:    {identify(scheme, counts)}")
    mean = sum(counts) / len(counts)
    print(f"  syllables per line: mean {mean:.1f}, "
          f"range {min(counts)}-{max(counts)}")
    if len(lines) >= 4 and 9.0 <= mean <= 11.0:
        print("  metre:   close to pentameter")
    repeated = sorted({w for w in map(last_word, lines)
                       if w and list(map(last_word, lines)).count(w) > 1})
    if repeated:
        print(f"  identical rhymes: {', '.join(repeated)}")


def apply_directive(text, lexicon):
    parts = text.split()
    if len(parts) != 3:
        return "directive needs a word and a value"
    name, word, value = parts
    if name == "%rhyme":
        lexicon.sounds[normalise(word)] = value.lower()
    elif name == "%syllables":
        if not value.isdigit() or not 1 <= int(value) <= 20:
            return f"bad syllable count {value!r}"
        lexicon.counts[normalise(word)] = int(value)
    else:
        return f"unknown directive {name}"
    return None


def parse(stream, lexicon):
    poems, errors = [], []
    current = None
    for number, raw in enumerate(stream, 1):
        line = raw.rstrip()
        if line.startswith("%"):
            problem = apply_directive(line, lexicon)
            if problem:
                errors.append(f"line {number}: {problem}")
        elif line.startswith("="):
            title = line[1:].strip() or f"untitled #{len(poems) + 1}"
            current = Poem(title)
            poems.append(current)
        elif not line:
            if current:
                current.break_stanza()
        elif current is None:
            errors.append(f"line {number}: text before the first title")
        else:
            current.add(line.strip())
    return poems, errors


def main():
    lexicon = Lexicon()
    poems, errors = parse(sys.stdin, lexicon)
    for error in errors:
        print(error)
    for poem in poems:
        analyse(poem, lexicon)
    if not poems:
        print("no poems found")
    else:
        total = sum(len(p.lines) for p in poems)
        print(f"{len(poems)} poem(s), {total} line(s)")


if __name__ == "__main__":
    main()
