"""snips - keep the code samples in Markdown files equal to the source.

All documents and sources are read first. Then the new text of every document is worked out in
memory, and at last the changes are written, unless --check is given.
"""

import os
import sys

DEFAULT_SOURCE = "src"
DEFAULT_GAP = "..."
DOCUMENT_ENDING = ".md"
INDEX_FILE = ".snips"

LETTERS_AND_DIGITS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
NAME_CHARACTERS = LETTERS_AND_DIGITS + "-_"
ENDING_CHARACTERS = LETTERS_AND_DIGITS + ".-_"
LANGUAGE_CHARACTERS = LETTERS_AND_DIGITS + "+-"
DIGITS = "0123456789"

SOURCE_OPENING = "[snip "
SOURCE_CLOSING = "[/snip "
REGION_OPENING = "<!-- snip "
REGION_OPENING_END = " -->"
REGION_CLOSING = "<!-- /snip -->"
FENCE = "```"

FLAGS = ["--check", "--clear", "--quiet", "--list"]
VALUE_OPTIONS = ["--source", "--ext", "--gap", "--backup", "--extract"]


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class SnipsError(Exception):
    """The files do not allow to go on (exit status 1)."""


class RegionError(Exception):
    """A document fails; line counts from 1."""

    def __init__(self, line: int, reason: str) -> None:
        super().__init__(reason)
        self.line = line
        self.reason = reason


# ---------------------------------------------------------------- texts and files


def consists_of(text: str, characters: str) -> bool:
    """Tell whether text is not empty and has only the given characters."""
    for character in text:
        if character not in characters:
            return False
    return text != ""


def split_lines(text: str) -> list[str]:
    """The lines of a text, without an empty one after the last line feed."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def joined_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def file_ending(path: str) -> str:
    """The ending of a file name from its last ".", empty if there is none or only at the start."""
    name = os.path.basename(path)
    dot = name.rfind(".")
    return name[dot:] if dot > 0 else ""


def read_text(path: str) -> str:
    try:
        with open(path, "rb") as file:
            return file.read().decode("utf-8")
    except (OSError, ValueError):
        raise SnipsError("cannot read " + path)


def write_text(path: str, text: str) -> None:
    with open(path, "wb") as file:
        file.write(text.encode("utf-8"))


def has_ending(name: str, endings: list[str]) -> bool:
    """Tell whether name has one of the endings; without endings every name fits."""
    for ending in endings:
        if name.endswith(ending):
            return True
    return len(endings) == 0


def files_below(folder: str, prefix: str, endings: list[str]) -> list[str]:
    """The files below folder that fit, each path relative and preceded by prefix."""
    found: list[str] = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        path = folder + "/" + name
        if os.path.isdir(path):
            found.extend(files_below(path, prefix + name + "/", endings))
        elif has_ending(name, endings):
            found.append(prefix + name)
    return found


def list_files(paths: list[str], endings: list[str]) -> list[str]:
    """The files that paths, files or folders, stand for, each of them once."""
    found: list[str] = []
    seen: set[str] = set()
    for path in paths:
        files = [path]
        if os.path.isdir(path):
            files = [path + "/" + name for name in sorted(files_below(path, "", endings))]
        for file in files:
            if file not in seen:
                seen.add(file)
                found.append(file)
    return found


# ---------------------------------------------------------------- command line


class Options:
    """The command line."""

    def __init__(self) -> None:
        self.documents: list[str] = []
        self.sources: list[str] = []
        self.endings: list[str] = []
        self.gap = DEFAULT_GAP
        self.check = False
        self.clear = False
        self.backup = ""  # empty: no backup
        self.extract = ""  # empty: do not extract
        self.quiet = False
        self.list = False


def check_ending(text: str) -> None:
    if not text.startswith(".") or not consists_of(text[1:], ENDING_CHARACTERS):
        raise UsageError("wrong ending: " + text)


def set_flag(options: Options, name: str) -> None:
    if name == "--check":
        options.check = True
    elif name == "--clear":
        options.clear = True
    elif name == "--quiet":
        options.quiet = True
    else:
        options.list = True


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--source":
        options.sources.append(value)
    elif name == "--ext":
        check_ending(value)
        options.endings.append(value)
    elif name == "--gap":
        options.gap = value
    elif name == "--backup":
        check_ending(value)
        options.backup = value
    else:
        options.extract = value


def check_options(options: Options) -> None:
    if len(options.documents) == 0:
        raise UsageError("no DOC")
    changes = options.check or options.clear or options.backup != "" or options.extract != ""
    if options.list and (changes or options.quiet):
        raise UsageError("--list does not go with the other options")
    if options.clear and options.extract != "":
        raise UsageError("--clear does not go with --extract")
    if options.check and options.backup != "":
        raise UsageError("--check does not go with --backup")


def parse_command_line(args: list[str]) -> Options:
    options = Options()
    documents_end = -1  # position behind the last DOC seen
    position = 0
    while position < len(args):
        word = args[position]
        if not word.startswith("-"):
            if documents_end >= 0 and documents_end != position:
                raise UsageError("the DOCs have to stand together: " + word)
            options.documents.append(word)
            position += 1
            documents_end = position
        elif word in FLAGS:
            set_flag(options, word)
            position += 1
        elif word in VALUE_OPTIONS:
            if position + 1 >= len(args) or args[position + 1].startswith("-"):
                raise UsageError("missing value for " + word)
            set_option(options, word, args[position + 1])
            position += 2
        else:
            raise UsageError("unknown option " + word)
    check_options(options)
    if len(options.sources) == 0:
        options.sources.append(DEFAULT_SOURCE)
    return options


# ---------------------------------------------------------------- snippets


class Snippet:
    """A snippet; line is that of its first marker."""

    def __init__(self, name: str, path: str, line: int) -> None:
        self.name = name
        self.path = path
        self.line = line
        self.pieces: list[list[str]] = []
        self.is_open = False
        self.lines: list[str] = []  # the text, set by finish

    def finish(self, gap: str) -> None:
        """Make the text from the pieces."""
        indents: list[int] = []
        for piece in self.pieces:
            for line in piece:
                if line.strip(" ") != "":
                    indents.append(len(line) - len(line.lstrip(" ")))
        indent = min(indents) if len(indents) > 0 else 0
        for number, piece in enumerate(self.pieces):
            if number > 0:
                self.lines.append(gap)
            for line in piece:
                self.lines.append("" if line.strip(" ") == "" else line[indent:])


def marked_name(line: str, opening: str) -> str:
    """The NAME in a marker of a source line, or an empty text."""
    start = line.find(opening)
    while start >= 0:
        start += len(opening)
        end = line.find("]", start)
        if end >= 0 and consists_of(line[start:end], NAME_CHARACTERS):
            return line[start:end]
        start = line.find(opening, start)
    return ""


class SnippetReader:
    """Collects the snippets of all source files."""

    def __init__(self) -> None:
        self.snippets: dict[str, Snippet] = {}

    def read_file(self, path: str) -> None:
        own: list[Snippet] = []  # the snippets of this file
        for index, line in enumerate(split_lines(read_text(path))):
            place = path + ":" + str(index + 1) + ": "
            opened = marked_name(line, SOURCE_OPENING)
            closed = marked_name(line, SOURCE_CLOSING)
            if opened != "":
                if opened not in self.snippets:
                    self.snippets[opened] = Snippet(opened, path, index + 1)
                    own.append(self.snippets[opened])
                snippet = self.snippets[opened]
                if snippet.path != path:
                    raise SnipsError(place + opened + " is also in " + snippet.path)
                if snippet.is_open:
                    raise SnipsError(place + opened + " is already open")
                snippet.is_open = True
                snippet.pieces.append([])
            elif closed != "":
                if closed not in self.snippets or not self.snippets[closed].is_open:
                    raise SnipsError(place + closed + " is not open")
                self.snippets[closed].is_open = False
            else:
                for snippet in own:
                    if snippet.is_open:
                        snippet.pieces[-1].append(line)
        for snippet in own:
            if snippet.is_open:
                raise SnipsError(path + ": " + snippet.name + " is not closed")


def read_snippets(options: Options) -> dict[str, Snippet]:
    for folder in options.sources:
        if not os.path.isdir(folder):
            raise SnipsError("not a folder: " + folder)
    reader = SnippetReader()
    for path in list_files(options.sources, options.endings):
        reader.read_file(path)
    for snippet in reader.snippets.values():
        snippet.finish(options.gap)
    return reader.snippets


# ---------------------------------------------------------------- regions


def opening_words(line: str) -> list[str]:
    """The words of an opening marker; none if the line is something else."""
    marker = line.strip(" ")
    if not marker.startswith(REGION_OPENING) or not marker.endswith(REGION_OPENING_END):
        return []
    inner = marker[len(REGION_OPENING) : -len(REGION_OPENING_END)]
    return [word for word in inner.split(" ") if word != ""]


def is_closing(line: str) -> bool:
    return line.strip(" ") == REGION_CLOSING


class RegionOptions:
    """The options of an opening marker."""

    def __init__(self) -> None:
        self.given: list[str] = []
        self.range = ""  # empty: all lines
        self.first = 0
        self.last = 0
        self.language = ""  # empty: the default
        self.plain = False
        self.title = False

    def accept(self, word: str) -> bool:
        """Take over one option; the result is False if it is wrong or repeated."""
        equals = word.find("=")
        key = word if equals < 0 else word[:equals]
        value = "" if equals < 0 else word[equals + 1 :]
        if key in self.given:
            return False
        self.given.append(key)
        if word == "plain":
            self.plain = True
            return True
        if word == "title":
            self.title = True
            return True
        if key == "lang":
            self.language = value
            return consists_of(value, LANGUAGE_CHARACTERS)
        if key == "lines":
            return self.accept_range(value)
        return False

    def accept_range(self, value: str) -> bool:
        dash = value.find("-")
        first = value if dash < 0 else value[:dash]
        last = value if dash < 0 else value[dash + 1 :]
        if not consists_of(first, DIGITS) or not consists_of(last, DIGITS):
            return False
        self.range = value
        self.first = int(first)
        self.last = int(last)
        return True


def region_lines(words: list[str], snippets: dict[str, Snippet], line: int) -> list[str]:
    """The new lines, without indentation, for an opening marker that stands in the given line."""
    options = RegionOptions()
    for word in words[1:]:
        if not options.accept(word):
            raise RegionError(line, "bad option " + word)
    if words[0] not in snippets:
        raise RegionError(line, "unknown snippet " + words[0])
    snippet = snippets[words[0]]
    shown = snippet.lines
    if options.range != "":
        if not 1 <= options.first <= options.last <= len(shown):
            raise RegionError(line, "bad range " + options.range)
        shown = shown[options.first - 1 : options.last]

    result: list[str] = []
    if options.title:
        result.append("From `" + snippet.path + "`:")
        result.append("")
    if options.plain:
        return result + shown
    fence = FENCE
    for text in shown:
        if FENCE in text:
            fence = FENCE + "`"
    language = options.language
    if language == "":
        language = file_ending(snippet.path)[1:]
    return result + [fence + language] + shown + [fence]


class Document:
    """A document and what becomes of it."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.old_text = read_text(path)
        self.new_text = self.old_text
        self.regions = 0
        self.changed = 0
        self.failure = ""  # LINE: REASON if the document fails

    def uses(self) -> list[str]:
        """The snippet names of all opening markers."""
        names: list[str] = []
        for line in self.old_text.split("\n"):
            words = opening_words(line)
            if len(words) > 0:
                names.append(words[0])
        return names

    def update(self, snippets: dict[str, Snippet], clear: bool) -> None:
        """Work out the new text, or the failure."""
        try:
            self.new_text = "\n".join(self.updated_lines(snippets, clear))
        except RegionError as error:
            self.failure = str(error.line) + ": " + error.reason

    def updated_lines(self, snippets: dict[str, Snippet], clear: bool) -> list[str]:
        lines = self.old_text.split("\n")
        result: list[str] = []
        index = 0
        while index < len(lines):
            line = lines[index]
            result.append(line)
            index += 1
            if is_closing(line):
                raise RegionError(index, "not opened")
            words = opening_words(line)
            if len(words) == 0:
                continue
            new_lines: list[str] = []
            if not clear:
                indent = line[: len(line) - len(line.lstrip(" "))]
                for text in region_lines(words, snippets, index):
                    new_lines.append(indent + text if text != "" else "")
            end = find_closing(lines, index)
            if end < 0:
                raise RegionError(index, "not closed")
            self.regions += 1
            if new_lines != lines[index:end]:
                self.changed += 1
            result.extend(new_lines)
            result.append(lines[end])
            index = end + 1
        return result


def find_closing(lines: list[str], start: int) -> int:
    """The index of the closing marker of a region, or -1 if it is not closed."""
    for index in range(start, len(lines)):
        if is_closing(lines[index]):
            return index
        if len(opening_words(lines[index])) > 0:
            return -1
    return -1


# ---------------------------------------------------------------- commands


class Report:
    """The output, and whether the exit status is 0."""

    def __init__(self, options: Options) -> None:
        self.quiet = options.quiet
        self.check = options.check
        self.lines: list[str] = []
        self.good = True

    def failure(self, line: str) -> None:
        self.lines.append(line)
        self.good = False

    def change(self, line: str) -> None:
        self.note(line)
        if self.check:
            self.good = False

    def note(self, line: str) -> None:
        if not self.quiet:
            self.lines.append(line)


def update_documents(documents: list[Document], options: Options, report: Report) -> str:
    """Report and write the documents; the result is the summary."""
    updated = 0
    same = 0
    failed = 0
    for document in documents:
        if document.failure != "":
            failed += 1
            report.failure("failed " + document.path + ":" + document.failure)
        elif document.changed > 0:
            updated += 1
            counts = f"({document.changed} of {document.regions})"
            report.change("updated " + document.path + " " + counts)
            if not options.check:
                if options.backup != "":
                    write_text(document.path + options.backup, document.old_text)
                write_text(document.path, document.new_text)
        elif document.regions > 0:
            same += 1
            report.note("same " + document.path)
    return f"updated {updated}, same {same}, failed {failed}"


def extract_snippets(snippets: dict[str, Snippet], options: Options, report: Report) -> None:
    """Write every snippet to a file, and delete the files of snippets that are gone."""
    folder = options.extract
    texts: dict[str, str] = {}
    for snippet in snippets.values():
        texts[snippet.name + file_ending(snippet.path)] = joined_lines(snippet.lines)
    index_path = folder + "/" + INDEX_FILE
    names = set(texts)
    if os.path.isfile(index_path):
        for name in split_lines(read_text(index_path)):
            names.add(name)

    if not options.check:
        os.makedirs(folder, exist_ok=True)
    for name in sorted(names):
        path = folder + "/" + name
        exists = os.path.isfile(path)
        if name not in texts:
            if exists:
                report.change("deleted " + path)
                if not options.check:
                    os.remove(path)
        elif not exists or not has_contents(path, texts[name]):
            report.change("wrote " + path)
            if not options.check:
                write_text(path, texts[name])
    if not options.check:
        write_text(index_path, joined_lines(sorted(texts)))


def has_contents(path: str, text: str) -> bool:
    with open(path, "rb") as file:
        return file.read() == text.encode("utf-8")


def list_snippets(snippets: dict[str, Snippet], documents: list[Document]) -> None:
    uses: dict[str, int] = {}
    for document in documents:
        for name in document.uses():
            uses[name] = uses.get(name, 0) + 1
    for name in sorted(snippets):
        snippet = snippets[name]
        count = uses.get(name, 0)
        print(f"{name} {snippet.path}:{snippet.line} lines {len(snippet.lines)} used {count}")


def run(options: Options) -> int:
    for path in options.documents:
        if not os.path.exists(path):
            raise SnipsError("no such file or folder: " + path)
    if options.extract != "" and os.path.isfile(options.extract):
        raise SnipsError("is a file: " + options.extract)
    documents: list[Document] = []
    for path in list_files(options.documents, [DOCUMENT_ENDING]):
        documents.append(Document(path))
    snippets: dict[str, Snippet] = {}
    if not options.clear:
        snippets = read_snippets(options)
    if options.list:
        list_snippets(snippets, documents)
        return 0

    for document in documents:
        document.update(snippets, options.clear)
    report = Report(options)
    summary = update_documents(documents, options, report)
    if options.extract != "":
        extract_snippets(snippets, options, report)
    for line in report.lines:
        print(line)
    print(summary)
    return 0 if report.good else 1


def main(args: list[str]) -> int:
    try:
        return run(parse_command_line(args))
    except UsageError as error:
        print("snips: " + str(error), file=sys.stderr)
        return 2
    except (SnipsError, OSError) as error:
        print("snips: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
