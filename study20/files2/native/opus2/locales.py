"""locales.py - keep the translation files of a program complete."""

import json
import os
import re
import sys

LANGUAGE_NAME = re.compile(r"[A-Za-z0-9_-]+")
PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+\}")

LANGUAGE_SUFFIX = ".json"
PROBLEM_KINDS = ["missing", "empty", "extra", "placeholders", "spaces"]

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2


class LocalesError(Exception):
    """Wrong usage or wrong input; nothing has been written."""


# ---------------------------------------------------------------- command line

FLAG = "flag"
VALUE = "value"
LIST = "list"

COMMON_OPTIONS: dict[str, str] = {"--dir": VALUE, "--base": VALUE}

COMMAND_OPTIONS: dict[str, dict[str, str]] = {
    "check": {"--ignore": LIST},
    "sync": {"--create": LIST, "--fill": VALUE, "--prune": FLAG, "--dry-run": FLAG},
    "export": {"--out": VALUE, "--all": FLAG, "--only": LIST},
    "import": {"--overwrite": FLAG, "--strict": FLAG, "--delete": FLAG},
    "rename": {"--dry-run": FLAG},
}


class CommandLine:
    """The arguments of a command and the values given for its options."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.arguments: list[str] = []
        self.values: dict[str, list[str]] = {}

    def has(self, option: str) -> bool:
        return option in self.values

    def value(self, option: str, default: str) -> str:
        if option in self.values:
            return self.values[option][-1]
        return default

    def all_values(self, option: str) -> list[str]:
        if option in self.values:
            return self.values[option]
        return []


def parse_command_line(argv: list[str]) -> CommandLine:
    if not argv:
        raise LocalesError("a command is missing")
    command = argv[0]
    if command not in COMMAND_OPTIONS:
        raise LocalesError("unknown command " + command)
    line = CommandLine(command)
    position = 1
    while position < len(argv) and not argv[position].startswith("--"):
        line.arguments.append(argv[position])
        position += 1
    while position < len(argv):
        option = argv[position]
        position += 1
        kind = COMMAND_OPTIONS[command].get(option, COMMON_OPTIONS.get(option, ""))
        if kind == "":
            raise LocalesError("unexpected argument " + option)
        value = ""
        if kind != FLAG:
            if position == len(argv):
                raise LocalesError("a value is missing after " + option)
            value = argv[position]
            position += 1
        line.values.setdefault(option, []).append(value)
    return line


# ---------------------------------------------------------------- files

def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as file:
            return file.read()
    except (OSError, ValueError):
        raise LocalesError("cannot read " + path)


def write_file(path: str, content: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(content)


# ---------------------------------------------------------------- keys

def is_below(key: str, group: str) -> bool:
    return key.startswith(group + ".")


def is_at_or_below(key: str, path: str) -> bool:
    return key == path or is_below(key, path)


def groups_above(key: str) -> list[str]:
    """The groups that contain the key: a and a.b for a.b.c."""
    names = key.split(".")
    return [".".join(names[:count]) for count in range(1, len(names))]


# ---------------------------------------------------------------- languages

class Language:
    """The texts of one language file by key, in the order of the file."""

    def __init__(self, name: str, path: str) -> None:
        self.name = name
        self.path = path
        self.exists = False
        self.content = ""
        self.texts: dict[str, str] = {}
        self.groups: set[str] = set()

    def load(self) -> None:
        self.content = read_file(self.path)
        self.exists = True
        try:
            document = json.loads(self.content)
        except ValueError:
            raise LocalesError(self.path + " is not JSON")
        if not isinstance(document, dict):
            raise LocalesError(self.path + " is not a JSON object")
        self._collect(document, "")

    def _collect(self, members: dict, prefix: str) -> None:
        for name, value in members.items():
            if name == "" or "." in name:
                raise LocalesError(self.path + " has a bad name in " + (prefix or "the outer object"))
            key = prefix + name
            if isinstance(value, str):
                self.texts[key] = value
            elif isinstance(value, dict):
                self.groups.add(key)
                self._collect(value, key + ".")
            else:
                raise LocalesError(self.path + ": " + key + " is neither a text nor a group")

    def has_path(self, path: str) -> bool:
        """Whether there is a text or a group with this path."""
        return path in self.texts or path in self.groups

    def is_untranslated(self, key: str) -> bool:
        return self.texts.get(key, "") == ""

    def replace_texts(self, texts: dict[str, str]) -> bool:
        """Take over the new list of texts; tell whether this changes the file."""
        self.texts = texts
        content = format_language(texts)
        changed = not self.exists or content != self.content
        self.content = content
        return changed

    def save(self) -> None:
        write_file(self.path, self.content)


def quote_json(text: str) -> str:
    parts = ['"']
    for char in text:
        if char == '"':
            parts.append('\\"')
        elif char == "\\":
            parts.append("\\\\")
        elif char == "\n":
            parts.append("\\n")
        elif char == "\t":
            parts.append("\\t")
        elif char < " ":
            parts.append("\\u%04x" % ord(char))
        else:
            parts.append(char)
    parts.append('"')
    return "".join(parts)


def format_language(texts: dict[str, str]) -> str:
    entries = [(key.split("."), text) for key, text in texts.items()]
    return format_members(entries, 0) + "\n"


def format_members(entries: list[tuple[list[str], str]], level: int) -> str:
    """The object with these texts; the first names of the paths are its members."""
    if not entries:
        return "{}"
    members: dict[str, list[tuple[list[str], str]]] = {}
    for names, text in entries:
        members.setdefault(names[0], []).append((names[1:], text))
    lines: list[str] = []
    for name, below in members.items():
        first_names, first_text = below[0]
        if first_names:
            value = format_members(below, level + 1)
        else:
            value = quote_json(first_text)
        lines.append("  " * (level + 1) + quote_json(name) + ": " + value)
    return "{\n" + ",\n".join(lines) + "\n" + "  " * level + "}"


class LanguageFolder:
    """All language files of a folder."""

    def __init__(self, folder: str, base_name: str) -> None:
        self.folder = folder
        self.languages: dict[str, Language] = {}
        try:
            file_names = sorted(os.listdir(folder))
        except OSError:
            raise LocalesError("cannot read the folder " + folder)
        for file_name in file_names:
            if not file_name.endswith(LANGUAGE_SUFFIX):
                continue
            name = file_name[:-len(LANGUAGE_SUFFIX)]
            if LANGUAGE_NAME.fullmatch(name) and os.path.isfile(self._path(name)):
                language = Language(name, self._path(name))
                language.load()
                self.languages[name] = language
        if base_name not in self.languages:
            raise LocalesError("the base language " + base_name + " does not exist")
        self.base = self.languages[base_name]

    def _path(self, name: str) -> str:
        return os.path.join(self.folder, name + LANGUAGE_SUFFIX)

    def all(self) -> list[Language]:
        return [self.languages[name] for name in sorted(self.languages)]

    def translation(self, name: str) -> Language:
        if name not in self.languages:
            raise LocalesError("unknown language " + name)
        if name == self.base.name:
            raise LocalesError(name + " is the base language")
        return self.languages[name]

    def select(self, names: list[str]) -> list[Language]:
        """The named translations, or all of them without names."""
        if not names:
            return [language for language in self.all() if language.name != self.base.name]
        return [self.translation(name) for name in sorted(set(names))]

    def create(self, name: str) -> Language:
        if not LANGUAGE_NAME.fullmatch(name):
            raise LocalesError("bad language name " + name)
        if name in self.languages:
            raise LocalesError("the language " + name + " exists already")
        return Language(name, self._path(name))


def conflicting_keys(texts: dict[str, str], base: Language) -> set[str]:
    """The extra keys that cannot stand beside a base key which is in texts."""
    present = [key for key in base.texts if key in texts]
    groups: set[str] = set()
    for key in present:
        groups.update(groups_above(key))
    conflicts: set[str] = set()
    for key in texts:
        if key in base.texts:
            continue
        above = groups_above(key)
        if key in groups or any(group in base.texts and group in texts for group in above):
            conflicts.add(key)
    return conflicts


def arrange(texts: dict[str, str], base: Language) -> dict[str, str]:
    """The base keys in their order, then the extra keys that can stand beside them."""
    conflicts = conflicting_keys(texts, base)
    result: dict[str, str] = {}
    for key in base.texts:
        if key in texts:
            result[key] = texts[key]
    for key, text in texts.items():
        if key not in base.texts and key not in conflicts:
            result[key] = text
    return result


# ---------------------------------------------------------------- CSV

def quote_csv(field: str) -> str:
    if "," in field or '"' in field or "\n" in field:
        return '"' + field.replace('"', '""') + '"'
    return field


def format_csv(rows: list[list[str]]) -> str:
    return "".join([",".join([quote_csv(field) for field in row]) + "\n" for row in rows])


def parse_csv(text: str) -> list[list[str]]:
    """The rows of a CSV text without the empty lines between them."""
    rows: list[list[str]] = []
    position = 0
    while position < len(text):
        if text[position] == "\n":
            position += 1
            continue
        row: list[str] = []
        more = True
        while more:
            field, position = parse_csv_field(text, position)
            row.append(field)
            more = position < len(text) and text[position] == ","
            position += 1
        rows.append(row)
    return rows


def parse_csv_field(text: str, start: int) -> tuple[str, int]:
    """The field at start and the position of the comma or LF behind it."""
    if not text.startswith('"', start):
        end = start
        while end < len(text) and text[end] not in ",\n":
            end += 1
        return text[start:end], end
    parts: list[str] = []
    position = start + 1
    while True:
        end = text.find('"', position)
        if end < 0:
            raise LocalesError("a closing quote is missing in a CSV file")
        parts.append(text[position:end])
        if not text.startswith('""', end):
            break
        parts.append('"')
        position = end + 2
    end += 1
    if end < len(text) and text[end] not in ",\n":
        raise LocalesError("a misplaced quote in a CSV file")
    return "".join(parts), end


# ---------------------------------------------------------------- check

def placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))


def outer_spaces(text: str) -> tuple[int, int]:
    return len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" "))


def find_problem(key: str, language: Language, base: Language, ignored: list[str]) -> str:
    """The first problem of the key that is not ignored, or an empty text."""
    if key not in language.texts:
        return "" if "missing" in ignored else "missing"
    if key not in base.texts:
        return "" if "extra" in ignored else "extra"
    text = language.texts[key]
    base_text = base.texts[key]
    if base_text == "":
        return ""
    if text == "":
        return "" if "empty" in ignored else "empty"
    if "placeholders" not in ignored and placeholders(text) != placeholders(base_text):
        return "placeholders differ"
    if "spaces" not in ignored and outer_spaces(text) != outer_spaces(base_text):
        return "outer spaces differ"
    return ""


def run_check(line: CommandLine, folder: LanguageFolder, output: list[str]) -> int:
    ignored = line.all_values("--ignore")
    for kind in ignored:
        if kind not in PROBLEM_KINDS:
            raise LocalesError("unknown kind of problem " + kind)
    base = folder.base
    languages = folder.select(line.arguments)
    count = 0
    for language in languages:
        extra = [key for key in language.texts if key not in base.texts]
        for key in list(base.texts) + extra:
            problem = find_problem(key, language, base, ignored)
            if problem != "":
                output.append(f"{language.name}: {key}: {problem}")
                count += 1
    output.append(f"{count} problems in {len(languages)} languages")
    return EXIT_FINDINGS if count > 0 else EXIT_OK


# ---------------------------------------------------------------- sync

def sync_language(language: Language, base: Language, fill: bool, prune: bool) -> tuple[str, bool]:
    """Give the language the keys of the base; return the report and whether the file changes."""
    texts = dict(language.texts)
    added = 0
    filled = 0
    for key, base_text in base.texts.items():
        if key not in texts:
            texts[key] = base_text if fill else ""
            added += 1
        elif fill and texts[key] == "" and base_text != "":
            texts[key] = base_text
            filled += 1
    result = arrange(texts, base)
    if prune:
        result = {key: text for key, text in result.items() if key in base.texts}
    removed = len(texts) - len(result)
    changed = language.replace_texts(result)
    status = "written" if changed else "unchanged"
    report = f"{language.name}: added {added}, filled {filled}, removed {removed}, {status}"
    return report, changed


def run_sync(line: CommandLine, folder: LanguageFolder, output: list[str]) -> int:
    fill = line.value("--fill", "empty")
    if fill not in ("empty", "base"):
        raise LocalesError("--fill must be empty or base")
    created = [folder.create(name) for name in sorted(set(line.all_values("--create")))]
    languages: list[Language] = []
    if line.arguments or not created:
        languages = folder.select(line.arguments)
    languages = sorted(languages + created, key=lambda language: language.name)

    changed_languages: list[Language] = []
    for language in languages:
        report, changed = sync_language(language, folder.base, fill == "base", line.has("--prune"))
        output.append(report)
        if changed:
            changed_languages.append(language)
    if line.has("--dry-run"):
        return EXIT_FINDINGS if changed_languages else EXIT_OK
    for language in changed_languages:
        language.save()
    return EXIT_OK


# ---------------------------------------------------------------- export

def run_export(line: CommandLine, folder: LanguageFolder, output: list[str]) -> int:
    base = folder.base
    only = line.all_values("--only")
    for path in only:
        if not base.has_path(path):
            raise LocalesError("the base has no key or group " + path)
    keys = [key for key in base.texts
            if not only or any(is_at_or_below(key, path) for path in only)]
    out_folder = line.value("--out", "translate")
    for language in folder.select(line.arguments):
        rows: list[list[str]] = []
        for key in keys:
            base_text = base.texts[key]
            if line.has("--all") or (base_text != "" and language.is_untranslated(key)):
                rows.append([key, base_text, language.texts.get(key, "")])
        path = os.path.join(out_folder, language.name + ".csv")
        if rows:
            write_file(path, format_csv([["key", base.name, language.name]] + rows))
        elif os.path.isfile(path):
            os.remove(path)
        output.append(f"{language.name}: {len(rows)} rows")
    return EXIT_OK


# ---------------------------------------------------------------- import

class CsvImport:
    """A CSV file with translations for one language."""

    def __init__(self, path: str, folder: LanguageFolder) -> None:
        self.path = path
        rows = parse_csv(read_file(path))
        if not rows:
            raise LocalesError(path + " has no first row")
        for row in rows:
            if len(row) != 3:
                raise LocalesError(path + " has a row without three fields")
        header = rows[0]
        if header[0] != "key" or header[1] != folder.base.name:
            raise LocalesError(path + " has a wrong first row")
        self.language = folder.translation(header[2])
        self.rows = rows[1:]
        self.set_count = 0
        self.same_count = 0
        self.skipped_count = 0
        self.refused_count = 0

    def apply(self, base: Language, overwrite: bool, output: list[str]) -> None:
        for key, base_text, text in self.rows:
            if text == "":
                self.skipped_count += 1
                continue
            reason = refusal_reason(self.language, base, key, base_text, text, overwrite)
            if reason != "":
                output.append(f"{self.path}: {key}: {reason}")
                self.refused_count += 1
            elif self.language.texts.get(key, "") == text:
                self.same_count += 1
            else:
                self.language.texts[key] = text
                self.set_count += 1
        output.append(f"{self.path}: set {self.set_count}, same {self.same_count}, "
                      f"skipped {self.skipped_count}, refused {self.refused_count}")


def refusal_reason(language: Language, base: Language, key: str, base_text: str, text: str,
                   overwrite: bool) -> str:
    """Why a row with a text must not be used, or an empty text."""
    if key not in base.texts:
        return "unknown key"
    if base.texts[key] != base_text:
        return "base text changed"
    if placeholders(base_text) != placeholders(text):
        return "placeholders differ"
    present = language.texts.get(key, "")
    if present != "" and present != text and not overwrite:
        return "already translated"
    return ""


def delete_imported(imports: list[CsvImport]) -> None:
    """Delete the CSV files of which no row was refused."""
    refused = {os.path.normpath(item.path) for item in imports if item.refused_count > 0}
    for item in imports:
        if os.path.normpath(item.path) not in refused and os.path.exists(item.path):
            os.remove(item.path)


def run_import(line: CommandLine, folder: LanguageFolder, output: list[str]) -> int:
    if not line.arguments:
        raise LocalesError("a CSV file is missing")
    imports = [CsvImport(path, folder) for path in line.arguments]
    for item in imports:
        item.apply(folder.base, line.has("--overwrite"), output)
    refused = any(item.refused_count > 0 for item in imports)
    if not (refused and line.has("--strict")):
        changed_names = {item.language.name for item in imports if item.set_count > 0}
        for name in sorted(changed_names):
            language = folder.languages[name]
            if language.replace_texts(arrange(language.texts, folder.base)):
                language.save()
        if line.has("--delete"):
            delete_imported(imports)
    return EXIT_FINDINGS if refused else EXIT_OK


# ---------------------------------------------------------------- rename

def check_rename(folder: LanguageFolder, old: str, new: str) -> None:
    if not folder.base.has_path(old):
        raise LocalesError("the base has no key or group " + old)
    if "" in new.split("."):
        raise LocalesError("bad key " + new)
    if is_at_or_below(old, new) or is_at_or_below(new, old):
        raise LocalesError("one of the paths is the beginning of the other")
    for language in folder.all():
        if language.has_path(new):
            raise LocalesError(language.path + " has " + new + " already")
        for group in groups_above(new):
            if group in language.texts:
                raise LocalesError(language.path + " has a text at " + group)


def run_rename(line: CommandLine, folder: LanguageFolder, output: list[str]) -> int:
    if len(line.arguments) != 2:
        raise LocalesError("rename needs OLD and NEW")
    old = line.arguments[0]
    new = line.arguments[1]
    check_rename(folder, old, new)
    for language in folder.all():
        if not language.has_path(old):
            continue
        texts: dict[str, str] = {}
        count = 0
        for key, text in language.texts.items():
            if is_at_or_below(key, old):
                texts[new + key[len(old):]] = text
                count += 1
            else:
                texts[key] = text
        output.append(f"{language.name}: {count} keys")
        if language.replace_texts(texts) and not line.has("--dry-run"):
            language.save()
    return EXIT_OK


# ---------------------------------------------------------------- main

def run(argv: list[str], output: list[str]) -> int:
    line = parse_command_line(argv)
    folder = LanguageFolder(line.value("--dir", "locales"), line.value("--base", "en"))
    if line.command == "check":
        return run_check(line, folder, output)
    if line.command == "sync":
        return run_sync(line, folder, output)
    if line.command == "export":
        return run_export(line, folder, output)
    if line.command == "import":
        return run_import(line, folder, output)
    return run_rename(line, folder, output)


def main() -> int:
    output: list[str] = []
    try:
        status = run(sys.argv[1:], output)
    except (LocalesError, OSError) as error:
        print("locales.py: " + str(error), file=sys.stderr)
        return EXIT_ERROR
    for text in output:
        print(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
