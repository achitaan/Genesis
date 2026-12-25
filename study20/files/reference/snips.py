"""snips: keep the code samples in Markdown files equal to the sources."""
import argparse
import os
import re
import sys

START = re.compile(r"\[snip ([A-Za-z0-9_-]+)\]")
END = re.compile(r"\[/snip ([A-Za-z0-9_-]+)\]")
CLOSE = "<!-- /snip -->"
INDEX = ".snips"


class Problem(Exception):
    """An error that ends the program with status 1."""


class DocProblem(Exception):
    """An error in one document, which is then left as it is."""

    def __init__(self, line, reason):
        super().__init__("%d: %s" % (line, reason))


# ---------------------------------------------------------------- files

def list_files(folder, endings):
    """The files below folder, as sorted relative paths."""
    found = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.startswith("."):
            continue
        if os.path.isdir(path):
            found += [name + "/" + rest for rest in list_files(path, endings)]
        elif not endings or name.endswith(tuple(endings)):
            found.append(name)
    return sorted(found)


def expand(inputs, endings):
    """The files that the arguments stand for, each one once."""
    files = {}
    for path in inputs:
        if os.path.isdir(path):
            for rest in list_files(path, endings):
                files[path + "/" + rest] = True
        elif os.path.isfile(path):
            files[path] = True
        else:
            raise Problem("cannot find " + path)
    return list(files)


def read_text(path):
    with open(path, newline="") as handle:
        return handle.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as handle:
        handle.write(text)


# ------------------------------------------------------------- snippets

class Snippet:
    def __init__(self, name, path, line):
        self.name = name
        self.path = path
        self.line = line
        self.pieces = [[]]
        self.is_open = True

    def lines(self, gap):
        """The text without its common indentation."""
        full = [line for piece in self.pieces for line in piece
                if line.strip(" ")]
        cut = min((len(line) - len(line.lstrip(" ")) for line in full),
                  default=0)
        result = []
        for number, piece in enumerate(self.pieces):
            if number:
                result.append(gap)
            result += [line[cut:] if line.strip(" ") else ""
                       for line in piece]
        return result

    @property
    def ending(self):
        name = self.path.rsplit("/", 1)[-1]
        dot = name.rfind(".")
        return name[dot:] if dot > 0 else ""


def scan_source(path, snippets):
    """Add the snippets of one source file."""
    for number, line in enumerate(read_text(path).split("\n"), 1):
        start = START.search(line)
        end = END.search(line)
        if start:
            name = start.group(1)
            snippet = snippets.get(name)
            if snippet is None:
                snippets[name] = Snippet(name, path, number)
            elif snippet.path != path or snippet.is_open:
                raise Problem("%s:%d: %s again" % (path, number, name))
            else:
                snippet.is_open = True
                snippet.pieces.append([])
        elif end:
            snippet = snippets.get(end.group(1))
            if snippet is None or not snippet.is_open:
                raise Problem("%s:%d: not open" % (path, number))
            snippet.is_open = False
        else:
            for snippet in snippets.values():
                if snippet.is_open:
                    snippet.pieces[-1].append(line)
    for snippet in snippets.values():
        if snippet.is_open:
            raise Problem("%s: %s has no end" % (path, snippet.name))


def read_sources(args):
    snippets = {}
    for folder in args.source:
        if not os.path.isdir(folder):
            raise Problem("no folder " + folder)
    for path in expand(args.source, args.ext):
        scan_source(path, snippets)
    return snippets


# ------------------------------------------------------------ documents

def opening(line):
    """The words of an opening marker, or None."""
    text = line.strip()
    if text.startswith("<!-- snip ") and text.endswith(" -->"):
        return text[len("<!-- snip "):-len(" -->")].split() or None
    return None


def read_options(words, number):
    options = {}
    for word in words:
        key, equals, value = word.partition("=")
        good = (
            word in ("plain", "title")
            or key == "lang" and re.fullmatch("[A-Za-z0-9+-]+", value)
            or key == "lines"
            and re.fullmatch("[0-9]+(-[0-9]+)?", value))
        if not good or key in options:
            raise DocProblem(number, "bad option " + word)
        options[key] = value
    return options


def generate(words, number, indent, snippets, gap):
    """The lines that belong between the two markers."""
    options = read_options(words[1:], number)
    snippet = snippets.get(words[0])
    if snippet is None:
        raise DocProblem(number, "unknown snippet " + words[0])
    lines = snippet.lines(gap)
    if "lines" in options:
        first, _, last = options["lines"].partition("-")
        first, last = int(first), int(last or first)
        if not 1 <= first <= last <= len(lines):
            raise DocProblem(number, "bad range " + options["lines"])
        lines = lines[first - 1:last]
    if "plain" not in options:
        fence = "````" if any("```" in line for line in lines) else "```"
        language = options.get("lang", snippet.ending[1:])
        lines = [fence + language] + lines + [fence]
    if "title" in options:
        lines = ["From `%s`:" % snippet.path, ""] + lines
    return [indent + line + "\n" if line else "\n" for line in lines]


def update(text, make):
    """The new text, the number of regions and of changed regions.

    make(words, line number, indentation) gives the lines of a region.
    """
    lines = text.splitlines(keepends=True)
    result = []
    regions = changed = 0
    start = None
    for number, line in enumerate(lines, 1):
        words = opening(line)
        if words:
            if start:
                raise DocProblem(start, "not closed")
            start = number
            indent = line[:len(line) - len(line.lstrip(" "))]
            fresh = make(words, number, indent)
            result += [line] + fresh
        elif line.strip() == CLOSE:
            if not start:
                raise DocProblem(number, "not opened")
            regions += 1
            changed += lines[start:number - 1] != fresh
            start = None
            result.append(line)
        elif not start:
            result.append(line)
    if start:
        raise DocProblem(start, "not closed")
    return "".join(result), regions, changed


# ------------------------------------------------------------- commands

class Report:
    def __init__(self, args):
        self.quiet = args.quiet
        self.is_stale = False

    def line(self, text, stale=False):
        self.is_stale = self.is_stale or stale
        if not self.quiet:
            print(text)


def update_docs(args, docs, snippets, report):
    """Bring all documents up to date; returns the totals."""
    def make(words, number, indent):
        if args.clear:
            return []
        return generate(words, number, indent, snippets, args.gap)

    totals = {"updated": 0, "same": 0, "failed": 0}
    for path, old in docs.items():
        try:
            new, regions, changed = update(old, make)
        except DocProblem as problem:
            print("failed %s:%s" % (path, problem))
            totals["failed"] += 1
            continue
        if not regions:
            continue
        if not changed:
            report.line("same " + path)
            totals["same"] += 1
            continue
        report.line("updated %s (%d of %d)" % (path, changed, regions), True)
        totals["updated"] += 1
        if not args.check:
            if args.backup:
                write_text(path + args.backup, old)
            write_text(path, new)
    return totals


def extract(args, snippets, report):
    """Write one file for each snippet and delete those of old ones."""
    index = args.extract + "/" + INDEX
    before = []
    if os.path.isfile(index):
        before = read_text(index).splitlines()
    files = {snippet.name + snippet.ending: snippet
             for snippet in snippets.values()}
    for name in sorted(set(files) | set(before)):
        path = args.extract + "/" + name
        old = read_text(path) if os.path.isfile(path) else None
        if name not in files:
            if old is not None:
                report.line("deleted " + path, True)
                if not args.check:
                    os.remove(path)
            continue
        new = "".join(line + "\n" for line in files[name].lines(args.gap))
        if new != old:
            report.line("wrote " + path, True)
            if not args.check:
                write_text(path, new)
    if not args.check:
        write_text(index, "".join(name + "\n" for name in sorted(files)))


def list_snippets(args, docs, snippets):
    uses = {}
    for text in docs.values():
        for line in text.splitlines():
            words = opening(line)
            if words:
                uses[words[0]] = uses.get(words[0], 0) + 1
    for name in sorted(snippets):
        snippet = snippets[name]
        used = uses.get(name, 0)
        print("%s %s:%d lines %d used %d" % (
            name, snippet.path, snippet.line,
            len(snippet.lines(args.gap)), used))


# --------------------------------------------------------- command line

def ending(text):
    if not re.fullmatch(r"\.[A-Za-z0-9._-]+", text):
        raise argparse.ArgumentTypeError("bad ending " + text)
    return text


def parse(argv):
    parser = argparse.ArgumentParser(prog="snips", allow_abbrev=False)
    parser.add_argument("doc", nargs="+")
    parser.add_argument("--source", action="append")
    parser.add_argument("--ext", action="append", type=ending, default=[])
    parser.add_argument("--gap", default="...")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--backup", type=ending)
    parser.add_argument("--extract")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    args.source = args.source or ["src"]
    if args.list and (args.check or args.clear or args.backup
                      or args.extract or args.quiet):
        parser.error("--list does not go with this option")
    if args.clear and args.extract:
        parser.error("--clear does not go with --extract")
    if args.check and args.backup:
        parser.error("--check does not go with --backup")
    return args


def main():
    args = parse(sys.argv[1:])
    report = Report(args)
    try:
        docs = {path: read_text(path) for path in expand(args.doc, [".md"])}
        snippets = {} if args.clear else read_sources(args)
        if args.extract and os.path.isfile(args.extract):
            raise Problem("not a folder: " + args.extract)
    except Problem as problem:
        print("snips: %s" % problem, file=sys.stderr)
        return 1
    if args.list:
        list_snippets(args, docs, snippets)
        return 0
    totals = update_docs(args, docs, snippets, report)
    if args.extract:
        extract(args, snippets, report)
    print(", ".join("%s %d" % pair for pair in totals.items()))
    if totals["failed"] or args.check and report.is_stale:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
