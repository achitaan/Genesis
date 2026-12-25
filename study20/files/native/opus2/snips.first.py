"""snips - keep the code samples in Markdown files equal to the source."""

import os
import string
import sys

NAME_CHARS = string.ascii_letters + string.digits + "-_"
LANG_CHARS = string.ascii_letters + string.digits + "+-"
ENDING_CHARS = string.ascii_letters + string.digits + ".-_"

BEGIN_MARK = "[snip "
END_MARK = "[/snip "
REGION_PREFIX = "<!-- snip "
REGION_SUFFIX = " -->"
REGION_CLOSE = "<!-- /snip -->"

LIST_FILE = ".snips"
HUGE_NUMBER = 10**12

USAGE = "usage: snips [options] DOC..."


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class SnipsError(Exception):
    """The work cannot be done (exit status 1); nothing has been written."""


class RegionError(Exception):
    """A document fails, for the reason given, at the line being looked at."""


# --- command line ---------------------------------------------------------


class Options:
    def __init__(self) -> None:
        self.docs: list[str] = []
        self.sources: list[str] = []
        self.endings: list[str] = []
        self.gap: str = "..."
        self.backup: str = ""  # "" means no backup
        self.extract: str = ""  # "" means no extraction
        self.check: bool = False
        self.clear: bool = False
        self.quiet: bool = False
        self.list: bool = False


def consists_of(text: str, allowed: str) -> bool:
    """Whether text is not empty and has only allowed characters."""
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


def checked_ending(text: str) -> str:
    if not text.startswith(".") or not consists_of(text[1:], ENDING_CHARS):
        raise UsageError("wrong ending: " + text)
    return text


def set_flag(options: Options, name: str) -> bool:
    """Set the option without a value called name; False if there is none."""
    if name == "--check":
        options.check = True
    elif name == "--clear":
        options.clear = True
    elif name == "--quiet":
        options.quiet = True
    elif name == "--list":
        options.list = True
    else:
        return False
    return True


def set_value(options: Options, name: str, value: str) -> None:
    if name == "--source":
        options.sources.append(value)
    elif name == "--ext":
        options.endings.append(checked_ending(value))
    elif name == "--gap":
        options.gap = value
    elif name == "--backup":
        options.backup = checked_ending(value)
    elif name == "--extract":
        if value == "":
            raise UsageError("--extract needs a folder")
        options.extract = value


def check_combinations(options: Options) -> None:
    if not options.docs:
        raise UsageError("no DOC given")
    changes = options.check or options.clear or options.quiet
    if options.list and (changes or options.backup != "" or options.extract != ""):
        raise UsageError(
            "--list cannot be used with --check, --clear, --backup, --extract or --quiet"
        )
    if options.clear and options.extract != "":
        raise UsageError("--clear cannot be used with --extract")
    if options.check and options.backup != "":
        raise UsageError("--check cannot be used with --backup")


def parse_args(args: list[str]) -> Options:
    options = Options()
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if not arg.startswith("-"):
            options.docs.append(arg)
        elif arg in ("--source", "--ext", "--gap", "--backup", "--extract"):
            if index == len(args) or args[index].startswith("-"):
                raise UsageError("missing value for " + arg)
            set_value(options, arg, args[index])
            index += 1
        elif not set_flag(options, arg):
            raise UsageError("unknown option: " + arg)
    check_combinations(options)
    if not options.sources:
        options.sources.append("src")
    return options


# --- files ----------------------------------------------------------------


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.write(text)


def split_lines(text: str) -> list[str]:
    """The lines of a text without their line feeds; the last one may lack it."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def file_ending(path: str) -> str:
    """The ending of a file name with its ".", or "" if it has none."""
    name = path[path.rfind("/") + 1 :]
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


def has_ending(name: str, endings: list[str]) -> bool:
    """Whether name ends in one of the endings; without endings all names do."""
    if not endings:
        return True
    for ending in endings:
        if name.endswith(ending):
            return True
    return False


def collect_below(folder: str, below: str, endings: list[str], found: list[str]) -> None:
    """Add the files in folder/below to found, as paths below folder."""
    for name in os.listdir(folder + "/" + below):
        if name.startswith("."):
            continue
        path = below + name
        full_path = folder + "/" + path
        if os.path.isdir(full_path):
            collect_below(folder, path + "/", endings, found)
        elif os.path.isfile(full_path) and has_ending(name, endings):
            found.append(path)


def files_of_folder(folder: str, endings: list[str]) -> list[str]:
    found: list[str] = []
    collect_below(folder, "", endings, found)
    found.sort()
    return [folder + "/" + path for path in found]


def without_repeats(paths: list[str]) -> list[str]:
    """The paths without those that lead to the same file as an earlier one."""
    seen: set[str] = set()
    result: list[str] = []
    for path in paths:
        place = os.path.abspath(path)
        if place not in seen:
            seen.add(place)
            result.append(path)
    return result


def find_documents(docs: list[str]) -> list[str]:
    paths: list[str] = []
    for doc in docs:
        if os.path.isdir(doc):
            paths.extend(files_of_folder(doc, [".md"]))
        elif os.path.exists(doc):
            paths.append(doc)
        else:
            raise SnipsError("no such document: " + doc)
    return without_repeats(paths)


def find_sources(folders: list[str], endings: list[str]) -> list[str]:
    paths: list[str] = []
    for folder in folders:
        if not os.path.isdir(folder):
            raise SnipsError("not a folder: " + folder)
        paths.extend(files_of_folder(folder, endings))
    return without_repeats(paths)


def check_can_be_folder(path: str) -> None:
    """Raise an error if path, or a folder on the way to it, is a file."""
    current = path
    while current != "":
        if os.path.exists(current):
            if not os.path.isdir(current):
                raise SnipsError("not a folder: " + current)
            return
        current = current[: max(current.rfind("/"), 0)]


# --- snippets -------------------------------------------------------------


class Snippet:
    def __init__(self, name: str, path: str, line: int) -> None:
        self.name: str = name
        self.path: str = path
        self.line: int = line  # number of the line of its first marker
        self.is_open: bool = True
        self.pieces: list[list[str]] = [[]]
        self.lines: list[str] = []  # the finished text, set by finish()

    def finish(self, gap: str) -> None:
        """Make the text out of the pieces."""
        indent = common_indent(self.pieces)
        for number, piece in enumerate(self.pieces):
            if number > 0:
                self.lines.append(gap)
            for line in piece:
                self.lines.append("" if is_blank(line) else line[indent:])


def is_blank(line: str) -> bool:
    return line.strip(" ") == ""


def leading_spaces(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def common_indent(pieces: list[list[str]]) -> int:
    """The number of spaces that all lines that are not blank begin with."""
    indent = -1
    for piece in pieces:
        for line in piece:
            if not is_blank(line):
                spaces = leading_spaces(line)
                if indent < 0 or spaces < indent:
                    indent = spaces
    return max(indent, 0)


def marked_name(line: str, mark: str) -> str:
    """The NAME of the marker in line that begins with mark, or ""."""
    start = line.find(mark)
    while start >= 0:
        name_start = start + len(mark)
        end = line.find("]", name_start)
        if end < 0:
            return ""
        name = line[name_start:end]
        if consists_of(name, NAME_CHARS):
            return name
        start = line.find(mark, name_start)
    return ""


def begin_snippet(snippets: dict[str, Snippet], name: str, path: str, line: int) -> None:
    if name not in snippets:
        snippets[name] = Snippet(name, path, line)
        return
    snippet = snippets[name]
    where = path + ":" + str(line) + ": snippet " + name
    if snippet.path != path:
        raise SnipsError(where + " is already in " + snippet.path)
    if snippet.is_open:
        raise SnipsError(where + " is already open")
    snippet.is_open = True
    snippet.pieces.append([])


def end_snippet(snippets: dict[str, Snippet], name: str, path: str, line: int) -> None:
    if name not in snippets or not snippets[name].is_open:
        raise SnipsError(path + ":" + str(line) + ": snippet " + name + " is not open")
    snippets[name].is_open = False


def scan_source(path: str, text: str, snippets: dict[str, Snippet]) -> None:
    """Add the snippets of one source file to snippets."""
    if BEGIN_MARK not in text and END_MARK not in text:
        return
    open_names: list[str] = []
    for index, line in enumerate(split_lines(text)):
        begun = marked_name(line, BEGIN_MARK)
        ended = marked_name(line, END_MARK)
        if begun != "":
            begin_snippet(snippets, begun, path, index + 1)
            open_names.append(begun)
        elif ended != "":
            end_snippet(snippets, ended, path, index + 1)
            open_names.remove(ended)
        else:
            for name in open_names:
                snippets[name].pieces[-1].append(line)
    if open_names:
        raise SnipsError(path + ": snippet " + open_names[0] + " is not closed")


def read_snippets(options: Options) -> dict[str, Snippet]:
    snippets: dict[str, Snippet] = {}
    for path in find_sources(options.sources, options.endings):
        scan_source(path, read_text(path), snippets)
    for name in snippets:
        snippets[name].finish(options.gap)
    return snippets


# --- regions --------------------------------------------------------------


class RegionOptions:
    """The options of an opening marker."""

    def __init__(self) -> None:
        self.range: str = ""  # as written; "" means the whole snippet
        self.lang: str = ""  # "" means the ending of the source file
        self.plain: bool = False
        self.title: bool = False


def marker_words(line: str) -> list[str]:
    """The words of an opening marker; none if the line is not one."""
    text = line.strip(" ")
    if not text.startswith(REGION_PREFIX) or not text.endswith(REGION_SUFFIX):
        return []
    inner = text[len(REGION_PREFIX) : max(len(text) - len(REGION_SUFFIX), len(REGION_PREFIX))]
    return [word for word in inner.split(" ") if word != ""]


def is_closing_marker(line: str) -> bool:
    return line.strip(" ") == REGION_CLOSE


def is_range(text: str) -> bool:
    """Whether text has the form A-B or A."""
    first, dash, last = text.partition("-")
    if not consists_of(first, string.digits):
        return False
    return dash == "" or consists_of(last, string.digits)


def parse_region_options(words: list[str]) -> RegionOptions:
    result = RegionOptions()
    for word in words:
        key, equals, value = word.partition("=")
        if key == "lines" and result.range == "" and is_range(value):
            result.range = value
        elif key == "lang" and result.lang == "" and consists_of(value, LANG_CHARS):
            result.lang = value
        elif word == "plain" and not result.plain:
            result.plain = True
        elif word == "title" and not result.title:
            result.title = True
        else:
            raise RegionError("bad option " + word)
    return result


def line_number(digits: str) -> int:
    """The value of digits; very big numbers become HUGE_NUMBER."""
    significant = digits.lstrip("0")
    if significant == "":
        return 0
    if len(significant) > 12:
        return HUGE_NUMBER
    return int(significant)


def lines_in_range(lines: list[str], text: str) -> list[str]:
    first_text, dash, last_text = text.partition("-")
    first = line_number(first_text)
    last = first if dash == "" else line_number(last_text)
    if not 1 <= first <= last <= len(lines):
        raise RegionError("bad range " + text)
    return lines[first - 1 : last]


def fenced(lines: list[str], lang: str) -> list[str]:
    fence = "```"
    for line in lines:
        if "```" in line:
            fence = "````"
    return [fence + lang] + lines + [fence]


def region_lines(marker: str, words: list[str], snippets: dict[str, Snippet]) -> list[str]:
    """The lines that belong below an opening marker with these words."""
    options = parse_region_options(words[1:])
    name = words[0]
    if name not in snippets:
        raise RegionError("unknown snippet " + name)
    snippet = snippets[name]
    lines = snippet.lines
    if options.range != "":
        lines = lines_in_range(lines, options.range)
    if not options.plain:
        lang = options.lang
        if lang == "":
            lang = file_ending(snippet.path)[1:]
        lines = fenced(lines, lang)
    if options.title:
        lines = ["From `" + snippet.path + "`:", ""] + lines
    indent = " " * leading_spaces(marker)
    return ["" if line == "" else indent + line for line in lines]


def find_region_end(lines: list[str], start: int) -> int:
    """The index of the closing marker for the region whose text begins at start."""
    for index in range(start, len(lines)):
        if is_closing_marker(lines[index]):
            return index
        if marker_words(lines[index]):
            break
    raise RegionError("not closed")


class Document:
    def __init__(self, path: str, text: str) -> None:
        self.path: str = path
        self.text: str = text
        self.new_text: str = text
        self.regions: int = 0
        self.changed: int = 0
        self.failure: str = ""  # "LINE: REASON" if the document fails

    def refresh(self, snippets: dict[str, Snippet], clear: bool) -> None:
        """Find out what the document should be; sets all but path and text."""
        lines = self.text.split("\n")
        result: list[str] = []
        index = 0
        try:
            while index < len(lines):
                line = lines[index]
                result.append(line)
                words = marker_words(line)
                if words:
                    new_lines: list[str] = []
                    if not clear:
                        new_lines = region_lines(line, words, snippets)
                    end = find_region_end(lines, index + 1)
                    self.regions += 1
                    if lines[index + 1 : end] != new_lines:
                        self.changed += 1
                    result.extend(new_lines)
                    result.append(lines[end])
                    index = end
                elif is_closing_marker(line):
                    raise RegionError("not opened")
                index += 1
        except RegionError as error:
            self.failure = str(index + 1) + ": " + str(error)
            return
        self.new_text = "\n".join(result)


# --- the parts of the work ------------------------------------------------


class Report:
    """The lines for stdout, and whether they mean exit status 1."""

    def __init__(self, quiet: bool, check: bool) -> None:
        self.quiet: bool = quiet
        self.check: bool = check
        self.lines: list[str] = []
        self.status: int = 0

    def note(self, line: str) -> None:
        if not self.quiet:
            self.lines.append(line)

    def change(self, line: str) -> None:
        self.note(line)
        if self.check:
            self.status = 1

    def fail(self, line: str) -> None:
        self.lines.append(line)
        self.status = 1


def update_documents(documents: list[Document], options: Options, report: Report) -> str:
    """Report and rewrite the documents; returns the summary."""
    updated = 0
    same = 0
    failed = 0
    for document in documents:
        path = document.path
        if document.failure != "":
            failed += 1
            report.fail("failed " + path + ":" + document.failure)
        elif document.changed > 0:
            updated += 1
            counts = str(document.changed) + " of " + str(document.regions)
            report.change("updated " + path + " (" + counts + ")")
            if not options.check:
                if options.backup != "":
                    write_text(path + options.backup, document.text)
                write_text(path, document.new_text)
        elif document.regions > 0:
            same += 1
            report.note("same " + path)
    return "updated " + str(updated) + ", same " + str(same) + ", failed " + str(failed)


def extract_snippets(snippets: dict[str, Snippet], options: Options, report: Report) -> None:
    """Write every snippet to its own file and delete those of older runs."""
    folder = options.extract
    texts: dict[str, str] = {}
    for name in snippets:
        snippet = snippets[name]
        texts[name + file_ending(snippet.path)] = join_lines(snippet.lines)
    if not options.check:
        os.makedirs(folder, exist_ok=True)

    list_path = folder + "/" + LIST_FILE
    names = set(texts)
    if os.path.isfile(list_path):
        names.update(split_lines(read_text(list_path)))
    for name in sorted(names):
        path = folder + "/" + name
        exists = os.path.isfile(path)
        if name in texts:
            if not exists or read_text(path) != texts[name]:
                report.change("wrote " + path)
                if not options.check:
                    write_text(path, texts[name])
        elif exists:
            report.change("deleted " + path)
            if not options.check:
                os.remove(path)
    if not options.check:
        write_text(list_path, join_lines(sorted(texts)))


def list_snippets(snippets: dict[str, Snippet], documents: list[Document]) -> list[str]:
    used: dict[str, int] = {}
    for document in documents:
        for line in document.text.split("\n"):
            words = marker_words(line)
            if words:
                used[words[0]] = used.get(words[0], 0) + 1
    result: list[str] = []
    for name in sorted(snippets):
        snippet = snippets[name]
        place = snippet.path + ":" + str(snippet.line)
        counts = "lines " + str(len(snippet.lines)) + " used " + str(used.get(name, 0))
        result.append(name + " " + place + " " + counts)
    return result


def run(options: Options) -> int:
    documents = [Document(path, read_text(path)) for path in find_documents(options.docs)]
    snippets: dict[str, Snippet] = {}
    if not options.clear:
        snippets = read_snippets(options)
    if options.list:
        for line in list_snippets(snippets, documents):
            print(line)
        return 0
    if options.extract != "":
        check_can_be_folder(options.extract)

    for document in documents:
        document.refresh(snippets, options.clear)
    report = Report(options.quiet, options.check)
    summary = update_documents(documents, options, report)
    if options.extract != "":
        extract_snippets(snippets, options, report)
    for line in report.lines:
        print(line)
    print(summary)
    return report.status


def main() -> int:
    try:
        return run(parse_args(sys.argv[1:]))
    except UsageError as error:
        print("snips: " + str(error), file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    except (SnipsError, OSError) as error:
        print("snips: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
