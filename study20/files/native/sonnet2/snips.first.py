#!/usr/bin/env python3
"""snips: keep the code samples in Markdown files equal to the source."""
import os
import re
import sys

ENDING_RE = re.compile(r"\.[A-Za-z0-9._-]+")
SOURCE_MARKER_RE = re.compile(r"\[(/?)snip ([A-Za-z0-9_-]+)\]")
LINES_RE = re.compile(r"([0-9]+)(-[0-9]+)?")
LANG_RE = re.compile(r"[A-Za-z0-9+-]+")

OPEN_PREFIX = "<!-- snip "
OPEN_SUFFIX = " -->"
CLOSE_MARKER = "<!-- /snip -->"
LIST_FILE = ".snips"


class UsageError(Exception):
    pass


class SnipError(Exception):
    """An error that ends the program with status 1."""


class Failure(Exception):
    """Why a single document cannot be processed."""

    def __init__(self, line, reason):
        super().__init__(reason)
        self.line = line
        self.reason = reason


class Options:
    def __init__(self):
        self.sources = []
        self.exts = []
        self.gap = "..."
        self.check = False
        self.clear = False
        self.backup = ""
        self.extract = ""
        self.quiet = False
        self.list = False
        self.docs = []


class Snippet:
    def __init__(self, name, path, line):
        self.name = name
        self.path = path
        self.line = line
        self.pieces = []
        self.lines = []


class Document:
    def __init__(self, path, text):
        self.path = path
        self.text = text
        self.lines = split_lines(text)


# ---- command line -----------------------------------------------------------

def parse_args(args):
    opts = Options()
    positions = []
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--check":
            opts.check = True
        elif arg == "--clear":
            opts.clear = True
        elif arg == "--quiet":
            opts.quiet = True
        elif arg == "--list":
            opts.list = True
        elif arg in ("--source", "--ext", "--gap", "--backup", "--extract"):
            if i >= len(args) or args[i].startswith("-"):
                raise UsageError("missing value for " + arg)
            value = args[i]
            i += 1
            if arg == "--source":
                opts.sources.append(value)
            elif arg == "--gap":
                opts.gap = value
            elif arg == "--extract":
                if value == "":
                    raise UsageError("empty folder name")
                opts.extract = value
            else:
                if ENDING_RE.fullmatch(value) is None:
                    raise UsageError("bad ending " + value)
                if arg == "--ext":
                    opts.exts.append(value)
                else:
                    opts.backup = value
        elif arg.startswith("-"):
            raise UsageError("unknown option " + arg)
        else:
            positions.append(i - 1)
            opts.docs.append(arg)
    check_combinations(opts, positions)
    if not opts.sources:
        opts.sources = ["src"]
    return opts


def check_combinations(opts, positions):
    if not opts.docs:
        raise UsageError("no DOC given")
    if positions[-1] - positions[0] != len(positions) - 1:
        raise UsageError("the DOCs must stand together")
    if opts.list and (opts.check or opts.clear or opts.backup or opts.extract or opts.quiet):
        raise UsageError("--list cannot be combined with this option")
    if opts.clear and opts.extract:
        raise UsageError("--clear cannot be combined with --extract")
    if opts.check and opts.backup:
        raise UsageError("--check cannot be combined with --backup")


# ---- files ------------------------------------------------------------------

def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except OSError:
        raise SnipError("cannot read " + path)


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def walk_folder(folder):
    """The paths below folder, relative to it, sorted; hidden names are left out."""
    found = []
    pending = [""]
    while pending:
        rel = pending.pop()
        here = os.path.join(folder, rel) if rel else folder
        for name in os.listdir(here):
            if name.startswith("."):
                continue
            child = rel + "/" + name if rel else name
            full = os.path.join(folder, child)
            if os.path.isdir(full):
                if not os.path.islink(full):
                    pending.append(child)
            elif os.path.isfile(full):
                found.append(child)
    found.sort()
    return found


def add_once(paths, seen, path):
    key = os.path.realpath(path)
    if key not in seen:
        seen.add(key)
        paths.append(path)


def find_documents(docs):
    paths = []
    seen = set()
    for doc in docs:
        if os.path.isdir(doc):
            for rel in walk_folder(doc):
                if rel.endswith(".md"):
                    add_once(paths, seen, os.path.join(doc, rel))
        elif os.path.isfile(doc):
            add_once(paths, seen, doc)
        else:
            raise SnipError("no such document: " + doc)
    return paths


def fits_extensions(path, exts):
    if not exts:
        return True
    name = os.path.basename(path)
    for ext in exts:
        if name.endswith(ext):
            return True
    return False


def find_sources(folders, exts):
    paths = []
    seen = set()
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipError("not a folder: " + folder)
        for rel in walk_folder(folder):
            if fits_extensions(rel, exts):
                add_once(paths, seen, os.path.join(folder, rel))
    return paths


# ---- snippets ---------------------------------------------------------------

def scan_source(path, snippets):
    """Add the snippets of one source file to the dictionary snippets."""
    open_pieces = {}
    for number, line in enumerate(split_lines(read_text(path)), 1):
        marker = SOURCE_MARKER_RE.search(line)
        if marker is None:
            for piece in open_pieces.values():
                piece.append(line)
            continue
        closing = marker.group(1) == "/"
        name = marker.group(2)
        where = path + ":" + str(number) + ": "
        if closing:
            if name not in open_pieces:
                raise SnipError(where + "snippet " + name + " is not open")
            snippets[name].pieces.append(open_pieces.pop(name))
        else:
            if name in open_pieces:
                raise SnipError(where + "snippet " + name + " is already open")
            if name not in snippets:
                snippets[name] = Snippet(name, path, number)
            elif snippets[name].path != path:
                raise SnipError(where + "snippet " + name + " is also in " + snippets[name].path)
            open_pieces[name] = []
    for name in open_pieces:
        raise SnipError(path + ": snippet " + name + " is not closed")


def indentation(line):
    return len(line) - len(line.lstrip(" "))


def join_pieces(pieces, gap):
    """The text of a snippet: unindented pieces with gap lines between them."""
    depths = []
    for piece in pieces:
        for line in piece:
            if line.strip(" "):
                depths.append(indentation(line))
    cut = min(depths) if depths else 0
    lines = []
    for index, piece in enumerate(pieces):
        if index > 0:
            lines.append(gap)
        for line in piece:
            lines.append(line[cut:] if line.strip(" ") else "")
    return lines


def load_snippets(opts):
    snippets = {}
    for path in find_sources(opts.sources, opts.exts):
        scan_source(path, snippets)
    for snippet in snippets.values():
        snippet.lines = join_pieces(snippet.pieces, opts.gap)
    return snippets


def file_ending(path):
    name = os.path.basename(path)
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


# ---- regions ----------------------------------------------------------------

def opening_words(line):
    """The words of an opening marker, or an empty list for any other line."""
    text = line.strip(" ")
    if not (text.startswith(OPEN_PREFIX) and text.endswith(OPEN_SUFFIX)):
        return []
    inner = text[len(OPEN_PREFIX):len(text) - len(OPEN_SUFFIX)]
    return [word for word in inner.split(" ") if word]


def is_closing(line):
    return line.strip(" ") == CLOSE_MARKER


def find_closing(lines, start):
    """The index of the marker closing the region opened at start, or -1."""
    for index in range(start + 1, len(lines)):
        if is_closing(lines[index]):
            return index
        if opening_words(lines[index]):
            return -1
    return -1


class RegionOptions:
    def __init__(self):
        self.range_text = ""
        self.lang = ""
        self.plain = False
        self.title = False


def parse_region_options(words, line):
    options = RegionOptions()
    seen = set()
    for word in words:
        key, equals, value = word.partition("=")
        valid = False
        if equals:
            if key == "lines" and LINES_RE.fullmatch(value) is not None:
                options.range_text = value
                valid = True
            elif key == "lang" and LANG_RE.fullmatch(value) is not None:
                options.lang = value
                valid = True
        elif key == "plain":
            options.plain = True
            valid = True
        elif key == "title":
            options.title = True
            valid = True
        if not valid or key in seen:
            raise Failure(line, "bad option " + word)
        seen.add(key)
    return options


def select_range(snippet, range_text, line):
    if not range_text:
        return snippet.lines
    first_text, dash, last_text = range_text.partition("-")
    first = int(first_text)
    last = int(last_text) if dash else first
    if not 1 <= first <= last <= len(snippet.lines):
        raise Failure(line, "bad range " + range_text)
    return snippet.lines[first - 1:last]


def render_region(words, snippets, marker_line, line_number):
    """The new lines between the markers of one region."""
    options = parse_region_options(words[1:], line_number)
    name = words[0]
    if name not in snippets:
        raise Failure(line_number, "unknown snippet " + name)
    snippet = snippets[name]
    shown = select_range(snippet, options.range_text, line_number)
    body = []
    if options.title:
        body.append("From `" + snippet.path + "`:")
        body.append("")
    if options.plain:
        body.extend(shown)
    else:
        fence = "```"
        for text in shown:
            if "```" in text:
                fence = "````"
        lang = options.lang or file_ending(snippet.path)[1:]
        body.append(fence + lang)
        body.extend(shown)
        body.append(fence)
    indent = " " * indentation(marker_line)
    return [indent + text if text else "" for text in body]


class Rewrite:
    def __init__(self):
        self.lines = []
        self.regions = 0
        self.changed = 0


def rewrite_document(doc, snippets, clear):
    result = Rewrite()
    lines = doc.lines
    index = 0
    while index < len(lines):
        line = lines[index]
        result.lines.append(line)
        words = opening_words(line)
        if words:
            new_lines = []
            if not clear:
                new_lines = render_region(words, snippets, line, index + 1)
            end = find_closing(lines, index)
            if end < 0:
                raise Failure(index + 1, "not closed")
            result.regions += 1
            if lines[index + 1:end] != new_lines:
                result.changed += 1
            result.lines.extend(new_lines)
            result.lines.append(lines[end])
            index = end + 1
        elif is_closing(line):
            raise Failure(index + 1, "not opened")
        else:
            index += 1
    return result


# ---- extracting -------------------------------------------------------------

class Extraction:
    def __init__(self, folder):
        self.folder = folder
        self.files = {}
        self.written = []
        self.deleted = []


def plan_extraction(folder, snippets):
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise SnipError("not a folder: " + folder)
    plan = Extraction(folder)
    for name, snippet in snippets.items():
        text = "".join([line + "\n" for line in snippet.lines])
        plan.files[name + file_ending(snippet.path)] = text
    list_path = os.path.join(folder, LIST_FILE)
    old_names = []
    if os.path.isfile(list_path):
        old_names = split_lines(read_text(list_path))
    for name in sorted(set(old_names)):
        if name and name not in plan.files and os.path.isfile(os.path.join(folder, name)):
            plan.deleted.append(name)
    for name in sorted(plan.files):
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or read_text(path) != plan.files[name]:
            plan.written.append(name)
    return plan


def apply_extraction(plan):
    os.makedirs(plan.folder, exist_ok=True)
    for name in plan.deleted:
        os.remove(os.path.join(plan.folder, name))
    for name in plan.written:
        write_text(os.path.join(plan.folder, name), plan.files[name])
    names = "".join([name + "\n" for name in sorted(plan.files)])
    write_text(os.path.join(plan.folder, LIST_FILE), names)


def report_extraction(plan):
    events = [(name, "wrote") for name in plan.written]
    events += [(name, "deleted") for name in plan.deleted]
    events.sort()
    for name, what in events:
        print(what + " " + os.path.join(plan.folder, name))


# ---- commands ---------------------------------------------------------------

def list_snippets(snippets, documents):
    used = {}
    for doc in documents:
        for line in doc.lines:
            words = opening_words(line)
            if words:
                used[words[0]] = used.get(words[0], 0) + 1
    for name in sorted(snippets):
        snippet = snippets[name]
        print("%s %s:%d lines %d used %d" % (
            name, snippet.path, snippet.line, len(snippet.lines), used.get(name, 0)))


def update_documents(opts, snippets, documents):
    plan = None
    if opts.extract:
        plan = plan_extraction(opts.extract, snippets)

    updated = 0
    same = 0
    failed = 0
    for doc in documents:
        try:
            result = rewrite_document(doc, snippets, opts.clear)
        except Failure as failure:
            failed += 1
            print("failed %s:%d: %s" % (doc.path, failure.line, failure.reason))
            continue
        if result.regions == 0:
            continue
        if result.changed == 0:
            same += 1
            if not opts.quiet:
                print("same " + doc.path)
            continue
        updated += 1
        if not opts.check:
            if opts.backup:
                write_text(doc.path + opts.backup, doc.text)
            text = "\n".join(result.lines)
            if doc.text.endswith("\n"):
                text += "\n"
            write_text(doc.path, text)
        if not opts.quiet:
            print("updated %s (%d of %d)" % (doc.path, result.changed, result.regions))

    extracted = 0
    if plan is not None:
        if not opts.check:
            apply_extraction(plan)
        extracted = len(plan.written) + len(plan.deleted)
        if not opts.quiet:
            report_extraction(plan)
    print("updated %d, same %d, failed %d" % (updated, same, failed))
    if failed > 0 or (opts.check and updated + extracted > 0):
        return 1
    return 0


def run(args):
    opts = parse_args(args)
    paths = find_documents(opts.docs)
    documents = [Document(path, read_text(path)) for path in paths]
    snippets = {}
    if not opts.clear:
        snippets = load_snippets(opts)
    if opts.list:
        list_snippets(snippets, documents)
        return 0
    return update_documents(opts, snippets, documents)


def main():
    try:
        return run(sys.argv[1:])
    except UsageError as error:
        print("snips: " + str(error), file=sys.stderr)
        return 2
    except (SnipError, OSError) as error:
        print("snips: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
