"""Resolve citations in a text against BibTeX entries.

The input is a BibTeX database, a line of at least three dashes, and a text
with citations such as [@knuth84], [see @knuth84, p. 5; @lamport94] or a bare
@knuth84. The text is printed with author-year citations, wrapped, and
followed by the list of works cited. Problems are listed at the end.
"""

import re
import string
import sys
import textwrap
import unicodedata
from collections import OrderedDict, defaultdict

MONTHS = ("January February March April May June July August September "
          "October November December").split()

ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
           "c": "\u0327", "v": "\u030c", "=": "\u0304", "H": "\u030b", "u": "\u0306"}
SPECIAL = {"ss": "\u00df", "o": "\u00f8", "O": "\u00d8", "ae": "\u00e6", "AE": "\u00c6",
           "l": "\u0142", "L": "\u0141", "aa": "\u00e5", "i": "i", "LaTeX": "LaTeX", "TeX": "TeX"}

REQUIRED = {
    "article": ("author", "title", "journal", "year"),
    "book": ("author|editor", "title", "publisher", "year"),
    "inproceedings": ("author", "title", "booktitle", "year"),
    "phdthesis": ("author", "title", "school", "year"),
    "misc": ("title",),
}


class BibError(Exception):
    pass


class BibParser:
    """Reads entries one after another, skipping to the next '@' on errors."""

    def __init__(self, text, problems):
        self.text = text
        self.pos = 0
        self.problems = problems
        self.strings = {name[:3].lower(): name for name in MONTHS}
        self.entries = OrderedDict()

    def line(self):
        return self.text.count("\n", 0, self.pos) + 1

    def parse(self):
        while (at := self.text.find("@", self.pos)) >= 0:
            self.pos = at + 1
            try:
                self.entry()
            except BibError as error:
                self.problems.append(f"line {self.line()}: {error}")
        return self.entries

    def match(self, pattern, what):
        self.space()
        found = re.compile(pattern).match(self.text, self.pos)
        if not found:
            near = self.text[self.pos:self.pos + 10].split("\n")[0]
            raise BibError(f"expected {what} at '{near}'")
        self.pos = found.end()
        return found[0]

    def space(self):
        self.pos = re.compile(r"\s*").match(self.text, self.pos).end()

    def looking_at(self, chars):
        self.space()
        return self.text[self.pos:self.pos + 1] in tuple(chars)

    def entry(self):
        kind = self.match(r"[A-Za-z]+", "an entry type").lower()
        closing = "}" if self.match(r"[{(]", "'{'") == "{" else ")"
        if kind == "comment":
            self.pos -= 1
            self.braced()
            return
        if kind == "string":
            name, value = self.field()
            self.strings[name] = value
            self.match(re.escape(closing), f"'{closing}'")
            return
        key = self.match(r"[^\s,{}()=]+", "a citation key")
        fields = {}
        while self.looking_at(","):
            self.pos += 1
            if self.looking_at(closing):
                break
            name, value = self.field()
            if name in fields:
                self.problems.append(f"line {self.line()}: {key} has two fields called {name}")
            fields.setdefault(name, value)
        self.match(re.escape(closing), f"',' or '{closing}' in {key}")
        if key in self.entries:
            raise BibError(f"key {key} is already used")
        self.entries[key] = {"type": kind, "key": key, **fields}

    def field(self):
        name = self.match(r"[A-Za-z][\w-]*", "a field name").lower()
        self.match("=", f"'=' after {name}")
        parts = [self.value()]
        while self.looking_at("#"):
            self.pos += 1
            parts.append(self.value())
        return name, " ".join("".join(parts).split())

    def value(self):
        if self.looking_at("{"):
            return self.braced()
        if self.looking_at('"'):
            return self.quoted()
        word = self.match(r"[\w-]+", "a value")
        if word.isdecimal():
            return word
        if word.lower() not in self.strings:
            self.problems.append(f"line {self.line()}: undefined abbreviation {word}")
        return self.strings.get(word.lower(), word)

    def braced(self):
        depth, start = 0, self.pos + 1
        for found in re.compile(r"\\.|[{}]", re.DOTALL).finditer(self.text, self.pos):
            depth += {"{": 1, "}": -1}.get(found[0], 0)
            if depth == 0:
                self.pos = found.end()
                return self.text[start:found.start()]
        raise BibError("braces are never closed")

    def quoted(self):
        depth = 0
        for i in range(self.pos + 1, len(self.text)):
            char = self.text[i]
            if char == '"' and depth == 0:
                value = self.text[self.pos + 1:i]
                self.pos = i + 1
                return value
            depth += {"{": 1, "}": -1}.get(char, 0)
        raise BibError("quotation mark is never closed")


# TeX markup to plain text ----------------------------------------------------

def plain(text):
    def accent(match):
        mark, letter = match[1] or match[3], match[2] or match[4]
        return unicodedata.normalize("NFC", letter.replace("\\i", "i") + ACCENTS[mark])

    text = re.sub(r"""\\(['`^"~=])\s*\{?(\\i|\w)\}?|\\([cvHu])(?:\{(\w)\})""", accent, text)
    text = re.sub(r"\\(ss|o|O|ae|AE|l|L|aa|i|LaTeX|TeX)(?![A-Za-z])\s*(?:\{\})?",
                  lambda m: SPECIAL[m[1]], text)
    text = re.sub(r"\\(?:emph|textit|textbf)\s*", "", text)
    text = text.replace("---", "\u2014").replace("--", "\u2013").replace("~", " ")
    return re.sub(r"\\([&%$#_])", r"\1", text).replace("{", "").replace("}", "")


def sentence_case(title):
    """Lower the case of a title, except in {braces} and after a colon."""
    out, depth, fresh = [], 0, True
    for char in title:
        depth += {"{": 1, "}": -1}.get(char, 0)
        out.append(char if fresh or depth else char.lower())
        if char.isalnum():
            fresh = False
        elif char in ":?!":
            fresh = True
    return plain("".join(out))


class Name:
    """A person's name, split the way BibTeX does it."""

    def __init__(self, text):
        parts = [part.strip() for part in text.split(",")]
        if len(parts) > 1:
            self.family, given = parts[0], parts[-1]
            self.suffix = parts[1] if len(parts) > 2 else ""
        else:
            words = re.findall(r"(?:\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}|\S)+", text)
            # The family name starts at the first lower-case word, as in "van Dam".
            cut = next((i for i, w in enumerate(words[:-1]) if w[0].islower()), len(words) - 1)
            given, self.family, self.suffix = " ".join(words[:cut]), " ".join(words[cut:]), ""
        self.family, self.given, self.suffix = map(plain, (self.family, given, self.suffix))

    @property
    def initials(self):
        return " ".join("-".join(part[0] + "." for part in word.split("-") if part)
                        for word in self.given.split())

    def inverted(self):
        return ", ".join(filter(None, (self.family, self.initials, self.suffix)))

    def direct(self):
        return " ".join(filter(None, (self.initials, self.family, self.suffix)))


def names_of(entry, field="author"):
    text = entry.get(field, "")
    return [Name(part) for part in re.split(r"\s+and\s+", text) if part.strip()]


def join_names(names):
    others = names and names[-1] == "others"
    names = names[:-1] if others else names
    if others:
        return ", ".join(names) + " et al."
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))) if names else ""


def people(entry, style):
    field = "author" if "author" in entry else "editor"
    names = names_of(entry, field)
    shown = [n.family if n.family == "others" else
             n.inverted() if i == 0 and style == "list" else
             n.direct() if style == "list" else n.family for i, n in enumerate(names)]
    if style == "cite" and len(shown) > 2:
        shown = [shown[0], "others"]
    return join_names(shown)


# Styles: one function for each entry type --------------------------------------

def style_article(e):
    volume = e.get("volume", "") + (f"({e['number']})" if "number" in e else "")
    yield f"\u201c{sentence_case(e['title'])}\u201d"
    yield ", ".join(filter(None, (f"_{plain(e.get('journal', ''))}_", volume, pages(e))))


def style_book(e):
    edition = f" ({plain(e['edition']).lower()} ed.)" if "edition" in e else ""
    yield f"_{plain(e['title'])}_{edition}"
    yield ": ".join(plain(e[f]) for f in ("address", "publisher") if f in e)


def style_inproceedings(e):
    editors = join_names([name.direct() for name in names_of(e, "editor")])
    yield f"\u201c{sentence_case(e['title'])}\u201d"
    yield ", ".join(filter(None, (f"In _{plain(e.get('booktitle', ''))}_",
                                  editors and f"edited by {editors}", pages(e))))


def style_phdthesis(e):
    yield f"_{plain(e['title'])}_"
    yield f"PhD thesis, {plain(e.get('school', ''))}"


def style_misc(e):
    yield f"_{plain(e['title'])}_"
    yield plain(e.get("howpublished", ""))
    yield e.get("month", "")


def pages(entry):
    found = re.sub(r"\s*-+\s*", "\u2013", entry.get("pages", ""))
    return found and ("pp. " if "\u2013" in found or "," in found else "p. ") + found


def format_entry(entry, year):
    style = globals().get("style_" + entry["type"], style_misc)
    note = [plain(entry["note"])] if "note" in entry else []
    sentences = [part.rstrip(".") for part in [*style(entry), *note] if part.strip("_ ")]
    editor = " (ed.)" if "author" not in entry and "editor" in entry else ""
    who = people(entry, "list")
    lead = f"{who}{editor}" if who else sentences.pop(0)     # the title stands in for a name
    return ". ".join([f"{lead} ({year})", *sentences]) + "."


# Citations -------------------------------------------------------------------

class Citer:
    GROUP = re.compile(r"\[([^\[\]]*@[^\[\]]*)\]|(?<![\w.])@([\w:-]+)")
    ITEM = re.compile(r"(?P<before>[^@]*?)\s*(?P<hide>-?)@(?P<key>[\w:-]+)(?P<after>.*)", re.DOTALL)

    def __init__(self, entries, problems):
        self.entries, self.problems = entries, problems
        self.years = {}

    def cited_keys(self, text):
        keys = re.findall(r"(?<![\w.])@([\w:-]+)", text)
        for key in dict.fromkeys(keys):
            if key in self.entries:
                yield key
            else:
                self.problems.append(f"citation of unknown work {key}")

    def prepare(self, text):
        """Choose the works to list, and tell apart equal author-year pairs."""
        cited = [self.entries[key] for key in self.cited_keys(text)]
        cited.sort(key=lambda e: (sort_text(self.label(e)), e.get("year", ""),
                                  sort_text(plain(e["title"]))))
        same = defaultdict(list)
        for entry in cited:
            same[self.label(entry), entry.get("year", "n.d.")].append(entry["key"])
        for (_, year), keys in same.items():
            for key, letter in zip(keys, string.ascii_lowercase):
                self.years[key] = year + (letter if len(keys) > 1 else "")
        return cited

    @staticmethod
    def label(entry):
        return people(entry, "cite") or f"\u201c{plain(entry['title'])}\u201d"

    def replace(self, match):
        if key := match[2]:
            known = self.years.get(key)
            return f"{self.label(self.entries[key])} ({known})" if known else f"??{key}??"
        return "(" + "; ".join(self.item(part.strip()) for part in match[1].split(";")) + ")"

    def item(self, text):
        found = self.ITEM.fullmatch(text)
        if not found:
            return text
        key, year = found["key"], self.years.get(found["key"])
        label = f"??{key}??" if year is None else year if found["hide"] else (
            f"{self.label(self.entries[key])} {year}")
        return f"{found['before']} {label}{found['after']}".strip().replace("--", "\u2013")


def sort_text(text):
    folded = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in folded if c.isalnum() or c == " ")


def check(entries, problems):
    for key, entry in list(entries.items()):
        required = REQUIRED.get(entry["type"])
        if required is None:
            problems.append(f"{key}: unknown entry type {entry['type']}, treated as misc")
            required = REQUIRED["misc"]
        for names in required:
            if not any(entry.get(name) for name in names.split("|")):
                problems.append(f"{key}: missing {names.replace('|', ' or ')}")
        entry.setdefault("title", "[untitled]")


def main():
    problems = []
    database, *rest = re.split(r"^-{3,}\s*$", sys.stdin.read(), maxsplit=1, flags=re.MULTILINE)
    entries = BibParser(database, problems).parse()
    check(entries, problems)
    citer = Citer(entries, problems)
    text = rest[0].strip() if rest else ""
    cited = citer.prepare(text)
    for paragraph in re.split(r"\n\s*\n", text):
        print(textwrap.fill(citer.GROUP.sub(citer.replace, " ".join(paragraph.split())), 76), end="\n\n")
    print("References\n")
    for entry in cited:
        print(textwrap.fill(format_entry(entry, citer.years[entry["key"]]), 76,
                            subsequent_indent="    "))
    unused = [key for key in entries if key not in citer.years]
    if unused:
        print("\nNever cited: " + ", ".join(unused))
    if problems:
        print("\nProblems:", *problems, sep="\n  ")


if __name__ == "__main__":
    main()
