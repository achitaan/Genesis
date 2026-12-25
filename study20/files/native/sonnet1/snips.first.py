#!/usr/bin/env python3
"""snips - keep the code samples in Markdown files equal to the source."""

import os
import re
import sys

MARKER_PATTERN = re.compile(r"\[(/?)snip ([\w-]+)\]")
ENDING_PATTERN = re.compile(r"\.[\w.-]+")
LINES_PATTERN = re.compile(r"lines=([0-9]+)(-([0-9]+))?")
LANG_PATTERN = re.compile(r"lang=([A-Za-z0-9+-]+)")

OPENING_START = "<!-- snip "
OPENING_END = " -->"
CLOSING_MARKER = "<!-- /snip -->"
MANIFEST = ".snips"

VALUE_OPTIONS = ("--source", "--ext", "--gap", "--backup", "--extract")
FLAG_OPTIONS = ("--check", "--clear", "--quiet", "--list")


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class SnipError(Exception):
    """The files or snippets are wrong (exit status 1)."""


# ---------------------------------------------------------------------------
# Command line

class Options:
    def __init__(self):
        self.docs = []
        self.sources = []
        self.endings = []
        self.gap = "..."
        self.check = False
        self.clear = False
        self.backup = None
        self.extract = None
        self.quiet = False
        self.list_only = False

    def set_value(self, name, value):
        if name in ("--ext", "--backup"):
            if ENDING_PATTERN.fullmatch(value) is None:
                raise UsageError("wrong ENDING: " + value)
        if name == "--source":
            self.sources.append(value)
        elif name == "--ext":
            self.endings.append(value)
        elif name == "--gap":
            self.gap = value
        elif name == "--backup":
            self.backup = value
        else:
            self.extract = value

    def set_flag(self, name):
        if name == "--check":
            self.check = True
        elif name == "--clear":
            self.clear = True
        elif name == "--quiet":
            self.quiet = True
        else:
            self.list_only = True

    def validate(self):
        if not self.docs:
            raise UsageError("no DOC")
        if self.list_only and (self.check or self.clear or self.quiet
                               or self.backup is not None
                               or self.extract is not None):
            raise UsageError("--list does not go with these options")
        if self.clear and self.extract is not None:
            raise UsageError("--clear does not go with --extract")
        if self.check and self.backup is not None:
            raise UsageError("--check does not go with --backup")
        if not self.sources:
            self.sources.append("src")


def parse_command_line(args):
    options = Options()
    index = 0
    while index < len(args):
        name = args[index]
        if name in VALUE_OPTIONS:
            if index + 1 >= len(args) or args[index + 1].startswith("-"):
                raise UsageError("missing value for " + name)
            options.set_value(name, args[index + 1])
            index += 2
            continue
        if name in FLAG_OPTIONS:
            options.set_flag(name)
        elif name.startswith("-"):
            raise UsageError("unknown option " + name)
        else:
            options.docs.append(name)
        index += 1
    options.validate()
    return options


# ---------------------------------------------------------------------------
# Files

class TextFile:
    """The lines of a file, and whether the last one ends in a line feed."""

    def __init__(self, path):
        self.path = path
        self.text = read_text(path)
        self.lines = self.text.split("\n")
        self.ended = self.lines[-1] == ""
        if self.ended:
            self.lines.pop()


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError):
        raise SnipError("cannot read " + path)


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def files_below(folder):
    """Relative paths of the files below folder that are not hidden."""
    found = []
    pending = [""]
    while pending:
        prefix = pending.pop()
        directory = folder + "/" + prefix if prefix else folder
        for name in os.listdir(directory):
            if name.startswith("."):
                continue
            full = folder + "/" + prefix + name
            if os.path.isdir(full):
                pending.append(prefix + name + "/")
            elif os.path.isfile(full):
                found.append(prefix + name)
    return sorted(found)


def unique(paths):
    """Drop files that were reached before."""
    result = []
    seen = set()
    for path in paths:
        identity = os.path.abspath(path)
        if identity not in seen:
            seen.add(identity)
            result.append(path)
    return result


def document_paths(docs):
    paths = []
    for doc in docs:
        if os.path.isdir(doc):
            paths += [doc + "/" + name for name in files_below(doc)
                      if name.endswith(".md")]
        elif os.path.isfile(doc):
            paths.append(doc)
        else:
            raise SnipError("no such document: " + doc)
    return unique(paths)


def fits_ending(path, endings):
    if not endings:
        return True
    name = path.split("/")[-1]
    return any(name.endswith(ending) for ending in endings)


def source_paths(folders, endings):
    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipError("not a folder: " + folder)
        paths += [folder + "/" + name for name in files_below(folder)
                  if fits_ending(name, endings)]
    return unique(paths)


def file_ending(path):
    """From the last "." of the file name; a leading "." does not count."""
    name = path.split("/")[-1]
    dot = name.rfind(".")
    if dot <= 0:
        return ""
    return name[dot:]


# ---------------------------------------------------------------------------
# Snippets

class Snippet:
    def __init__(self, name, path, line):
        self.name = name
        self.path = path
        self.line = line      # of the first opening marker
        self.pieces = []      # lists of source lines
        self.lines = []       # the finished text
        self.used = 0

    def build(self, gap):
        """Join the pieces, removing the common indentation."""
        indents = [len(line) - len(line.lstrip(" "))
                   for piece in self.pieces for line in piece
                   if line.strip(" ") != ""]
        indent = min(indents) if indents else 0
        self.lines = []
        for number, piece in enumerate(self.pieces):
            if number > 0:
                self.lines.append(gap)
            for line in piece:
                if line.strip(" ") == "":
                    self.lines.append("")
                else:
                    self.lines.append(line[indent:])


def scan_source(source, snippets):
    """Add the snippets of one source file to snippets."""
    open_pieces = {}    # name -> lines of the piece that is open
    for index, line in enumerate(source.lines):
        match = MARKER_PATTERN.search(line)
        if match is None:
            for piece in open_pieces.values():
                piece.append(line)
            continue
        closing = match.group(1) == "/"
        name = match.group(2)
        where = source.path + ":" + str(index + 1) + ": "
        if closing:
            if name not in open_pieces:
                raise SnipError(where + name + " is not open")
            del open_pieces[name]
            continue
        if name in open_pieces:
            raise SnipError(where + name + " is already open")
        if name not in snippets:
            snippets[name] = Snippet(name, source.path, index + 1)
        elif snippets[name].path != source.path:
            raise SnipError(where + name + " is also in another file")
        piece = []
        snippets[name].pieces.append(piece)
        open_pieces[name] = piece
    for name in open_pieces:
        raise SnipError(source.path + ": " + name + " is not closed")


def load_snippets(options):
    snippets = {}
    paths = source_paths(options.sources, options.endings)
    sources = [TextFile(path) for path in paths]
    for source in sources:
        scan_source(source, snippets)
    for snippet in snippets.values():
        snippet.build(options.gap)
    return snippets


# ---------------------------------------------------------------------------
# Documents

class Failure(Exception):
    """A document that cannot be processed."""

    def __init__(self, line, reason):
        super().__init__(reason)
        self.line = line
        self.reason = reason


def opening_words(line):
    """The words of an opening marker, or an empty list."""
    text = line.strip(" ")
    if not (text.startswith(OPENING_START) and text.endswith(OPENING_END)):
        return []
    middle = text[len(OPENING_START):len(text) - len(OPENING_END)]
    return [word for word in middle.split(" ") if word != ""]


def is_closing(line):
    return line.strip(" ") == CLOSING_MARKER


class Region:
    """What one opening marker asks for."""

    def __init__(self, words):
        self.name = words[0]
        self.range_text = None
        self.first = 0
        self.last = 0
        self.lang = None
        self.plain = False
        self.title = False
        self.bad_word = None
        for word in words[1:]:
            if not self.add_option(word):
                self.bad_word = word
                break

    def add_option(self, word):
        """Take one option; False if it is wrong or repeated."""
        lines = LINES_PATTERN.fullmatch(word)
        lang = LANG_PATTERN.fullmatch(word)
        if lines is not None and self.range_text is None:
            self.range_text = word[len("lines="):]
            self.first = int(lines.group(1))
            if lines.group(3) is None:
                self.last = self.first
            else:
                self.last = int(lines.group(3))
        elif lang is not None and self.lang is None:
            self.lang = lang.group(1)
        elif word == "plain" and not self.plain:
            self.plain = True
        elif word == "title" and not self.title:
            self.title = True
        else:
            return False
        return True

    def shown_lines(self, snippets, number):
        """The lines of the snippet to show, checking the marker."""
        if self.bad_word is not None:
            raise Failure(number, "bad option " + self.bad_word)
        if self.name not in snippets:
            raise Failure(number, "unknown snippet " + self.name)
        lines = snippets[self.name].lines
        if self.range_text is None:
            return lines
        if not 1 <= self.first <= self.last <= len(lines):
            raise Failure(number, "bad range " + self.range_text)
        return lines[self.first - 1:self.last]

    def render(self, snippet, lines, indent):
        body = []
        if self.title:
            body += ["From `" + snippet.path + "`:", ""]
        if self.plain:
            body += lines
        else:
            fence = "```"
            if any("```" in line for line in lines):
                fence = "````"
            lang = self.lang
            if lang is None:
                lang = file_ending(snippet.path)[1:]
            body.append(fence + lang)
            body += lines
            body.append(fence)
        return [indent + line if line != "" else "" for line in body]


class Rewrite:
    """The new lines of a document and how many regions there are."""

    def __init__(self):
        self.lines = []
        self.regions = 0
        self.changed = 0


def closing_line(lines, start):
    """Index of the closing marker of the region opened at start."""
    for index in range(start + 1, len(lines)):
        if is_closing(lines[index]):
            return index
        if opening_words(lines[index]):
            break
    raise Failure(start + 1, "not closed")


def rewrite_document(lines, snippets, clear):
    result = Rewrite()
    index = 0
    while index < len(lines):
        line = lines[index]
        words = opening_words(line)
        if not words:
            if is_closing(line):
                raise Failure(index + 1, "not opened")
            result.lines.append(line)
            index += 1
            continue
        new = []
        if not clear:
            region = Region(words)
            shown = region.shown_lines(snippets, index + 1)
            indent = line[:len(line) - len(line.lstrip(" "))]
            new = region.render(snippets[region.name], shown, indent)
        end = closing_line(lines, index)
        result.regions += 1
        if new != lines[index + 1:end]:
            result.changed += 1
        result.lines.append(line)
        result.lines += new
        result.lines.append(lines[end])
        index = end + 1
    return result


class Report:
    """Prints the outcome and counts what matters for the summary."""

    def __init__(self, quiet):
        self.quiet = quiet
        self.updated = 0
        self.same = 0
        self.failed = 0
        self.extracted = 0

    def note(self, line):
        if not self.quiet:
            print(line)


def process_document(document, snippets, options, report):
    try:
        result = rewrite_document(document.lines, snippets, options.clear)
    except Failure as failure:
        report.failed += 1
        print("failed " + document.path + ":" + str(failure.line) + ": " +
              failure.reason)
        return
    if result.regions == 0:
        return
    if result.changed == 0:
        report.same += 1
        report.note("same " + document.path)
        return
    if not options.check:
        if options.backup is not None:
            write_text(document.path + options.backup, document.text)
        text = "\n".join(result.lines)
        if document.ended:
            text += "\n"
        write_text(document.path, text)
    report.updated += 1
    report.note("updated " + document.path + " (" + str(result.changed) +
                " of " + str(result.regions) + ")")


# ---------------------------------------------------------------------------
# --extract and --list

def check_folder(path):
    """Fail early if path cannot be a folder."""
    while path:
        if os.path.isfile(path):
            raise SnipError(path + " is a file")
        path = os.path.dirname(path)


def old_names(folder):
    """The files listed by an earlier --extract."""
    manifest = folder + "/" + MANIFEST
    if not os.path.isfile(manifest):
        return []
    return [name for name in read_text(manifest).split("\n")
            if name not in ("", ".", "..") and "/" not in name]


def has_contents(path, text):
    if not os.path.isfile(path):
        return False
    with open(path, "rb") as handle:
        return handle.read() == text.encode("utf-8")


def extract_snippets(snippets, previous, options, report):
    folder = options.extract
    contents = {}
    for snippet in snippets.values():
        text = "".join([line + "\n" for line in snippet.lines])
        contents[snippet.name + file_ending(snippet.path)] = text
    if not options.check:
        os.makedirs(folder, exist_ok=True)
    for name in sorted(set(previous) | set(contents)):
        path = folder + "/" + name
        if name in contents:
            if has_contents(path, contents[name]):
                continue
            if not options.check:
                write_text(path, contents[name])
            report.note("wrote " + path)
        elif os.path.isfile(path):
            if not options.check:
                os.remove(path)
            report.note("deleted " + path)
        else:
            continue
        report.extracted += 1
    if not options.check:
        listing = "".join([name + "\n" for name in sorted(contents)])
        write_text(folder + "/" + MANIFEST, listing)


def list_snippets(snippets, documents):
    for document in documents:
        for line in document.lines:
            words = opening_words(line)
            if words and words[0] in snippets:
                snippets[words[0]].used += 1
    for name in sorted(snippets):
        snippet = snippets[name]
        print(name + " " + snippet.path + ":" + str(snippet.line) +
              " lines " + str(len(snippet.lines)) +
              " used " + str(snippet.used))


def run(options):
    # Everything is read and checked before anything is written.
    documents = [TextFile(path) for path in document_paths(options.docs)]
    snippets = {}
    if not options.clear:
        snippets = load_snippets(options)
    if options.list_only:
        list_snippets(snippets, documents)
        return 0
    previous = []
    if options.extract is not None:
        check_folder(options.extract)
        previous = old_names(options.extract)
    report = Report(options.quiet)
    for document in documents:
        process_document(document, snippets, options, report)
    if options.extract is not None:
        extract_snippets(snippets, previous, options, report)
    print("updated " + str(report.updated) + ", same " + str(report.same) +
          ", failed " + str(report.failed))
    if report.failed:
        return 1
    if options.check and (report.updated or report.extracted):
        return 1
    return 0


def main(args):
    try:
        return run(parse_command_line(args))
    except UsageError as error:
        print("snips: " + str(error), file=sys.stderr)
        return 2
    except (SnipError, OSError) as error:
        print("snips: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
