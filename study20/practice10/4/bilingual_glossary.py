"""Keep a bilingual glossary and check translations against it.

Lines starting with a dot are commands; other lines are entries of the form

    source[; variant...] = target[; alternative...] [(part of speech)] [#domain]

The first target is preferred. Commands:

    .languages SRC DST
    .forbid TARGET for SOURCE
    .lookup WORD           source to target
    .reverse WORD          target to source
    .gloss SENTENCE        annotate the terms found in a source sentence
    .check SOURCE || TRANSLATION
    .remove SOURCE
    .list [#domain]
    .stats

Matching ignores case but not accents; .lookup and .reverse suggest close
spellings, and there accents are ignored too. "//" starts a comment line.
"""

import difflib
import re
import sys
import textwrap
import unicodedata
from collections import Counter, defaultdict

ENTRY = re.compile(
    r"""
    (?P<source>[^=()#]+?) \s* = \s*
    (?P<target>[^=()#]+?)
    (?: \s* \( (?P<pos>[^()]*) \) )?
    (?: \s* \# (?P<domain>[\w-]+) )?
    """,
    re.VERBOSE,
)
PARTS_OF_SPEECH = {"n": "noun", "v": "verb", "adj": "adjective", "phr": "phrase"}
COMMANDS = {}


class GlossaryError(Exception):
    pass


def command(name, needs_argument=True):
    """Register the decorated function as the handler for a dot command."""
    def register(function):
        COMMANDS[name] = function, needs_argument
        return function
    return register


def normalise(text):
    """Compose accents, fold case and squeeze spaces."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def strip_accents(text):
    return "".join(
        char for char in unicodedata.normalize("NFD", text)
        if unicodedata.category(char) != "Mn"
    )


def split_variants(text):
    variants = [" ".join(part.split()) for part in text.split(";")]
    if not all(variants):
        raise GlossaryError("empty variant")
    keys = [normalise(variant) for variant in variants]
    if len(set(keys)) != len(keys):
        raise GlossaryError("repeated variant")
    return variants


def phrase_pattern(phrases):
    """Regex matching any of the phrases as whole words, longest first."""
    ordered = sorted(phrases, key=lambda p: (-len(p), p))
    body = "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in ordered)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)")


class Glossary:
    def __init__(self):
        self.source_language = "source"
        self.target_language = "target"
        self.entries = {}  # main source key -> entry dict
        self.index = {}  # any source key -> main source key
        self.forbidden = defaultdict(list)

    def add(self, match):
        sources = split_variants(match["source"])
        targets = split_variants(match["target"])
        pos = match["pos"]
        if pos is not None and pos not in PARTS_OF_SPEECH:
            known = ", ".join(PARTS_OF_SPEECH)
            raise GlossaryError(f"part of speech must be one of {known}")
        for source in sources:
            owner = self.index.get(normalise(source))
            if owner:
                headword = self.entries[owner]["sources"][0]
                raise GlossaryError(f"{source!r} is already under {headword!r}")
        main_key = normalise(sources[0])
        self.entries[main_key] = {
            "sources": sources,
            "targets": targets,
            "pos": pos,
            "domain": match["domain"] or "general",
        }
        for source in sources:
            self.index[normalise(source)] = main_key

    def find(self, word):
        key = self.index.get(normalise(word))
        if key is None:
            raise GlossaryError(f"no entry for {word!r}{self.hint(word, self.index)}")
        return key, self.entries[key]

    def hint(self, word, known):
        bare = {strip_accents(k): k for k in sorted(known)}
        close = difflib.get_close_matches(
            strip_accents(normalise(word)), list(bare), n=2, cutoff=0.7)
        if not close:
            return ""
        return "; did you mean " + " or ".join(repr(bare[c]) for c in close) + "?"

    def reverse_index(self):
        found = defaultdict(list)
        for key, entry in self.entries.items():
            for target in entry["targets"]:
                found[normalise(target)].append(key)
        return found

    def terms_in(self, sentence):
        """Yield (matched text, entry key) for each source term, left to right."""
        if not self.index:
            return
        pattern = phrase_pattern(self.index)
        for match in pattern.finditer(normalise(sentence)):
            yield match.group(), self.index[match.group()]


def describe(entry):
    source, *variants = entry["sources"]
    target, *others = entry["targets"]
    text = f"{source} -> {target}"
    if entry["pos"]:
        text += f" ({PARTS_OF_SPEECH[entry['pos']]})"
    text += f" #{entry['domain']}"
    if variants:
        text += f"\n    also written: {', '.join(variants)}"
    if others:
        text += f"\n    also accepted: {', '.join(others)}"
    return text


def plural(count, noun, many=None):
    return f"{count} {noun if count == 1 else many or noun + 's'}"


@command(".languages")
def set_languages(glossary, argument):
    words = argument.split()
    if len(words) != 2:
        raise GlossaryError("give two language names")
    if glossary.entries:
        raise GlossaryError("languages must be set before any entry")
    glossary.source_language, glossary.target_language = words


@command(".forbid")
def forbid(glossary, argument):
    target, separator, source = argument.rpartition(" for ")
    if not separator:
        raise GlossaryError("expected: .forbid TARGET for SOURCE")
    key, entry = glossary.find(source)
    if normalise(target) in map(normalise, entry["targets"]):
        raise GlossaryError(f"{target!r} is an accepted translation")
    glossary.forbidden[key].append(target.strip())


@command(".lookup")
def lookup(glossary, word):
    key, entry = glossary.find(word)
    print(describe(entry))
    if glossary.forbidden.get(key):
        print(f"    never: {', '.join(glossary.forbidden[key])}")


@command(".reverse")
def reverse(glossary, word):
    index = glossary.reverse_index()
    keys = index.get(normalise(word))
    if not keys:
        raise GlossaryError(f"nothing translates to {word!r}"
                            f"{glossary.hint(word, index)}")
    sources = (glossary.entries[key]["sources"][0] for key in keys)
    print(f"{word} <- {', '.join(sources)}")


@command(".gloss")
def gloss(glossary, sentence):
    found = list(glossary.terms_in(sentence))
    print(textwrap.fill(sentence, width=70,
                        initial_indent="> ", subsequent_indent="> "))
    if not found:
        print("    no known terms")
    for text, key in dict(found).items():
        print(f"    {text}: {glossary.entries[key]['targets'][0]}")


@command(".check")
def check(glossary, argument):
    source, separator, translation = argument.partition("||")
    if not separator or not source.strip() or not translation.strip():
        raise GlossaryError("expected: .check SOURCE || TRANSLATION")
    used = Counter(key for _, key in glossary.terms_in(source))
    haystack = normalise(translation)
    problems = []
    for key, times in used.items():
        entry = glossary.entries[key]
        headword = entry["sources"][0]
        accepted = phrase_pattern([normalise(t) for t in entry["targets"]])
        rendered = len(accepted.findall(haystack))
        if rendered < times:
            problems.append(
                f"'{headword}' appears {plural(times, 'time')}, "
                f"'{entry['targets'][0]}' or an alternative {rendered}")
        for banned in glossary.forbidden.get(key, []):
            if phrase_pattern([normalise(banned)]).search(haystack):
                problems.append(f"'{banned}' must not be used for '{headword}'")
    verdict = "FAIL" if problems else "ok"
    print(f"check ({plural(len(used), 'term')}): {verdict}")
    for problem in problems:
        print(f"    {problem}")


@command(".remove")
def remove(glossary, word):
    key, entry = glossary.find(word)
    for source in entry["sources"]:
        del glossary.index[normalise(source)]
    del glossary.entries[key]
    glossary.forbidden.pop(key, None)
    print(f"removed {entry['sources'][0]}")


@command(".list", needs_argument=False)
def list_entries(glossary, argument):
    if argument and not argument.startswith("#"):
        raise GlossaryError("a domain filter starts with #")
    wanted = argument[1:]
    chosen = sorted(
        (entry for entry in glossary.entries.values()
         if not wanted or entry["domain"] == wanted),
        key=lambda e: strip_accents(normalise(e["sources"][0])),
    )
    if not chosen:
        raise GlossaryError(f"no entries in {argument or 'the glossary'}")
    width = max(len(e["sources"][0]) for e in chosen)
    print(f"{glossary.source_language} / {glossary.target_language}"
          f"{' ' + argument if argument else ''}")
    for entry in chosen:
        head = entry["sources"][0]
        print(f"  {head:.<{width + 3}}{'; '.join(entry['targets'])}")


@command(".stats", needs_argument=False)
def stats(glossary, argument):
    if argument:
        raise GlossaryError(".stats takes no argument")
    domains = Counter(e["domain"] for e in glossary.entries.values())
    print(f"{plural(len(glossary.entries), 'entry', 'entries')}, "
          f"{plural(len(glossary.index), 'source form')}")
    for domain, count in sorted(domains.items(), key=lambda item: (-item[1], item[0])):
        print(f"  #{domain}: {count}")
    shared = {target: keys for target, keys in glossary.reverse_index().items()
              if len(keys) > 1}
    for target, keys in sorted(shared.items()):
        names = " and ".join(glossary.entries[k]["sources"][0] for k in keys)
        print(f"  '{target}' translates both {names}" if len(keys) == 2
              else f"  '{target}' translates {len(keys)} terms")


def handle(glossary, line):
    if line.startswith("."):
        name, _, argument = line.partition(" ")
        argument = argument.strip()
        if name not in COMMANDS:
            raise GlossaryError(f"unknown command {name}")
        function, needs_argument = COMMANDS[name]
        if needs_argument and not argument:
            raise GlossaryError(f"{name} needs an argument")
        function(glossary, argument)
        return
    match = ENTRY.fullmatch(line)
    if not match:
        raise GlossaryError("not an entry: expected 'source = target'")
    glossary.add(match)


def main():
    glossary = Glossary()
    for number, raw in enumerate(sys.stdin, start=1):
        line = unicodedata.normalize("NFC", raw).strip()
        if not line or line.startswith("//"):
            continue
        try:
            handle(glossary, line)
        except GlossaryError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
