#!/usr/bin/env python3
"""snips - keep the code samples in Markdown files equal to the source."""
import os
import re
import sys
from dataclasses import dataclass, field

SOURCE_MARKER = re.compile(r"\[(/?)snip ([A-Za-z0-9_-]+)\]")
ENDING = re.compile(r"\.[A-Za-z0-9._-]+")
OPENING_PREFIX, OPENING_SUFFIX = "<!-- snip ", " -->"
CLOSING = "<!-- /snip -->"
INDEX_NAME = ".snips"

FLAGS = {"--check", "--clear", "--quiet", "--list"}
VALUED = {"--source", "--ext", "--gap", "--backup", "--extract"}
REPEATABLE = {"--source", "--ext"}


class UsageError(Exception):
    pass


class Failure(Exception):
    """An error that ends the program with status 1 before anything is written."""


class RegionError(Exception):
    def __init__(self, line, reason):
        super().__init__(line, reason)
        self.line = line
        self.reason = reason


@dataclass
class Options:
    docs: list
    sources: list
    exts: list
    gap: str = "..."
    backup: str = None
    extract: str = None
    check: bool = False
    clear: bool = False
    quiet: bool = False
    list_only: bool = False


@dataclass
class Snippet:
    name: str
    path: str
    line: int                  # line of the first marker, from 1
    pieces: list = field(default_factory=list)
    lines: list = field(default_factory=list)


@dataclass
class Region:
    start: int                 # index of the opening marker line
    end: int                   # index of the closing marker line
    indent: str
    words: list                # NAME followed by the options


# ----------------------------------------------------------------- command line

def parse_args(argv):
    values = {}
    docs = []
    docs_closed = False
    args = iter(argv)
    for arg in args:
        if not arg.startswith("-"):
            if docs_closed:
                raise UsageError("the DOCs must stand together")
            docs.append(arg)
            continue
        docs_closed = bool(docs)
        if arg in FLAGS:
            values[arg] = True
        elif arg in VALUED:
            value = next(args, None)
            if value is None or value.startswith("-"):
                raise UsageError("missing value for " + arg)
            if arg in ("--ext", "--backup") and not ENDING.fullmatch(value):
                raise UsageError("wrong ending: " + value)
            if arg in REPEATABLE:
                values.setdefault(arg, []).append(value)
            else:
                values[arg] = value
        else:
            raise UsageError("unknown option " + arg)
    if not docs:
        raise UsageError("no DOC given")
    for first, second in [("--list", "--check"), ("--list", "--clear"),
                          ("--list", "--backup"), ("--list", "--extract"),
                          ("--list", "--quiet"), ("--clear", "--extract"),
                          ("--check", "--backup")]:
        if first in values and second in values:
            raise UsageError(f"{first} cannot be used with {second}")
    return Options(
        docs=docs,
        sources=values.get("--source", ["src"]),
        exts=values.get("--ext", []),
        gap=values.get("--gap", "..."),
        backup=values.get("--backup"),
        extract=values.get("--extract"),
        check="--check" in values,
        clear="--clear" in values,
        quiet="--quiet" in values,
        list_only="--list" in values,
    )


# ----------------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except OSError as e:
        raise Failure(f"cannot read {path}: {e.strerror}")


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def walk_folder(folder, accept):
    """Paths of the files below folder, ordered by their path below it."""
    found = []

    def visit(directory, prefix):
        try:
            entries = list(os.scandir(directory))
        except OSError as e:
            raise Failure(f"cannot read {directory}: {e.strerror}")
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                visit(entry.path, prefix + entry.name + "/")
            elif entry.is_file() and accept(entry.name):
                found.append(prefix + entry.name)

    visit(folder, "")
    return [f"{folder}/{relative}" for relative in sorted(found)]


def unique_files(paths):
    seen = set()
    result = []
    for path in paths:
        key = os.path.realpath(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def find_docs(names):
    paths = []
    for name in names:
        if os.path.isdir(name):
            paths += walk_folder(name, lambda n: n.endswith(".md"))
        elif os.path.isfile(name):
            paths.append(name)
        else:
            raise Failure(f"no such DOC: {name}")
    return unique_files(paths)


def find_sources(folders, exts):
    def accept(name):
        return not exts or name.endswith(tuple(exts))

    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise Failure(f"source is not a folder: {folder}")
        paths += walk_folder(folder, accept)
    return unique_files(paths)


def extension(path):
    name = os.path.basename(path)
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


# -------------------------------------------------------------------- snippets

def scan_source(path, lines, snippets):
    open_snippets = {}          # name -> lines of the piece being read
    for number, line in enumerate(lines, 1):
        marker = SOURCE_MARKER.search(line)
        if not marker:
            for piece in open_snippets.values():
                piece.append(line)
            continue
        closing, name = marker.groups()
        where = f"{path}:{number}"
        if closing:
            if name not in open_snippets:
                raise Failure(f"{where}: snippet {name} is not open")
            snippets[name].pieces.append(open_snippets.pop(name))
        else:
            if name in open_snippets:
                raise Failure(f"{where}: snippet {name} is already open")
            snippet = snippets.setdefault(name, Snippet(name, path, number))
            if snippet.path != path:
                raise Failure(f"{where}: snippet {name} is also in {snippet.path}")
            open_snippets[name] = []
    if open_snippets:
        raise Failure(f"{path}: snippet {next(iter(open_snippets))} is never closed")


def join_pieces(pieces, gap):
    """Remove the common indentation and put the gap line between pieces."""
    indents = [len(line) - len(line.lstrip(" "))
               for piece in pieces for line in piece if line.strip(" ")]
    cut = min(indents, default=0)
    result = []
    for index, piece in enumerate(pieces):
        if index:
            result.append(gap)
        result += [line[cut:] if line.strip(" ") else "" for line in piece]
    return result


def load_snippets(options):
    snippets = {}
    for path in find_sources(options.sources, options.exts):
        scan_source(path, split_lines(read_text(path)), snippets)
    for snippet in snippets.values():
        snippet.lines = join_pieces(snippet.pieces, options.gap)
    return snippets


# --------------------------------------------------------------------- regions

def opening_words(line):
    """The words of an opening marker, or None if the line is not one."""
    text = line.strip(" ")
    if not (text.startswith(OPENING_PREFIX) and text.endswith(OPENING_SUFFIX)):
        return None
    words = [w for w in text[len(OPENING_PREFIX):-len(OPENING_SUFFIX)].split(" ") if w]
    return words or None


def parse_options(words):
    """Return the options of a marker as a dict; raise ValueError(bad word)."""
    result = {}
    for word in words:
        key, equals, value = word.partition("=")
        if word in ("plain", "title"):
            result_value = True
        elif key == "lines" and equals and re.fullmatch(r"[0-9]+(-[0-9]+)?", value):
            result_value = value
        elif key == "lang" and equals and re.fullmatch(r"[A-Za-z0-9+-]+", value):
            result_value = value
        else:
            raise ValueError(word)
        if key in result:
            raise ValueError(word)
        result[key] = result_value
    return result


def render_region(region, number, snippets):
    """The new lines between the markers of a region."""
    name = region.words[0]
    try:
        options = parse_options(region.words[1:])
    except ValueError as e:
        raise RegionError(number, f"bad option {e.args[0]}")
    snippet = snippets.get(name)
    if snippet is None:
        raise RegionError(number, f"unknown snippet {name}")
    lines = snippet.lines
    if "lines" in options:
        first, dash, last = options["lines"].partition("-")
        first = int(first)
        last = int(last) if dash else first
        if not 1 <= first <= last <= len(lines):
            raise RegionError(number, f"bad range {options['lines']}")
        lines = lines[first - 1:last]
    block = []
    if "title" in options:
        block += [f"From `{snippet.path}`:", ""]
    if "plain" in options:
        block += lines
    else:
        fence = "````" if any("```" in line for line in lines) else "```"
        language = options.get("lang", extension(snippet.path)[1:])
        block += [fence + language, *lines, fence]
    return [region.indent + line if line else "" for line in block]


def process_document(lines, snippets, clear):
    """Return (new lines, number of regions, number of regions that change).

    Raises RegionError for the first problem from the top of the document.
    """
    result = []
    total = changed = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        words = opening_words(line)
        if words is None:
            if line.strip(" ") == CLOSING:
                raise RegionError(i + 1, "not opened")
            result.append(line)
            i += 1
            continue
        end = i + 1
        while (end < len(lines) and lines[end].strip(" ") != CLOSING
               and opening_words(lines[end]) is None):
            end += 1
        closed = end < len(lines) and lines[end].strip(" ") == CLOSING
        indent = line[:len(line) - len(line.lstrip(" "))]
        region = Region(i, end, indent, words)
        # The checks of the opening marker come before "not closed".
        new = [] if clear else render_region(region, i + 1, snippets)
        if not closed:
            raise RegionError(i + 1, "not closed")
        total += 1
        changed += new != lines[i + 1:end]
        result += [line, *new, lines[end]]
        i = end + 1
    return result, total, changed


# --------------------------------------------------------------------- extract

def check_extract_folder(folder):
    path = folder
    while path and not os.path.exists(path):
        path = os.path.dirname(path)
    if path and not os.path.isdir(path):
        raise Failure(f"{path} is a file, cannot extract to {folder}")


def plan_extract(folder, snippets):
    """Return (files to write, names to delete, index text, output lines)."""
    wanted = {s.name + extension(s.path): "".join(line + "\n" for line in s.lines)
              for s in snippets.values()}
    index = os.path.join(folder, INDEX_NAME)
    old = split_lines(read_text(index)) if os.path.isfile(index) else []
    stale = {name for name in old
             if name not in wanted and name not in ("", ".", "..") and "/" not in name
             and os.path.isfile(os.path.join(folder, name))}
    writes = {}
    for name, text in wanted.items():
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            raise Failure(f"{path} is a folder")
        if not os.path.isfile(path) or read_text(path) != text:
            writes[name] = text
    messages = [f"{'wrote' if name in writes else 'deleted'} {folder}/{name}"
                for name in sorted(stale | set(writes))]
    index_text = "".join(name + "\n" for name in sorted(wanted))
    return writes, stale, index_text, messages


def apply_extract(folder, writes, stale, index_text):
    os.makedirs(folder, exist_ok=True)
    for name in stale:
        os.remove(os.path.join(folder, name))
    for name, text in writes.items():
        write_text(os.path.join(folder, name), text)
    write_text(os.path.join(folder, INDEX_NAME), index_text)


# -------------------------------------------------------------------- commands

def list_snippets(options):
    docs = find_docs(options.docs)
    snippets = load_snippets(options)
    used = {}
    for path in docs:
        for line in split_lines(read_text(path)):
            words = opening_words(line)
            if words:
                used[words[0]] = used.get(words[0], 0) + 1
    for name in sorted(snippets):
        s = snippets[name]
        print(f"{name} {s.path}:{s.line} lines {len(s.lines)} used {used.get(name, 0)}")
    return 0


def update_documents(options):
    paths = find_docs(options.docs)
    if options.extract is not None:
        check_extract_folder(options.extract)
    snippets = {} if options.clear else load_snippets(options)
    documents = [(path, read_text(path)) for path in paths]
    extract = None
    if options.extract is not None:
        extract = plan_extract(options.extract, snippets)

    counts = {"updated": 0, "same": 0, "failed": 0}
    for path, text in documents:
        try:
            new_lines, total, changed = process_document(
                split_lines(text), snippets, options.clear)
        except RegionError as e:
            counts["failed"] += 1
            print(f"failed {path}:{e.line}: {e.reason}")
            continue
        if not total:
            continue
        if changed:
            counts["updated"] += 1
            if not options.check:
                if options.backup:
                    write_text(path + options.backup, text)
                ending = "\n" if text.endswith("\n") else ""
                write_text(path, "\n".join(new_lines) + ending)
            message = f"updated {path} ({changed} of {total})"
        else:
            counts["same"] += 1
            message = f"same {path}"
        if not options.quiet:
            print(message)

    extract_changes = False
    if extract:
        writes, stale, index_text, messages = extract
        if not options.check:
            apply_extract(options.extract, writes, stale, index_text)
        extract_changes = bool(messages)
        if not options.quiet:
            for message in messages:
                print(message)

    print(", ".join(f"{key} {value}" for key, value in counts.items()))
    if counts["failed"]:
        return 1
    if options.check and (counts["updated"] or extract_changes):
        return 1
    return 0


def main(argv):
    try:
        options = parse_args(argv)
        if options.list_only:
            return list_snippets(options)
        return update_documents(options)
    except UsageError as e:
        print(f"snips: {e}", file=sys.stderr)
        return 2
    except (Failure, OSError) as e:
        print(f"snips: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
