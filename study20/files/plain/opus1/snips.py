#!/usr/bin/env python3
"""snips - keep the code samples in Markdown files equal to the source.

All sources and documents are read first. The sources give the snippets by
name; each document is then rendered to its new text or to the reason why it
fails. Only after that is anything written.
"""

import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 2

DEFAULT_SOURCE = "src"
DEFAULT_GAP = "..."
DOCUMENT_ENDING = ".md"
EXTRACT_INDEX = ".snips"


class UsageError(Exception):
    """The command line is wrong."""


class SnipsError(Exception):
    """The program cannot go on; nothing has been written."""


class DocumentError(Exception):
    """A document fails, for the reason found at a line (counted from 1)."""

    def __init__(self, line_number, reason):
        super().__init__(reason)
        self.line_number = line_number
        self.reason = reason


# === Command line ===

FLAG, VALUE, REPEATED = "flag", "value", "repeated"

OPTIONS = {
    "--source": REPEATED,
    "--ext": REPEATED,
    "--gap": VALUE,
    "--check": FLAG,
    "--clear": FLAG,
    "--backup": VALUE,
    "--extract": VALUE,
    "--quiet": FLAG,
    "--list": FLAG,
}
EXCLUSIONS = {
    "--list": ["--check", "--clear", "--backup", "--extract", "--quiet"],
    "--clear": ["--extract"],
    "--check": ["--backup"],
}
FILE_ENDING = re.compile(r"\.[A-Za-z0-9._-]+")


@dataclass
class Request:
    docs: list
    sources: list
    endings: list  # empty: all source files
    gap: str
    check: bool
    clear: bool
    backup: str  # None: no backup
    extract: str  # None: no extraction
    quiet: bool
    list: bool


def read_arguments(args):
    """Return the option values and the DOCs, which must stand together."""
    values = {name: [] if kind == REPEATED else None for name, kind in OPTIONS.items()}
    docs = []
    docs_end = None
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if not arg.startswith("-"):
            if docs and index != docs_end + 1:
                raise UsageError(f"DOC {arg} is apart from the others")
            docs.append(arg)
            docs_end = index
            continue
        kind = OPTIONS.get(arg)
        if kind is None:
            raise UsageError(f"unknown option {arg}")
        if kind == FLAG:
            values[arg] = True
            continue
        if index == len(args) or args[index].startswith("-"):
            raise UsageError(f"{arg} needs a value")
        if kind == REPEATED:
            values[arg].append(args[index])
        else:
            values[arg] = args[index]
        index += 1
    return values, docs


def parse_request(args):
    options, docs = read_arguments(args)
    if not docs:
        raise UsageError("no DOC given")
    given = {name for name, value in options.items() if value not in (None, [])}
    for name, excluded in EXCLUSIONS.items():
        for other in excluded:
            if name in given and other in given:
                raise UsageError(f"{name} and {other} exclude each other")
    endings = list(options["--ext"])
    if options["--backup"] is not None:
        endings.append(options["--backup"])
    for ending in endings:
        if not FILE_ENDING.fullmatch(ending):
            raise UsageError(f"wrong ENDING {ending}")
    return Request(
        docs=docs,
        sources=options["--source"] or [DEFAULT_SOURCE],
        endings=options["--ext"],
        gap=DEFAULT_GAP if options["--gap"] is None else options["--gap"],
        check=bool(options["--check"]),
        clear=bool(options["--clear"]),
        backup=options["--backup"],
        extract=options["--extract"],
        quiet=bool(options["--quiet"]),
        list=bool(options["--list"]),
    )


# === Files ===

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        return file.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.write(text)


def split_lines(text):
    """Split at line feeds only; the last line may lack its line feed."""
    lines = text.split("\n")
    return lines if lines[-1] else lines[:-1]


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def file_ending(path):
    """Return the ending of a file name with its ".", or an empty text."""
    name = os.path.basename(path)
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


def files_below(folder, prefix=""):
    """Yield the paths, relative to the first folder, of the files that are not hidden."""
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                yield from files_below(entry.path, f"{prefix}{entry.name}/")
            elif entry.is_file():
                yield prefix + entry.name


def list_folder(folder, endings):
    """Return the sorted paths of the files below folder; no endings means all files."""
    return [f"{folder}/{relative}" for relative in sorted(files_below(folder))
            if not endings or relative.endswith(tuple(endings))]


def find_documents(docs):
    paths = []
    for doc in docs:
        if os.path.isdir(doc):
            paths += list_folder(doc, [DOCUMENT_ENDING])
        elif os.path.exists(doc):
            paths.append(doc)
        else:
            raise SnipsError(f"{doc} does not exist")
    return list(dict.fromkeys(paths))


def find_sources(folders, endings):
    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipsError(f"{folder} is not a folder")
        paths += list_folder(folder, endings)
    return list(dict.fromkeys(paths))


# === Snippets ===

SNIPPET_MARKER = re.compile(r"\[(/?)snip ([A-Za-z0-9_-]+)\]")


@dataclass
class Snippet:
    name: str
    path: str
    line_number: int  # of its first marker
    pieces: list = field(default_factory=list)  # lists of lines as in the source
    lines: list = None  # its text, set when all pieces are known


def collect_snippets(paths, gap):
    """Read the source files and return their snippets by name."""
    snippets = {}
    for path in paths:
        collect_from_file(path, split_lines(read_text(path)), snippets)
    for snippet in snippets.values():
        snippet.lines = join_pieces(snippet.pieces, gap)
    return snippets


def collect_from_file(path, lines, snippets):
    open_snippets = {}  # name -> line number of the marker
    for number, line in enumerate(lines, 1):
        marker = SNIPPET_MARKER.search(line)
        if not marker:
            for name in open_snippets:
                snippets[name].pieces[-1].append(line)
            continue
        is_end, name = marker.groups()
        if is_end:
            if name not in open_snippets:
                raise SnipsError(f"{path}:{number}: snippet {name} is not open")
            del open_snippets[name]
            continue
        if name in open_snippets:
            raise SnipsError(f"{path}:{number}: snippet {name} is already open")
        snippet = snippets.setdefault(name, Snippet(name, path, number))
        if snippet.path != path:
            raise SnipsError(f"{path}:{number}: snippet {name} is also in {snippet.path}")
        snippet.pieces.append([])
        open_snippets[name] = number
    for name, number in open_snippets.items():
        raise SnipsError(f"{path}:{number}: snippet {name} has no end")


def join_pieces(pieces, gap):
    """Return the lines of a snippet without their common indentation."""
    indent = min((count_indent(line) for piece in pieces for line in piece
                  if not is_blank(line)), default=0)
    lines = []
    for index, piece in enumerate(pieces):
        if index > 0:
            lines.append(gap)
        lines += ["" if is_blank(line) else line[indent:] for line in piece]
    return lines


def is_blank(line):
    return not line.strip(" ")


def count_indent(line):
    return len(line) - len(line.lstrip(" "))


# === Documents ===

OPENING_MARKER = re.compile(r"( *)<!-- snip (.*[^ ].*) --> *")
CLOSING_MARKER = "<!-- /snip -->"
LINES_OPTION = re.compile(r"lines=(([0-9]+)(?:-([0-9]+))?)")
LANG_OPTION = re.compile(r"lang=([A-Za-z0-9+-]+)")
FENCE = "```"
LONG_FENCE = "````"


@dataclass
class OpeningMarker:
    indent: str
    name: str
    options: list  # words, not checked yet


@dataclass
class RegionOptions:
    range_text: str = None  # as written; None: all lines
    first: int = None
    last: int = None
    language: str = None  # None: after the source file
    plain: bool = False
    title: bool = False


@dataclass
class Rendering:
    """The new text of a document."""
    text: str
    regions: int = 0
    changed: int = 0


def parse_opening_marker(line):
    match = OPENING_MARKER.fullmatch(line)
    if not match:
        return None
    name, *options = [word for word in match[2].split(" ") if word]
    return OpeningMarker(match[1], name, options)


def is_closing_marker(line):
    return line.strip(" ") == CLOSING_MARKER


def render_document(text, render_region):
    """Replace all regions by the lines that render_region gives for their markers.

    render_region raises ValueError with the reason if a marker is wrong.
    """
    old_lines = text.split("\n")
    new_lines = []
    rendering = Rendering(text)
    index = 0
    while index < len(old_lines):
        line = old_lines[index]
        index += 1
        new_lines.append(line)
        if is_closing_marker(line):
            raise DocumentError(index, "not opened")
        marker = parse_opening_marker(line)
        if marker is None:
            continue
        try:
            region = render_region(marker)
        except ValueError as error:
            raise DocumentError(index, str(error)) from error
        end = find_region_end(old_lines, index)
        if end is None:
            raise DocumentError(index, "not closed")
        new_lines += [*region, old_lines[end]]
        rendering.regions += 1
        rendering.changed += region != old_lines[index:end]
        index = end + 1
    rendering.text = "\n".join(new_lines)
    return rendering


def find_region_end(lines, start):
    """Return the index of the closing marker, None if there is none in time."""
    for index in range(start, len(lines)):
        if is_closing_marker(lines[index]):
            return index
        if parse_opening_marker(lines[index]):
            return None
    return None


def render_empty_region(_marker):
    return []


def snippet_renderer(snippets):
    """Return a function that renders the region of an opening marker."""
    def render(marker):
        options = parse_region_options(marker.options)
        snippet = snippets.get(marker.name)
        if snippet is None:
            raise ValueError(f"unknown snippet {marker.name}")
        lines = snippet_region(snippet, options)
        return [marker.indent + line if line else line for line in lines]
    return render


def parse_region_options(words):
    options = RegionOptions()
    seen = set()
    for word in words:
        key = word.partition("=")[0]
        lines_match = LINES_OPTION.fullmatch(word)
        lang_match = LANG_OPTION.fullmatch(word)
        if key in seen or not (lines_match or lang_match or word in ("plain", "title")):
            raise ValueError(f"bad option {word}")
        seen.add(key)
        if lines_match:
            options.range_text, first, last = lines_match.groups()
            options.first, options.last = int(first), int(last or first)
        elif lang_match:
            options.language = lang_match[1]
        elif word == "plain":
            options.plain = True
        else:
            options.title = True
    return options


def snippet_region(snippet, options):
    """Return the lines, not indented, that show a snippet in a document."""
    lines = snippet.lines
    if options.range_text is not None:
        if not 1 <= options.first <= options.last <= len(lines):
            raise ValueError(f"bad range {options.range_text}")
        lines = lines[options.first - 1:options.last]
    if not options.plain:
        fence = LONG_FENCE if any(FENCE in line for line in lines) else FENCE
        language = options.language
        if language is None:
            language = file_ending(snippet.path)[1:]
        lines = [fence + language, *lines, fence]
    if options.title:
        lines = [f"From `{snippet.path}`:", "", *lines]
    return lines


# === Commands ===

class Report:
    """Prints what is done and remembers what the exit status depends on."""

    def __init__(self, quiet):
        self.quiet = quiet
        self.counts = Counter()

    def add(self, kind, details):
        self.counts[kind] += 1
        if kind == "failed" or not self.quiet:
            print(f"{kind} {details}")

    def print_summary(self):
        print(f"updated {self.counts['updated']}, same {self.counts['same']}, "
              f"failed {self.counts['failed']}")

    @property
    def has_changes(self):
        return any(self.counts[kind] for kind in ("updated", "wrote", "deleted"))


def update_documents(request, documents, render_region, report):
    for path, text in documents.items():
        try:
            rendering = render_document(text, render_region)
        except DocumentError as error:
            report.add("failed", f"{path}:{error.line_number}: {error.reason}")
            continue
        if rendering.changed:
            if not request.check:
                if request.backup is not None:
                    write_text(path + request.backup, text)
                write_text(path, rendering.text)
            report.add("updated", f"{path} ({rendering.changed} of {rendering.regions})")
        elif rendering.regions:
            report.add("same", path)


def extract_snippets(folder, snippets, check, report):
    """Bring the files of the snippets in folder up to date."""
    contents = {snippet.name + file_ending(snippet.path): join_lines(snippet.lines)
                for snippet in snippets.values()}
    index_path = f"{folder}/{EXTRACT_INDEX}"
    old_names = split_lines(read_text(index_path)) if os.path.exists(index_path) else []
    if not check:
        os.makedirs(folder, exist_ok=True)
    for name in sorted({*contents, *old_names}):
        path = f"{folder}/{name}"
        exists = os.path.isfile(path)
        if name in contents:
            if not exists or read_text(path) != contents[name]:
                if not check:
                    write_text(path, contents[name])
                report.add("wrote", path)
        elif exists and "/" not in name:  # never leave the folder
            if not check:
                os.remove(path)
            report.add("deleted", path)
    if not check:
        write_text(index_path, join_lines(sorted(contents)))


def list_snippets(snippets, documents):
    uses = Counter()
    for text in documents.values():
        markers = map(parse_opening_marker, split_lines(text))
        uses.update(marker.name for marker in markers if marker)
    for name, snippet in sorted(snippets.items()):
        print(f"{name} {snippet.path}:{snippet.line_number} "
              f"lines {len(snippet.lines)} used {uses[name]}")


def run(request):
    if request.extract is not None and os.path.isfile(request.extract):
        raise SnipsError(f"{request.extract} is a file")
    documents = {path: read_text(path) for path in find_documents(request.docs)}
    snippets = {}
    if not request.clear:
        paths = find_sources(request.sources, request.endings)
        snippets = collect_snippets(paths, request.gap)

    if request.list:
        list_snippets(snippets, documents)
        return EXIT_OK

    report = Report(request.quiet)
    render_region = render_empty_region if request.clear else snippet_renderer(snippets)
    update_documents(request, documents, render_region, report)
    if request.extract is not None:
        extract_snippets(request.extract, snippets, request.check, report)
    report.print_summary()
    if report.counts["failed"] or request.check and report.has_changes:
        return EXIT_ERROR
    return EXIT_OK


def main(args):
    # Texts may be any bytes, and numbers may have any length.
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)
    try:
        return run(parse_request(args))
    except UsageError as error:
        print(f"snips: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (SnipsError, OSError) as error:
        print(f"snips: {error}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
