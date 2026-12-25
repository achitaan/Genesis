#!/usr/bin/env python3
"""snips - keep the code samples in Markdown files equal to the source.

The work is done in this order: read all sources and documents, work out the
new text of every document and every extracted file, and only then write.
"""

import argparse
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

EXIT_OK = 0
EXIT_FAILED = 1

DOC_ENDING = ".md"
INDEX_NAME = ".snips"  # lists the files that --extract has written

SOURCE_MARKER = re.compile(r"\[(/?)snip ([A-Za-z0-9_-]+)\]")

OPENING_START = "<!-- snip "
OPENING_END = " -->"
CLOSING_MARKER = "<!-- /snip -->"

LINES_OPTION = re.compile(r"lines=(([0-9]+)(?:-([0-9]+))?)")
LANG_OPTION = re.compile(r"lang=([A-Za-z0-9+-]+)")


class SnipsError(Exception):
    """An error that ends the program before anything is written."""


class RegionError(Exception):
    """The reason why one document fails."""


# --- Files -----------------------------------------------------------------

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.write(text)


def files_below(folder, endings):
    """Return the paths of the visible files below folder, in order.

    With endings, only files whose name ends in one of them are returned.
    """
    found = []
    for parent, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for name in names:
            if not name.startswith(".") and (not endings or name.endswith(endings)):
                found.append(os.path.join(parent, name))
    return sorted(found)  # all share the prefix "folder/"


def without_repeats(paths):
    """Keep only the first of several paths that lead to the same file."""
    first = {}
    for path in paths:
        first.setdefault(os.path.abspath(path), path)
    return list(first.values())


def find_documents(docs):
    paths = []
    for doc in docs:
        if os.path.isdir(doc):
            paths += files_below(doc, (DOC_ENDING,))
        elif os.path.exists(doc):
            paths.append(doc)
        else:
            raise SnipsError(f"{doc} does not exist")
    return without_repeats(paths)


def find_sources(folders, endings):
    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipsError(f"source {folder} is not a folder")
        paths += files_below(folder, tuple(endings))
    return without_repeats(paths)


def file_ending(path):
    """Return the ending with its ".", or "" if the file name has none."""
    name = os.path.basename(path)
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


# --- Snippets --------------------------------------------------------------

@dataclass
class Snippet:
    name: str
    path: str
    line: int  # of the first marker
    pieces: list = field(default_factory=list)
    lines: list = field(default_factory=list)  # the finished text

    @property
    def ending(self):
        return file_ending(self.path)


def join_pieces(pieces, gap):
    """Remove the common indentation and put the gap line between the pieces."""
    indents = [len(line) - len(line.lstrip(" "))
               for piece in pieces for line in piece if line.strip(" ")]
    indent = min(indents, default=0)
    result = []
    for number, piece in enumerate(pieces):
        if number > 0:
            result.append(gap)
        result += [line[indent:] if line.strip(" ") else "" for line in piece]
    return result


def collect_from_source(path, text, snippets):
    """Add the snippets of one source file to the dictionary snippets."""
    open_pieces = {}
    for number, line in enumerate(text.split("\n"), 1):
        marker = SOURCE_MARKER.search(line)
        if not marker:
            for piece in open_pieces.values():
                piece.append(line)
            continue
        is_end, name = marker.groups()
        if is_end:
            if name not in open_pieces:
                raise SnipsError(f"{path}:{number}: snippet {name} is not open")
            del open_pieces[name]
            continue
        if name in open_pieces:
            raise SnipsError(f"{path}:{number}: snippet {name} is already open")
        snippet = snippets.setdefault(name, Snippet(name, path, number))
        if snippet.path != path:
            raise SnipsError(f"{path}:{number}: snippet {name} is also in {snippet.path}")
        open_pieces[name] = []
        snippet.pieces.append(open_pieces[name])
    if open_pieces:
        raise SnipsError(f"{path}: snippet {min(open_pieces)} is not closed")


def read_snippets(folders, endings, gap):
    """Return all snippets of the source folders by name."""
    snippets = {}
    for path in find_sources(folders, endings):
        collect_from_source(path, read_text(path), snippets)
    for snippet in snippets.values():
        snippet.lines = join_pieces(snippet.pieces, gap)
    return snippets


# --- Regions of documents --------------------------------------------------

@dataclass
class RegionOptions:
    range_text: str = None  # as written, such as "2-5"
    first: int = None
    last: int = None
    language: str = None
    plain: bool = False
    title: bool = False


def opening_words(line):
    """Return the words of an opening marker, or None for any other line."""
    text = line.strip(" ")
    if not (text.startswith(OPENING_START) and text.endswith(OPENING_END)):
        return None
    inner = text[len(OPENING_START):-len(OPENING_END)]
    return [word for word in inner.split(" ") if word] or None


def is_closing(line):
    return line.strip(" ") == CLOSING_MARKER


def parse_region_options(words):
    options = RegionOptions()
    seen = set()
    for word in words:
        key = word.split("=")[0]
        lines = LINES_OPTION.fullmatch(word)
        lang = LANG_OPTION.fullmatch(word)
        if key in seen or not (lines or lang or word in ("plain", "title")):
            raise RegionError(f"bad option {word}")
        seen.add(key)
        if lines:
            options.range_text = lines[1]
            options.first = int(lines[2])
            options.last = int(lines[3] or lines[2])
        elif lang:
            options.language = lang[1]
        elif word == "plain":
            options.plain = True
        else:
            options.title = True
    return options


def render_region(words, snippets):
    """Return the lines, not yet indented, that an opening marker asks for."""
    name = words[0]
    options = parse_region_options(words[1:])
    if name not in snippets:
        raise RegionError(f"unknown snippet {name}")
    snippet = snippets[name]

    shown = snippet.lines
    if options.range_text is not None:
        if not 1 <= options.first <= options.last <= len(shown):
            raise RegionError(f"bad range {options.range_text}")
        shown = shown[options.first - 1:options.last]

    result = [f"From `{snippet.path}`:", ""] if options.title else []
    if options.plain:
        return result + shown
    language = options.language
    if language is None:
        language = snippet.ending[1:]
    fence = "````" if any("```" in line for line in shown) else "```"
    return result + [fence + language, *shown, fence]


def render_empty(_words):
    """Used instead of render_region for --clear."""
    return []


def indent_like(marker, lines):
    indent = marker[:len(marker) - len(marker.lstrip(" "))]
    return [indent + line if line else "" for line in lines]


def find_closing(lines, start):
    """Return the index of the closing marker of a region that begins at start."""
    for index in range(start, len(lines)):
        if is_closing(lines[index]):
            return index
        if opening_words(lines[index]):
            break
    raise RegionError("not closed")


@dataclass
class DocumentResult:
    path: str
    old_text: str
    new_text: str = ""
    regions: int = 0
    changed: int = 0
    failure: str = None  # "LINE: REASON"


def process_document(path, text, render):
    """Fill the regions of a document; render makes the lines for a marker."""
    result = DocumentResult(path, text)
    lines = text.split("\n")
    new_lines = []
    index = 0
    try:
        while index < len(lines):
            line = lines[index]
            new_lines.append(line)
            if is_closing(line):
                raise RegionError("not opened")
            words = opening_words(line)
            if words:
                content = indent_like(line, render(words))
                closing = find_closing(lines, index + 1)
                result.regions += 1
                result.changed += content != lines[index + 1:closing]
                new_lines += [*content, lines[closing]]
                index = closing
            index += 1
    except RegionError as error:
        result.failure = f"{index + 1}: {error}"
    result.new_text = "\n".join(new_lines)
    return result


# --- Extracted files -------------------------------------------------------

@dataclass
class ExtractPlan:
    folder: str
    files: dict      # file name -> text, for all snippets
    changed: list    # names of files that are new or get another text
    obsolete: list   # names of files that are to be deleted

    def report(self):
        actions = dict.fromkeys(self.changed, "wrote")
        actions.update(dict.fromkeys(self.obsolete, "deleted"))
        return [f"{actions[name]} {os.path.join(self.folder, name)}" for name in sorted(actions)]

    def carry_out(self):
        os.makedirs(self.folder, exist_ok=True)
        for name in self.changed:
            write_text(os.path.join(self.folder, name), self.files[name])
        for name in self.obsolete:
            os.remove(os.path.join(self.folder, name))
        index = "".join(name + "\n" for name in sorted(self.files))
        write_text(os.path.join(self.folder, INDEX_NAME), index)


def check_extract_folder(folder):
    """Make sure that the folder exists or can be made."""
    path = folder
    while path and not os.path.exists(path):
        path = os.path.dirname(path)
    if path and not os.path.isdir(path):
        raise SnipsError(f"{path} is not a folder")


def plan_extract(folder, snippets):
    check_extract_folder(folder)
    files = {snippet.name + snippet.ending: "".join(line + "\n" for line in snippet.lines)
             for snippet in snippets.values()}
    changed = []
    for name, text in files.items():
        path = os.path.join(folder, name)
        if not os.path.exists(path) or read_text(path) != text:
            changed.append(name)
    index = os.path.join(folder, INDEX_NAME)
    old_names = read_text(index).split("\n") if os.path.exists(index) else []
    obsolete = [name for name in dict.fromkeys(old_names)
                if name not in files and os.path.isfile(os.path.join(folder, name))]
    return ExtractPlan(folder, files, changed, obsolete)


# --- The two ways to run ---------------------------------------------------

def list_snippets(snippets, documents):
    """Return the lines of --list; documents maps paths to texts."""
    used = Counter()
    for text in documents.values():
        for line in text.split("\n"):
            words = opening_words(line)
            if words:
                used[words[0]] += 1
    return [f"{name} {snippet.path}:{snippet.line} lines {len(snippet.lines)} used {used[name]}"
            for name, snippet in sorted(snippets.items())]


def write_document(result, backup):
    if backup:
        write_text(result.path + backup, result.old_text)
    write_text(result.path, result.new_text)


def update_documents(options, snippets, documents):
    """Update documents and extracted files; return output lines and exit status."""
    if options.clear:
        render = render_empty
    else:
        def render(words):
            return render_region(words, snippets)

    results = [process_document(path, text, render) for path, text in documents.items()]
    extract = plan_extract(options.extract, snippets) if options.extract else None

    if not options.check:
        for result in results:
            if result.changed and not result.failure:
                write_document(result, options.backup)
        if extract:
            extract.carry_out()

    output = []
    counts = Counter()
    for result in results:
        if result.failure:
            counts["failed"] += 1
            output.append(f"failed {result.path}:{result.failure}")
        elif result.changed:
            counts["updated"] += 1
            if not options.quiet:
                output.append(f"updated {result.path} ({result.changed} of {result.regions})")
        elif result.regions:
            counts["same"] += 1
            if not options.quiet:
                output.append(f"same {result.path}")
    extract_lines = extract.report() if extract else []
    if not options.quiet:
        output += extract_lines
    output.append(f"updated {counts['updated']}, same {counts['same']}, failed {counts['failed']}")

    out_of_date = options.check and (counts["updated"] or extract_lines)
    return output, EXIT_FAILED if counts["failed"] or out_of_date else EXIT_OK


# --- Command line ----------------------------------------------------------

def ending_argument(text):
    if not re.fullmatch(r"\.[A-Za-z0-9._-]+", text):
        raise argparse.ArgumentTypeError(f"wrong ending: {text!r}")
    return text


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(prog="snips", add_help=False, allow_abbrev=False)
    parser.add_argument("docs", nargs="+", metavar="DOC")
    parser.add_argument("--source", action="append", metavar="DIR")
    parser.add_argument("--ext", action="append", default=[], type=ending_argument, metavar="ENDING")
    parser.add_argument("--gap", default="...", metavar="TEXT")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--backup", type=ending_argument, metavar="ENDING")
    parser.add_argument("--extract", metavar="DIR")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--list", action="store_true")
    options = parser.parse_args(arguments)

    conflicts = [("list", "check"), ("list", "clear"), ("list", "backup"), ("list", "extract"),
                 ("list", "quiet"), ("clear", "extract"), ("check", "backup")]
    for one, other in conflicts:
        if getattr(options, one) and getattr(options, other):
            parser.error(f"--{one} and --{other} do not go together")
    options.source = options.source or ["src"]
    return options


def run(options):
    documents = {path: read_text(path) for path in find_documents(options.docs)}
    snippets = {}
    if not options.clear:
        snippets = read_snippets(options.source, options.ext, options.gap)
    if options.list:
        return list_snippets(snippets, documents), EXIT_OK
    return update_documents(options, snippets, documents)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    options = parse_arguments(sys.argv[1:])
    try:
        output, status = run(options)
    except (SnipsError, OSError) as error:
        print(f"snips: {error}", file=sys.stderr)
        return EXIT_FAILED
    for line in output:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main())
