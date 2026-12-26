#!/usr/bin/env python3
"""snips - keep the code samples in Markdown files equal to the source."""

import os
import re
import sys
from dataclasses import dataclass, field

ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}
MARKER = re.compile(r"\[(/?)snip ([A-Za-z0-9_-]+)\]")
ENDING = re.compile(r"\.[A-Za-z0-9._-]+")
OPENING = "<!-- snip "
OPENING_END = " -->"
CLOSING = "<!-- /snip -->"
MANIFEST = ".snips"


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class SnipsError(Exception):
    """Something else is wrong (exit status 1)."""


# ---------------------------------------------------------------- command line

FLAGS = ("--check", "--clear", "--quiet", "--list")
VALUES = ("--source", "--ext", "--gap", "--backup", "--extract")
REPEATABLE = ("--source", "--ext")


def parse_command_line(argv):
    """Return (options, documents)."""
    options = {name: [] for name in REPEATABLE}
    documents = []
    words = iter(argv)
    for word in words:
        if not word.startswith("-"):
            documents.append(word)
        elif word in FLAGS:
            options[word] = True
        elif word in VALUES:
            value = next(words, None)
            if value is None or value.startswith("-"):
                raise UsageError(f"{word} needs a value")
            if word in ("--ext", "--backup") and not ENDING.fullmatch(value):
                raise UsageError(f"bad ending {value!r}")
            if word in REPEATABLE:
                options[word].append(value)
            else:
                options[word] = value
        else:
            raise UsageError(f"unknown option {word}")

    if not documents:
        raise UsageError("no DOC")
    clashes = [("--list", other) for other in
               ("--check", "--clear", "--backup", "--extract", "--quiet")]
    clashes += [("--clear", "--extract"), ("--check", "--backup")]
    for first, second in clashes:
        if first in options and second in options:
            raise UsageError(f"{first} and {second} exclude each other")
    return options, documents


# ---------------------------------------------------------------- files

@dataclass
class TextFile:
    path: str
    lines: list
    final_newline: bool

    def text(self, lines=None):
        lines = self.lines if lines is None else lines
        return "\n".join(lines) + ("\n" if self.final_newline else "")


def read_text(path):
    with open(path, newline="", **ENCODING) as file:
        return file.read()


def read_file(path):
    lines = read_text(path).split("\n")
    final_newline = lines[-1] == ""
    if final_newline:
        lines.pop()
    return TextFile(path, lines, final_newline)


def write_text(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="", **ENCODING) as file:
        file.write(text)


def files_below(folder, endings):
    """Paths below folder that fit one of the endings (any if none), sorted."""
    found = []
    for parent, subfolders, names in os.walk(folder):
        subfolders[:] = [d for d in subfolders if not d.startswith(".")]
        for name in names:
            path = os.path.join(parent, name)
            if (not name.startswith(".") and os.path.isfile(path)
                    and (not endings or name.endswith(tuple(endings)))):
                found.append(os.path.relpath(path, folder))
    return [f"{folder}/{relative}" for relative in sorted(found)]


def each_once(paths):
    unique = {}
    for path in paths:
        unique.setdefault(os.path.realpath(path), path)
    return list(unique.values())


def read_documents(documents):
    paths = []
    for entry in documents:
        if os.path.isdir(entry):
            paths += files_below(entry, [".md"])
        elif os.path.isfile(entry):
            paths.append(entry)
        else:
            raise SnipsError(f"{entry} does not exist")
    return [read_file(path) for path in each_once(paths)]


def read_sources(folders, endings):
    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipsError(f"{folder} is not a folder")
        paths += files_below(folder, endings)
    return [read_file(path) for path in each_once(paths)]


# ---------------------------------------------------------------- snippets

@dataclass
class Snippet:
    name: str
    path: str
    line: int  # of the first marker
    pieces: list = field(default_factory=list)
    lines: list = None  # the text, set once all pieces are read

    @property
    def ending(self):
        name = os.path.basename(self.path)
        dot = name.rfind(".")
        return name[dot:] if dot > 0 else ""


def snippet_text(pieces, gap):
    """Join the pieces and remove their common indentation."""
    indents = [len(line) - len(line.lstrip(" "))
               for piece in pieces for line in piece if line.strip(" ")]
    indent = min(indents, default=0)
    text = []
    for number, piece in enumerate(pieces):
        if number:
            text.append(gap)
        text += [line[indent:] if line.strip(" ") else "" for line in piece]
    return text


def find_snippets(sources, gap):
    """Return {name: Snippet} of all source files."""
    snippets = {}
    for source in sources:
        open_pieces = {}  # name -> the lines collected so far
        for number, line in enumerate(source.lines, 1):
            marker = MARKER.search(line)
            if not marker:
                for piece in open_pieces.values():
                    piece.append(line)
                continue
            closing, name = marker.groups()
            where = f"{source.path}:{number}"
            if closing:
                if name not in open_pieces:
                    raise SnipsError(f"{where}: snippet {name} is not open")
                snippets[name].pieces.append(open_pieces.pop(name))
            else:
                if name in open_pieces:
                    raise SnipsError(f"{where}: snippet {name} is open already")
                snippet = snippets.setdefault(
                    name, Snippet(name, source.path, number))
                if snippet.path != source.path:
                    raise SnipsError(
                        f"{where}: snippet {name} is also in {snippet.path}")
                open_pieces[name] = []
        if open_pieces:
            raise SnipsError(
                f"{source.path}: snippet {next(iter(open_pieces))} is not closed")
    for snippet in snippets.values():
        snippet.lines = snippet_text(snippet.pieces, gap)
    return snippets


# ---------------------------------------------------------------- regions

class DocumentError(Exception):
    def __init__(self, line, reason):
        super().__init__(line, reason)
        self.line, self.reason = line, reason


def opening_words(line):
    """The words of an opening marker, or None for any other line."""
    text = line.strip(" ")
    if not (text.startswith(OPENING) and text.endswith(OPENING_END)):
        return None
    words = text[len(OPENING):-len(OPENING_END)].split(" ")
    return [w for w in words if w] or None


def is_closing(line):
    return line.strip(" ") == CLOSING


OPTION_FORMS = {
    "lines": re.compile(r"lines=([0-9]+(?:-[0-9]+)?)"),
    "lang": re.compile(r"lang=([A-Za-z0-9+-]+)"),
    "plain": re.compile("(plain)"),
    "title": re.compile("(title)"),
}


def parse_options(words, line):
    options = {}
    for word in words:
        for key, form in OPTION_FORMS.items():
            found = form.fullmatch(word)
            if found and key not in options:
                options[key] = found.group(1)
                break
        else:
            raise DocumentError(line, f"bad option {word}")
    return options


def render(snippets, words, line):
    """The new lines of a region, without indentation."""
    name = words[0]
    options = parse_options(words[1:], line)
    if name not in snippets:
        raise DocumentError(line, f"unknown snippet {name}")
    snippet = snippets[name]
    body = snippet.lines
    if "lines" in options:
        first, dash, last = options["lines"].partition("-")
        first, last = int(first), int(last if dash else first)
        if not 1 <= first <= last <= len(body):
            raise DocumentError(line, f"bad range {options['lines']}")
        body = body[first - 1:last]
    result = []
    if "title" in options:
        result += [f"From `{snippet.path}`:", ""]
    if "plain" in options:
        return result + body
    fence = "`" * (4 if any("```" in text for text in body) else 3)
    language = options.get("lang", snippet.ending[1:])
    return result + [fence + language] + body + [fence]


def find_regions(lines):
    """Yield (opening index, closing index or None, words) from the top."""
    index = 0
    while index < len(lines):
        words = opening_words(lines[index])
        if words:
            end = index + 1
            while (end < len(lines) and not is_closing(lines[end])
                   and not opening_words(lines[end])):
                end += 1
            closed = end < len(lines) and is_closing(lines[end])
            yield index, end if closed else None, words
            index = end + 1 if closed else end
        elif is_closing(lines[index]):
            yield None, index, None
            index += 1
        else:
            index += 1


def process(document, snippets):
    """Return (new lines, regions changed, regions).

    With snippets None the regions are emptied.
    """
    lines = document.lines
    result, copied = [], 0
    changed = total = 0
    for start, end, words in find_regions(lines):
        if start is None:
            raise DocumentError(end + 1, "not opened")
        new = [] if snippets is None else render(snippets, words, start + 1)
        if end is None:
            raise DocumentError(start + 1, "not closed")
        margin = lines[start][:len(lines[start]) - len(lines[start].lstrip(" "))]
        new = [margin + text if text else "" for text in new]
        total += 1
        changed += new != lines[start + 1:end]
        result += lines[copied:start + 1] + new
        copied = end
    return result + lines[copied:], changed, total


# ---------------------------------------------------------------- actions

def list_snippets(snippets, documents):
    used = {}
    for document in documents:
        for line in document.lines:
            words = opening_words(line)
            if words:
                used[words[0]] = used.get(words[0], 0) + 1
    for name in sorted(snippets):
        snippet = snippets[name]
        print(f"{name} {snippet.path}:{snippet.line} lines "
              f"{len(snippet.lines)} used {used.get(name, 0)}")


def plan_extract(folder, snippets):
    """Return (files to write as {name: text}, names to delete)."""
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise SnipsError(f"{folder} is a file")
    files = {name + s.ending: "".join(line + "\n" for line in s.lines)
             for name, s in snippets.items()}
    manifest = f"{folder}/{MANIFEST}"
    old = read_text(manifest).split("\n") if os.path.isfile(manifest) else []
    stale = {name for name in old
             if name and name not in files
             and os.path.isfile(f"{folder}/{name}")}
    return files, stale


def extract(folder, files, stale, check, quiet):
    """Carry out the plan; return whether anything differs."""
    if not check:
        os.makedirs(folder, exist_ok=True)
    differs = False
    for name in sorted(set(files) | stale):
        path = f"{folder}/{name}"
        if name in stale:
            verb = "deleted"
            if not check:
                os.remove(path)
        elif os.path.isfile(path) and read_text(path) == files[name]:
            continue
        else:
            verb = "wrote"
            if not check:
                write_text(path, files[name])
        differs = True
        if not quiet:
            print(f"{verb} {path}")
    if not check:
        manifest = "".join(name + "\n" for name in sorted(files))
        write_text(f"{folder}/{MANIFEST}", manifest)
    return differs


def run(argv):
    options, names = parse_command_line(argv)
    check, quiet = "--check" in options, "--quiet" in options
    documents = read_documents(names)
    snippets = None
    if "--clear" not in options:
        sources = read_sources(options["--source"] or ["src"], options["--ext"])
        snippets = find_snippets(sources, options.get("--gap", "..."))
    if "--list" in options:
        list_snippets(snippets, documents)
        return 0
    folder = options.get("--extract")
    extraction = plan_extract(folder, snippets) if folder is not None else None

    totals = {"updated": 0, "same": 0, "failed": 0}
    for document in documents:
        try:
            lines, changed, regions = process(document, snippets)
        except DocumentError as error:
            totals["failed"] += 1
            print(f"failed {document.path}:{error.line}: {error.reason}")
            continue
        if not regions:
            continue
        if not changed:
            totals["same"] += 1
            message = f"same {document.path}"
        else:
            totals["updated"] += 1
            message = f"updated {document.path} ({changed} of {regions})"
            if not check:
                if "--backup" in options:
                    write_text(document.path + options["--backup"],
                               document.text())
                write_text(document.path, document.text(lines))
        if not quiet:
            print(message)

    differs = False
    if extraction:
        differs = extract(folder, *extraction, check, quiet)
    print(", ".join(f"{key} {value}" for key, value in totals.items()))
    stale = check and (totals["updated"] or differs)
    return 1 if totals["failed"] or stale else 0


def main(argv):
    sys.stdout.reconfigure(newline="\n", **ENCODING)
    try:
        return run(argv)
    except UsageError as error:
        print(f"snips: {error}", file=sys.stderr)
        return 2
    except (SnipsError, OSError) as error:
        print(f"snips: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
