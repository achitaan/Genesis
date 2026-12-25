"""locales.py - keep the translation files of a program complete."""

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

WORD_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
LANGUAGE_CHARS = WORD_CHARS + "-"
PROBLEM_KINDS = ["missing", "empty", "extra", "placeholders", "spaces"]


class LocalesError(Exception):
    """An error that ends the program with status 2."""


# ---------------------------------------------------------------- general helpers


def consists_of(text: str, allowed: str) -> bool:
    """True if text is not empty and has only allowed characters."""
    for char in text:
        if char not in allowed:
            return False
    return text != ""


def placeholders(text: str) -> list[str]:
    """The names in the placeholders {NAME} of a text, sorted, each once."""
    names: set[str] = set()
    start = text.find("{")
    while start >= 0:
        end = start + 1
        while end < len(text) and text[end] in WORD_CHARS:
            end += 1
        if end > start + 1 and text[end:end + 1] == "}":
            names.add(text[start + 1:end])
        start = text.find("{", start + 1)
    return sorted(names)


def same_outer_spaces(first: str, second: str) -> bool:
    """True if both texts have as many spaces at the beginning and at the end."""
    at_start = len(first) - len(first.lstrip(" ")) == len(second) - len(second.lstrip(" "))
    at_end = len(first) - len(first.rstrip(" ")) == len(second) - len(second.rstrip(" "))
    return at_start and at_end


def is_below(key: str, group: str) -> bool:
    return key.startswith(group + ".")


def groups_above(key: str) -> list[str]:
    """The groups that contain a key: a.b.c gives a, a.b."""
    parts = key.split(".")
    return [".".join(parts[:count]) for count in range(1, len(parts))]


def read_file(path: str) -> str:
    with open(path, "r", newline="") as stream:
        return stream.read()


def write_file(path: str, text: str) -> None:
    """Write a file and create the folders it needs."""
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="") as stream:
        stream.write(text)


def check_place(path: str) -> None:
    """Make sure that a file can be written at path."""
    if os.path.isdir(path):
        raise LocalesError("is a folder: " + path)
    folder = os.path.dirname(path)
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise LocalesError("not a folder: " + folder)


# ---------------------------------------------------------------- command line


@dataclass
class Options:
    command: str
    arguments: list[str]
    folder: str = "locales"
    base: str = "en"
    ignore: list[str] = field(default_factory=list)
    create: list[str] = field(default_factory=list)
    fill: str = "empty"
    prune: bool = False
    dry_run: bool = False
    out: str = "translate"
    all: bool = False
    only: list[str] = field(default_factory=list)
    overwrite: bool = False
    strict: bool = False
    delete: bool = False


@dataclass
class CommandForm:
    """The options of a command, besides those that all commands have."""

    value_options: list[str]
    flags: list[str]


COMMANDS = {
    "check": CommandForm(["--ignore"], []),
    "sync": CommandForm(["--create", "--fill"], ["--prune", "--dry-run"]),
    "export": CommandForm(["--out", "--only"], ["--all"]),
    "import": CommandForm([], ["--overwrite", "--strict", "--delete"]),
    "rename": CommandForm([], ["--dry-run"]),
}


def parse_arguments(args: list[str]) -> Options:
    if not args or args[0] not in COMMANDS:
        raise LocalesError("usage: locales.py check|sync|export|import|rename ...")
    form = COMMANDS[args[0]]
    index = 1
    while index < len(args) and not args[index].startswith("--"):
        index += 1
    options = Options(args[0], args[1:index])
    while index < len(args):
        option = args[index]
        index += 1
        if option in form.flags:
            set_flag(options, option)
        elif option in ("--dir", "--base") or option in form.value_options:
            if index == len(args):
                raise LocalesError("missing value after " + option)
            set_value(options, option, args[index])
            index += 1
        else:
            raise LocalesError("unknown option: " + option)
    if options.command == "import" and not options.arguments:
        raise LocalesError("import needs CSVFILE")
    if options.command == "rename" and len(options.arguments) != 2:
        raise LocalesError("rename needs OLD and NEW")
    return options


def set_flag(options: Options, option: str) -> None:
    if option == "--prune":
        options.prune = True
    elif option == "--dry-run":
        options.dry_run = True
    elif option == "--all":
        options.all = True
    elif option == "--overwrite":
        options.overwrite = True
    elif option == "--strict":
        options.strict = True
    else:
        options.delete = True


def set_value(options: Options, option: str, value: str) -> None:
    if option == "--dir":
        options.folder = value
    elif option == "--base":
        options.base = value
    elif option == "--ignore":
        if value not in PROBLEM_KINDS:
            raise LocalesError("unknown kind of problem: " + value)
        options.ignore.append(value)
    elif option == "--create":
        options.create.append(value)
    elif option == "--fill":
        options.fill = value
    elif option == "--out":
        options.out = value
    else:
        options.only.append(value)


# ---------------------------------------------------------------- language files


@dataclass
class Language:
    name: str
    path: str
    content: Optional[str] = None  # the file as it is, None if there is none
    texts: dict[str, str] = field(default_factory=dict)  # by key, in the order of the file
    groups: list[str] = field(default_factory=list)  # the paths of all groups in the file

    def has(self, key: str) -> bool:
        """True if key is a text or a group."""
        return key in self.texts or key in self.groups


def add_members(language: Language, value: object, prefix: str) -> None:
    """Add the texts and groups of a JSON object to the language."""
    if not isinstance(value, dict):
        raise LocalesError("neither text nor object in " + language.path)
    for name, member in value.items():
        if name == "" or "." in name:
            raise LocalesError("bad name in " + language.path + ": " + name)
        key = prefix + name
        if isinstance(member, str):
            language.texts[key] = member
        else:
            language.groups.append(key)
            add_members(language, member, key + ".")


def load_language(name: str, path: str) -> Language:
    language = Language(name, path, read_file(path))
    try:
        data = json.loads(language.content)
    except ValueError:
        raise LocalesError("no JSON: " + path)
    add_members(language, data, "")
    return language


def load_languages(options: Options) -> dict[str, Language]:
    """All languages of the folder by name."""
    languages: dict[str, Language] = {}
    if os.path.isdir(options.folder):
        for file_name in sorted(os.listdir(options.folder)):
            if not file_name.endswith(".json"):
                continue
            name = file_name[:-len(".json")]
            path = os.path.join(options.folder, file_name)
            if consists_of(name, LANGUAGE_CHARS) and os.path.isfile(path):
                languages[name] = load_language(name, path)
    if options.base not in languages:
        raise LocalesError("no file for the base language " + options.base)
    return languages


@dataclass
class Item:
    """A text on its way into a file; parts is what is left of its path."""

    parts: list[str]
    text: str


def format_group(items: list[Item], indent: str) -> str:
    """The JSON object for a group; its members have the order of their first items."""
    members: dict[str, list[Item]] = {}
    for item in items:
        name = item.parts[0]
        if name not in members:
            members[name] = []
        members[name].append(item)
    if not members:
        return "{}"
    inner = indent + "  "
    lines: list[str] = []
    for name in members:
        group = members[name]
        if len(group[0].parts) == 1:
            value = json.dumps(group[0].text)
        else:
            value = format_group([Item(item.parts[1:], item.text) for item in group], inner)
        lines.append(inner + json.dumps(name) + ": " + value)
    return "{\n" + ",\n".join(lines) + "\n" + indent + "}"


def format_texts(texts: dict[str, str]) -> str:
    """The content of a language file with these texts."""
    return format_group([Item(key.split("."), texts[key]) for key in texts], "") + "\n"


def write_texts(language: Language, texts: dict[str, str]) -> None:
    """Write a language file if its content changes."""
    content = format_texts(texts)
    if content != language.content:
        write_file(language.path, content)


def choose_languages(
    names: list[str], languages: dict[str, Language], base_name: str
) -> list[Language]:
    """The languages with these names, sorted; without names all except the base."""
    for name in names:
        if name not in languages or name == base_name:
            raise LocalesError("no such language: " + name)
    chosen = names if names else [name for name in languages if name != base_name]
    return [languages[name] for name in sorted(set(chosen))]


def extra_keys(texts: dict[str, str], base: dict[str, str]) -> list[str]:
    return [key for key in texts if key not in base]


def compatible_keys(extras: list[str], keys: list[str]) -> list[str]:
    """Those of the extra keys that can stand beside all the other keys."""
    texts = set(keys)
    groups: set[str] = set()
    for key in keys:
        groups.update(groups_above(key))
    result: list[str] = []
    for extra in extras:
        blocked = [group for group in groups_above(extra) if group in texts]
        if extra not in groups and not blocked:
            result.append(extra)
    return result


# ---------------------------------------------------------------- check


def find_problem(base_text: str, texts: dict[str, str], key: str, ignore: list[str]) -> str:
    """The problem of a key of the base in a language, empty if there is none."""
    if key not in texts:
        return "" if "missing" in ignore else "missing"
    text = texts[key]
    if text == "" or base_text == "":
        if text == "" and base_text != "" and "empty" not in ignore:
            return "empty"
        return ""
    if "placeholders" not in ignore and placeholders(text) != placeholders(base_text):
        return "placeholders differ"
    if "spaces" not in ignore and not same_outer_spaces(text, base_text):
        return "outer spaces differ"
    return ""


def run_check(options: Options, languages: dict[str, Language]) -> int:
    base = languages[options.base].texts
    chosen = choose_languages(options.arguments, languages, options.base)
    count = 0
    for language in chosen:
        for key in base:
            problem = find_problem(base[key], language.texts, key, options.ignore)
            if problem != "":
                print(f"{language.name}: {key}: {problem}")
                count += 1
        if "extra" not in options.ignore:
            for key in extra_keys(language.texts, base):
                print(f"{language.name}: {key}: extra")
                count += 1
    print(f"{count} problems in {len(chosen)} languages")
    return 1 if count > 0 else 0


# ---------------------------------------------------------------- sync


@dataclass
class SyncResult:
    texts: dict[str, str]
    added: int = 0
    filled: int = 0
    removed: int = 0


def sync_texts(old: dict[str, str], base: dict[str, str], fill: bool, prune: bool) -> SyncResult:
    result = SyncResult({})
    for key in base:
        if key not in old:
            result.added += 1
            result.texts[key] = base[key] if fill else ""
        elif fill and old[key] == "" and base[key] != "":
            result.filled += 1
            result.texts[key] = base[key]
        else:
            result.texts[key] = old[key]
    extras = extra_keys(old, base)
    kept: list[str] = [] if prune else compatible_keys(extras, list(base))
    for key in kept:
        result.texts[key] = old[key]
    result.removed = len(extras) - len(kept)
    return result


def create_languages(options: Options, languages: dict[str, Language]) -> None:
    for name in options.create:
        if not consists_of(name, LANGUAGE_CHARS):
            raise LocalesError("bad language name: " + name)
        if name in languages:
            raise LocalesError("language exists already: " + name)
        path = os.path.join(options.folder, name + ".json")
        check_place(path)
        languages[name] = Language(name, path)


def run_sync(options: Options, languages: dict[str, Language]) -> int:
    if options.fill not in ("empty", "base"):
        raise LocalesError("bad --fill: " + options.fill)
    create_languages(options, languages)
    names = options.arguments + options.create
    base = languages[options.base].texts
    any_written = False
    for language in choose_languages(names, languages, options.base):
        result = sync_texts(language.texts, base, options.fill == "base", options.prune)
        status = "unchanged"
        if format_texts(result.texts) != language.content:
            status = "written"
            any_written = True
            if not options.dry_run:
                write_texts(language, result.texts)
        print(
            f"{language.name}: added {result.added}, filled {result.filled}, "
            f"removed {result.removed}, {status}"
        )
    return 1 if options.dry_run and any_written else 0


# ---------------------------------------------------------------- CSV


def format_row(fields: list[str]) -> str:
    cells: list[str] = []
    for text in fields:
        if "," in text or '"' in text or "\n" in text:
            cells.append('"' + text.replace('"', '""') + '"')
        else:
            cells.append(text)
    return ",".join(cells) + "\n"


def parse_rows(text: str) -> list[list[str]]:
    """The rows of a CSV file without the empty lines."""
    rows: list[list[str]] = []
    row: list[str] = []
    position = 0
    while position < len(text):
        if text[position] == "\n" and not row:
            position += 1
            continue
        if text[position] == '"':
            end = closing_quote(text, position)
            row.append(text[position + 1:end].replace('""', '"'))
            end += 1
        else:
            end = position
            while end < len(text) and text[end] not in ",\n":
                end += 1
            row.append(text[position:end])
        if text[end:end + 1] == ",":
            position = end + 1
            if position == len(text) or text[position] == "\n":
                row.append("")  # the line ends with an empty field
            else:
                continue
        else:
            position = end
        rows.append(row)
        row = []
        position += 1
    return rows


def closing_quote(text: str, start: int) -> int:
    """The place of the quote that closes the field beginning with the quote at start."""
    position = text.find('"', start + 1)
    while position >= 0 and text[position + 1:position + 2] == '"':
        position = text.find('"', position + 2)
    if position < 0:
        raise LocalesError("quote without end in CSV file")
    return position


# ---------------------------------------------------------------- export


def is_selected(key: str, only: list[str]) -> bool:
    """True if --only does not exclude the key."""
    for wanted in only:
        if key == wanted or is_below(key, wanted):
            return True
    return not only


def export_rows(options: Options, base: dict[str, str], texts: dict[str, str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for key in base:
        text = texts.get(key, "")
        untranslated = text == "" and base[key] != ""
        if (options.all or untranslated) and is_selected(key, options.only):
            rows.append([key, base[key], text])
    return rows


def run_export(options: Options, languages: dict[str, Language]) -> int:
    base = languages[options.base]
    for key in options.only:
        if not base.has(key):
            raise LocalesError("not in the base language: " + key)
    chosen = choose_languages(options.arguments, languages, options.base)
    paths = [os.path.join(options.out, language.name + ".csv") for language in chosen]
    tables = [export_rows(options, base.texts, language.texts) for language in chosen]
    for path, rows in zip(paths, tables):
        if rows:
            check_place(path)
    for language, path, rows in zip(chosen, paths, tables):
        if rows:
            header = ["key", options.base, language.name]
            write_file(path, "".join([format_row(row) for row in [header] + rows]))
        elif os.path.isfile(path):
            os.remove(path)
        print(f"{language.name}: {len(rows)} rows")
    return 0


# ---------------------------------------------------------------- import


@dataclass
class Table:
    """A CSV file with translations."""

    path: str
    language: str
    rows: list[list[str]]  # without the first one
    refused: int = 0


def load_table(path: str, languages: dict[str, Language], base_name: str) -> Table:
    if not os.path.isfile(path):
        raise LocalesError("CSV file not found: " + path)
    rows = parse_rows(read_file(path))
    for row in rows:
        if len(row) != 3:
            raise LocalesError("row without three fields in " + path)
    if not rows or rows[0][0] != "key" or rows[0][1] != base_name:
        raise LocalesError("bad first row in " + path)
    name = rows[0][2]
    if name not in languages or name == base_name:
        raise LocalesError("no such language: " + name)
    return Table(path, name, rows[1:])


def refusal(row: list[str], base: dict[str, str], current: str, overwrite: bool) -> str:
    """The reason for refusing a row, empty if there is none; current is the present text."""
    key, base_text, text = row[0], row[1], row[2]
    if key not in base:
        return "unknown key"
    if base_text != base[key]:
        return "base text changed"
    if placeholders(base_text) != placeholders(text):
        return "placeholders differ"
    if current not in ("", text) and not overwrite:
        return "already translated"
    return ""


def import_table(table: Table, texts: dict[str, str], base: dict[str, str], overwrite: bool) -> int:
    """Take over the rows of a table and report them; the result is the number of texts set."""
    texts_set = 0
    same = 0
    skipped = 0
    for row in table.rows:
        key, text = row[0], row[2]
        if text == "":
            skipped += 1
            continue
        current = texts.get(key, "")
        reason = refusal(row, base, current, overwrite)
        if reason != "":
            print(f"{table.path}: {key}: {reason}")
            table.refused += 1
        elif current == text:
            same += 1
        else:
            texts[key] = text
            texts_set += 1
    print(f"{table.path}: set {texts_set}, same {same}, skipped {skipped}, refused {table.refused}")
    return texts_set


def order_texts(texts: dict[str, str], base: dict[str, str]) -> dict[str, str]:
    """The texts in base order, then the extra ones that can stand beside them."""
    present = [key for key in base if key in texts]
    keys = present + compatible_keys(extra_keys(texts, base), present)
    return {key: texts[key] for key in keys}


def delete_tables(tables: list[Table]) -> None:
    """Delete the CSV files without refused rows."""
    refused = [os.path.normpath(table.path) for table in tables if table.refused > 0]
    for path in sorted(set([os.path.normpath(table.path) for table in tables])):
        if path not in refused:
            os.remove(path)


def run_import(options: Options, languages: dict[str, Language]) -> int:
    base = languages[options.base].texts
    tables = [load_table(path, languages, options.base) for path in options.arguments]
    changed: set[str] = set()
    for table in tables:
        texts = languages[table.language].texts
        if import_table(table, texts, base, options.overwrite) > 0:
            changed.add(table.language)
    any_refused = sum([table.refused for table in tables]) > 0
    if not (options.strict and any_refused):
        for name in sorted(changed):
            write_texts(languages[name], order_texts(languages[name].texts, base))
        if options.delete:
            delete_tables(tables)
    return 1 if any_refused else 0


# ---------------------------------------------------------------- rename


def check_rename(old: str, new: str, options: Options, languages: dict[str, Language]) -> None:
    if not languages[options.base].has(old):
        raise LocalesError("not in the base language: " + old)
    if "" in new.split("."):
        raise LocalesError("bad key: " + new)
    if old == new or is_below(old, new) or is_below(new, old):
        raise LocalesError("one key contains the other: " + old + ", " + new)
    for language in languages.values():
        if language.has(new):
            raise LocalesError(new + " exists already in " + language.path)
        for group in groups_above(new):
            if group in language.texts:
                raise LocalesError(group + " is a text in " + language.path)


def run_rename(options: Options, languages: dict[str, Language]) -> int:
    old = options.arguments[0]
    new = options.arguments[1]
    check_rename(old, new, options, languages)
    for name in sorted(languages):
        language = languages[name]
        if not language.has(old):
            continue
        texts: dict[str, str] = {}
        count = 0
        for key in language.texts:
            if key == old or is_below(key, old):
                texts[new + key[len(old):]] = language.texts[key]
                count += 1
            else:
                texts[key] = language.texts[key]
        if not options.dry_run:
            write_texts(language, texts)
        print(f"{name}: {count} keys")
    return 0


def run(args: list[str]) -> int:
    options = parse_arguments(args)
    languages = load_languages(options)
    if options.command == "check":
        return run_check(options, languages)
    if options.command == "sync":
        return run_sync(options, languages)
    if options.command == "export":
        return run_export(options, languages)
    if options.command == "import":
        return run_import(options, languages)
    return run_rename(options, languages)


def main() -> int:
    try:
        return run(sys.argv[1:])
    except LocalesError as error:
        print("locales.py: " + str(error), file=sys.stderr)
    except OSError as error:
        print("locales.py: " + str(error), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
