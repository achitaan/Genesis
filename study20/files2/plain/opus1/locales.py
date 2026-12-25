#!/usr/bin/env python3
"""locales.py - keep the translation files of a program complete.

In memory a language is a flat dictionary {key: text} in the order of its file;
groups exist only while a file is read or written. Every command works out all
results first, then changes files, and prints its output last.
"""

import csv
import io
import json
import os
import re
import sys
from dataclasses import dataclass
from types import SimpleNamespace

LANGUAGE_NAME = re.compile("[A-Za-z0-9_-]+")
PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+\}")


class LocalesError(Exception):
    """An error with exit status 2 and nothing on standard output."""


# ---------------------------------------------------------------- command line

@dataclass
class CommandSpec:
    """What a command accepts: a range for its arguments, and its options."""
    min_arguments: int = 0
    max_arguments: int = None       # None: any number
    single: tuple = ()
    repeatable: tuple = ()
    flags: tuple = ()


COMMANDS = {
    "check": CommandSpec(repeatable=("ignore",)),
    "sync": CommandSpec(single=("fill",), repeatable=("create",),
                        flags=("prune", "dry_run")),
    "export": CommandSpec(single=("out",), repeatable=("only",), flags=("all",)),
    "import": CommandSpec(min_arguments=1, flags=("overwrite", "strict", "delete")),
    "rename": CommandSpec(min_arguments=2, max_arguments=2, flags=("dry_run",)),
}
DEFAULTS = {"dir": "locales", "base": "en", "fill": "empty", "out": "translate"}


def parse_command_line(args):
    """Return (command, its arguments, namespace with its options)."""
    if not args or args[0] not in COMMANDS:
        raise LocalesError("usage: locales.py check|sync|export|import|rename ...")
    command, spec = args[0], COMMANDS[args[0]]
    first_option = next((i for i, arg in enumerate(args) if arg.startswith("--")),
                        len(args))
    arguments = args[1:first_option]
    if len(arguments) < spec.min_arguments or (
            spec.max_arguments is not None and len(arguments) > spec.max_arguments):
        raise LocalesError(f"wrong number of arguments for {command}")
    return command, arguments, parse_options(args[first_option:], spec)


def parse_options(args, spec):
    single = {f"--{name}": name for name in spec.single + ("dir", "base")}
    repeatable = {f"--{name}": name for name in spec.repeatable}
    flags = {f"--{name.replace('_', '-')}": name for name in spec.flags}
    values = {name: DEFAULTS[name] for name in single.values()}
    values.update({name: [] for name in repeatable.values()})
    values.update({name: False for name in flags.values()})
    rest = iter(args)
    for option in rest:
        if option in flags:
            values[flags[option]] = True
            continue
        if option not in single and option not in repeatable:
            raise LocalesError(f"unknown option {option!r}")
        value = next(rest, None)
        if value is None:
            raise LocalesError(f"{option} needs a value")
        if option in single:
            values[single[option]] = value
        else:
            values[repeatable[option]].append(value)
    return SimpleNamespace(**values)


# ----------------------------------------------------------------------- files

def read_text(path):
    with open(path, "rb") as file:
        return os.fsdecode(file.read())


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as file:
        file.write(os.fsencode(text))


def check_writable(path):
    """Make sure that path can be a file: no folder there, no file above it."""
    if os.path.isdir(path):
        raise LocalesError(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise LocalesError(f"{folder} is not a folder")


# ------------------------------------------------------------------------ keys

def ancestors(key):
    """Yield the groups that a key needs: a.b.c gives a.b and a."""
    while "." in key:
        key = key.rpartition(".")[0]
        yield key


def is_in(key, path):
    """Tell whether key is the text path or a text of the group path."""
    return key == path or key.startswith(path + ".")


def conflicting(keys, others):
    """Return those of keys that cannot stand in one file with all of others.

    Two keys conflict if one is a text where the other needs a group.
    """
    others = set(others)
    groups = {group for other in others for group in ancestors(other)}
    return {key for key in keys
            if key in groups or any(group in others for group in ancestors(key))}


def placeholders(text):
    return set(PLACEHOLDER.findall(text))


# -------------------------------------------------------------- language files

def flatten(group, prefix=""):
    """Return {key: text} for a group as read from JSON."""
    texts = {}
    for name, value in group.items():
        if not name or "." in name:
            raise ValueError(f"bad name {name!r}")
        if isinstance(value, str):
            texts[prefix + name] = value
        elif isinstance(value, dict):
            texts.update(flatten(value, f"{prefix}{name}."))
        else:
            raise ValueError(f"{prefix}{name} is neither a text nor a group")
    return texts


def parse_language(content):
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return flatten(data)


def format_language(texts):
    """Return the content of a language file with these texts."""
    root = {}
    for key, text in texts.items():
        *groups, name = key.split(".")
        members = root
        for group in groups:
            members = members.setdefault(group, {})
        members[name] = text
    return json.dumps(root, indent=2) + "\n"


class Catalog:
    """All languages of a folder."""

    def __init__(self, folder, base):
        self._folder = folder
        self._contents = {}         # language -> content of its file
        self.languages = {}         # language -> {key: text}
        for filename in sorted(os.listdir(folder)):
            path = os.path.join(folder, filename)
            language, extension = os.path.splitext(filename)
            if (extension == ".json" and LANGUAGE_NAME.fullmatch(language)
                    and not os.path.isdir(path)):
                self._load(language, path)
        if base not in self.languages:
            raise LocalesError(f"the base language {base!r} does not exist")
        self.base_name = base
        self.base = self.languages[base]

    def _load(self, language, path):
        content = read_text(path)
        try:
            self.languages[language] = parse_language(content)
        except ValueError as error:
            raise LocalesError(f"{path}: {error}")
        self._contents[language] = content

    def _path(self, language):
        return os.path.join(self._folder, language + ".json")

    def is_translation(self, language):
        return language in self.languages and language != self.base_name

    def select(self, names):
        """Return the sorted languages for LANG arguments."""
        for name in names:
            if not self.is_translation(name):
                raise LocalesError(f"{name!r} is not a language to work on")
        return sorted(set(names) or self.languages.keys() - {self.base_name})

    def create(self, language):
        if not LANGUAGE_NAME.fullmatch(language):
            raise LocalesError(f"bad language name {language!r}")
        if os.path.lexists(self._path(language)):
            raise LocalesError(f"language {language} exists already")
        self.languages[language] = {}

    def arrange(self, language):
        """Bring the texts into the order for writing: base keys, then extra keys.

        Extra keys that conflict with a base key of the language are removed.
        Return the number of these.
        """
        texts = self.languages[language]
        ordered = {key: texts[key] for key in self.base if key in texts}
        extra = [key for key in texts if key not in self.base]
        removed = conflicting(extra, ordered)
        ordered.update((key, texts[key]) for key in extra if key not in removed)
        self.languages[language] = ordered
        return len(removed)

    def is_changed(self, language):
        """Tell whether writing the language would change its file."""
        return format_language(self.languages[language]) != self._contents.get(language)

    def write(self, language):
        if self.is_changed(language):
            write_text(self._path(language), format_language(self.languages[language]))


# ----------------------------------------------------------------------- check

def outer_spaces(text):
    return (len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" ")))


def both(base, text):
    """Tell whether both texts are present and not empty."""
    return bool(base) and bool(text)


# kind: (problem as shown, test for the text of the base and that of the language,
# which are None if the key does not exist); in the order of their importance
PROBLEMS = {
    "missing": ("missing", lambda base, text: text is None),
    "empty": ("empty", lambda base, text: text == "" and bool(base)),
    "extra": ("extra", lambda base, text: base is None),
    "placeholders": ("placeholders differ", lambda base, text:
                     both(base, text) and placeholders(base) != placeholders(text)),
    "spaces": ("outer spaces differ", lambda base, text:
               both(base, text) and outer_spaces(base) != outer_spaces(text)),
}


def command_check(names, options, catalog):
    for kind in options.ignore:
        if kind not in PROBLEMS:
            raise LocalesError(f"unknown kind {kind!r}")
    tests = [test for kind, test in PROBLEMS.items() if kind not in options.ignore]
    languages = catalog.select(names)
    lines = []
    for language in languages:
        texts = catalog.languages[language]
        for key in {**catalog.base, **texts}:
            base, text = catalog.base.get(key), texts.get(key)
            problem = next((shown for shown, applies in tests if applies(base, text)),
                           None)
            if problem:
                lines.append(f"{language}: {key}: {problem}")
    count = len(lines)
    lines.append(f"{count} problems in {len(languages)} languages")
    return int(count > 0), lines


# ------------------------------------------------------------------------ sync

def command_sync(names, options, catalog):
    if options.fill not in ("empty", "base"):
        raise LocalesError(f"bad value {options.fill!r} for --fill")
    created = set(options.create)
    for language in created:
        catalog.create(language)
    languages = catalog.select([*names, *created])
    lines, changed = [], []
    for language in languages:
        counts = sync_language(catalog, language, options.fill == "base", options.prune)
        if catalog.is_changed(language):
            changed.append(language)
        status = "written" if language in changed else "unchanged"
        lines.append(f"{language}: {counts}, {status}")
    if options.dry_run:
        return int(bool(changed)), lines
    for language in changed:
        catalog.write(language)
    return 0, lines


def sync_language(catalog, language, fill, prune):
    """Give a language the keys of the base; return the counts as shown."""
    texts = catalog.languages[language]
    added = filled = removed = 0
    for key, base_text in catalog.base.items():
        if key not in texts:
            texts[key] = base_text if fill else ""
            added += 1
        elif fill and base_text and not texts[key]:
            texts[key] = base_text
            filled += 1
    if prune:
        for key in texts.keys() - catalog.base.keys():
            del texts[key]
            removed += 1
    removed += catalog.arrange(language)
    return f"added {added}, filled {filled}, removed {removed}"


# ---------------------------------------------------------------------- export

def format_csv(rows):
    return "".join(",".join(map(format_field, row)) + "\n" for row in rows)


def format_field(text):
    if any(character in text for character in ',"\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def command_export(names, options, catalog):
    languages = catalog.select(names)
    keys = select_keys(catalog.base, options.only)
    contents, lines = {}, []
    for language in languages:
        texts = catalog.languages[language]
        rows = [(key, catalog.base[key], texts.get(key, "")) for key in keys
                if options.all or (catalog.base[key] and not texts.get(key))]
        path = os.path.join(options.out, language + ".csv")
        header = ("key", catalog.base_name, language)
        contents[path] = format_csv([header, *rows]) if rows else None
        lines.append(f"{language}: {len(rows)} rows")
    for path, content in contents.items():
        if content is not None or os.path.lexists(path):
            check_writable(path)
    for path, content in contents.items():
        if content is not None:
            write_text(path, content)
        elif os.path.lexists(path):
            os.remove(path)
    return 0, lines


def select_keys(base, only):
    """Return the keys of the base that --only allows."""
    if not only:
        return list(base)
    for path in only:
        if not any(is_in(key, path) for key in base):
            raise LocalesError(f"the base language does not have {path!r}")
    return [key for key in base if any(is_in(key, path) for path in only)]


# ---------------------------------------------------------------------- import

@dataclass
class CsvFile:
    path: str
    language: str
    rows: list


def read_csv(path, catalog):
    csv.field_size_limit(sys.maxsize)
    reader = csv.reader(io.StringIO(read_text(path), newline=""))
    try:
        rows = [row for row in reader if row]
    except csv.Error as error:
        raise LocalesError(f"{path}: {error}")
    if not rows or any(len(row) != 3 for row in rows):
        raise LocalesError(f"{path}: not three fields in every row")
    key, base, language = rows[0]
    if (key != "key" or base != catalog.base_name
            or not catalog.is_translation(language)):
        raise LocalesError(f"{path}: bad first row")
    return CsvFile(path, language, rows[1:])


def judge_row(row, base, texts, overwrite):
    """Return (what happens to a row, the reason if it is refused)."""
    key, source, text = row
    if not text:
        return "skipped", None
    if key not in base:
        return "refused", "unknown key"
    if source != base[key]:
        return "refused", "base text changed"
    if placeholders(source) != placeholders(text):
        return "refused", "placeholders differ"
    if texts.get(key) == text:
        return "same", None
    if texts.get(key) and not overwrite:
        return "refused", "already translated"
    return "set", None


def command_import(paths, options, catalog):
    files = [read_csv(path, catalog) for path in paths]
    lines, changed, refused_paths = [], set(), set()
    for file in files:
        texts = catalog.languages[file.language]
        counts = {"set": 0, "same": 0, "skipped": 0, "refused": 0}
        for row in file.rows:
            result, reason = judge_row(row, catalog.base, texts, options.overwrite)
            counts[result] += 1
            if result == "set":
                texts[row[0]] = row[2]
            elif result == "refused":
                lines.append(f"{file.path}: {row[0]}: {reason}")
        lines.append(f"{file.path}: " + ", ".join(
            f"{result} {count}" for result, count in counts.items()))
        if counts["set"]:
            changed.add(file.language)
        if counts["refused"]:
            refused_paths.add(os.path.normpath(file.path))
    if not (options.strict and refused_paths):
        for language in sorted(changed):
            catalog.arrange(language)
            catalog.write(language)
        if options.delete:
            for path in {os.path.normpath(path) for path in paths} - refused_paths:
                os.remove(path)
    return int(bool(refused_paths)), lines


# ---------------------------------------------------------------------- rename

def command_rename(arguments, options, catalog):
    old, new = arguments
    check_rename(old, new, catalog)
    lines, changed = [], []
    for language, texts in sorted(catalog.languages.items()):
        count = sum(is_in(key, old) for key in texts)
        if count:
            catalog.languages[language] = {
                new + key[len(old):] if is_in(key, old) else key: text
                for key, text in texts.items()}
            changed.append(language)
            lines.append(f"{language}: {count} keys")
    if not options.dry_run:
        for language in changed:
            catalog.write(language)
    return 0, lines


def check_rename(old, new, catalog):
    if not any(is_in(key, old) for key in catalog.base):
        raise LocalesError(f"the base language does not have {old!r}")
    if "" in new.split("."):
        raise LocalesError(f"bad key {new!r}")
    if is_in(old, new) or is_in(new, old):
        raise LocalesError(f"{old} and {new} are the same or one contains the other")
    for language, texts in catalog.languages.items():
        if new in texts or conflicting([new], texts):
            raise LocalesError(f"{language} has no place for {new}")


# ---------------------------------------------------------------- main program

COMMAND_FUNCTIONS = {
    "check": command_check,
    "sync": command_sync,
    "export": command_export,
    "import": command_import,
    "rename": command_rename,
}


def main():
    try:
        command, arguments, options = parse_command_line(sys.argv[1:])
        catalog = Catalog(options.dir, options.base)
        status, lines = COMMAND_FUNCTIONS[command](arguments, options, catalog)
    except (LocalesError, OSError) as error:
        print(f"locales.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(os.fsencode("".join(line + "\n" for line in lines)))
    return status


if __name__ == "__main__":
    sys.exit(main())
