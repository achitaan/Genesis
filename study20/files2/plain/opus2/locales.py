#!/usr/bin/env python3
"""locales.py - keep the translation files of a program complete."""

import csv
import io
import json
import os
import re
import sys

USAGE = """usage: locales.py COMMAND ARGUMENTS [options]
  check [LANG]... [--ignore KIND]...
  sync [LANG]... [--create LANG]... [--fill empty|base] [--prune] [--dry-run]
  export [LANG]... [--out DIR] [--all] [--only KEY]...
  import CSVFILE... [--overwrite] [--strict] [--delete]
  rename OLD NEW [--dry-run]
all commands: [--dir DIR] [--base LANG]"""

LANGUAGE_NAME = re.compile(r"[A-Za-z0-9_-]+")
PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+\}")


class Error(Exception):
    """A problem that ends the program with exit status 2."""


# ---------------------------------------------------------------- command line

FLAG, VALUE, LIST = "flag", "value", "list"

COMMON_OPTIONS = {"--dir": VALUE, "--base": VALUE}


def parse_arguments(args, kinds):
    """Split args into the leading arguments and a dictionary of all options.

    kinds maps each option to FLAG, VALUE or LIST. Options that are not given
    are False, None or [] in the result.
    """
    count = 0
    while count < len(args) and not args[count].startswith("--"):
        count += 1
    defaults = {FLAG: False, VALUE: None}
    options = {name: [] if kind == LIST else defaults[kind]
               for name, kind in kinds.items()}
    rest = iter(args[count:])
    for name in rest:
        if name not in kinds:
            raise Error(f"unexpected argument: {name}\n{USAGE}")
        if kinds[name] == FLAG:
            options[name] = True
            continue
        value = next(rest, None)
        if value is None:
            raise Error(f"{name} needs a value")
        if kinds[name] == LIST:
            options[name].append(value)
        else:
            options[name] = value
    return args[:count], options


# ---------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="utf-8", newline="") as file:
            return file.read()
    except (OSError, UnicodeDecodeError) as error:
        raise Error(f"cannot read {path}: {error}") from error


class Changes:
    """File changes that are collected first and carried out together."""

    def __init__(self):
        self.contents = {}
        self.deleted = []

    def write(self, path, content):
        self.contents[path] = content

    def delete(self, path):
        self.deleted.append(path)

    def apply(self):
        for path in self.contents:
            check_writable(path)
        for path, content in self.contents.items():
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as file:
                file.write(content)
        for path in self.deleted:
            if os.path.isfile(path):
                os.remove(path)


def check_writable(path):
    """Raise an error if path is a folder or would need a folder where a file is."""
    if os.path.isdir(path):
        raise Error(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise Error(f"{folder} is not a folder")


# ---------------------------------------------------------------- keys and texts

def is_below(key, group):
    return key.startswith(group + ".")


def groups_above(key):
    """The paths of all groups that the key needs: a.b.c gives a and a.b."""
    names = key.split(".")
    return [".".join(names[:count]) for count in range(1, len(names))]


class KeyConflicts:
    """Tells which keys cannot stand in one file together with the given keys."""

    def __init__(self, keys):
        self.keys = set(keys)
        self.groups = {group for key in self.keys for group in groups_above(key)}

    def __contains__(self, key):
        return key in self.groups or any(group in self.keys for group in groups_above(key))


def placeholders(text):
    return set(PLACEHOLDER.findall(text))


def outer_spaces(text):
    """The numbers of spaces at the beginning and at the end."""
    return len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" "))


# ---------------------------------------------------------------- language files

class Language:
    """The texts of a language file by key, in the order of the file.

    While texts are being imported, texts may have keys that cannot stand in
    one file together (a and a.b); arrange() resolves that.
    """

    def __init__(self, name, path):
        self.name = name
        self.path = path
        self.original = None  # content of the file; None if there is no file yet
        self.texts = {}
        self.groups = set()  # also the empty ones

    @classmethod
    def read(cls, name, path):
        language = cls(name, path)
        language.original = read_text(path)
        try:
            members = json.loads(language.original)
        except (ValueError, RecursionError) as error:
            raise Error(f"{path}: not valid JSON: {error}") from error
        if not isinstance(members, dict):
            raise Error(f"{path}: not a JSON object")
        language._add_members(members, "")
        return language

    def _add_members(self, members, prefix):
        for name, value in members.items():
            key = prefix + name
            if not name or "." in name:
                raise Error(f"{self.path}: bad member name: {key}")
            if isinstance(value, str):
                self.texts[key] = value
            elif isinstance(value, dict):
                self.groups.add(key)
                self._add_members(value, key + ".")
            else:
                raise Error(f"{self.path}: {key} is neither a text nor a group")

    def has(self, path):
        """Whether path is a text or a group of the file."""
        return path in self.texts or path in self.groups

    def keys_at(self, path):
        """The key path itself or the keys below the group path."""
        return [key for key in self.texts if key == path or is_below(key, path)]

    def is_untranslated(self, key):
        return not self.texts.get(key)

    def arrange(self, base):
        """Put the base keys first, in base order, then the extra keys.

        Extra keys that cannot stand beside a base key of this language are removed.
        """
        present = [key for key in base.texts if key in self.texts]
        conflicts = KeyConflicts(present)
        extra = [key for key in self.texts
                 if key not in base.texts and key not in conflicts]
        self.texts = {key: self.texts[key] for key in present + extra}

    def render(self):
        """The content of the file for the present texts."""
        root = {}
        for key, text in self.texts.items():
            *groups, name = key.split(".")
            members = root
            for group in groups:
                members = members.setdefault(group, {})
            members[name] = text
        return json.dumps(root, indent=2) + "\n"

    def save(self, changes):
        """Plan to write the file if its content changes; tell whether it does."""
        content = self.render()
        if content == self.original:
            return False
        changes.write(self.path, content)
        return True


class Catalog:
    """All language files of a folder."""

    def __init__(self, folder, base_name):
        self.folder = folder
        self.languages = {}
        try:
            filenames = sorted(os.listdir(folder))
        except OSError as error:
            raise Error(f"cannot read folder {folder}: {error}") from error
        for filename in filenames:
            name, extension = os.path.splitext(filename)
            path = os.path.join(folder, filename)
            if extension == ".json" and LANGUAGE_NAME.fullmatch(name) and os.path.isfile(path):
                self.languages[name] = Language.read(name, path)
        if base_name not in self.languages:
            raise Error(f"no file for the base language {base_name} in {folder}")
        self.base = self.languages[base_name]

    def all(self):
        """All languages with the base, sorted by name."""
        return [self.languages[name] for name in sorted(self.languages)]

    def translation(self, name):
        """The existing language name, which must not be the base."""
        if name not in self.languages or name == self.base.name:
            raise Error(f"not a language to translate to: {name}")
        return self.languages[name]

    def select(self, names):
        """The named languages, or all except the base, sorted by name."""
        if not names:
            names = [name for name in self.languages if name != self.base.name]
        return [self.translation(name) for name in sorted(set(names))]

    def create(self, name):
        if not LANGUAGE_NAME.fullmatch(name):
            raise Error(f"bad language name: {name}")
        if name in self.languages:
            raise Error(f"language exists already: {name}")
        self.languages[name] = Language(name, os.path.join(self.folder, name + ".json"))


# ---------------------------------------------------------------- CSV files

def csv_row(fields):
    return ",".join('"' + field.replace('"', '""') + '"' if re.search('[,"\n]', field) else field
                    for field in fields) + "\n"


def read_translations(path, catalog):
    """Read a CSV file; return its language and its rows without the first one."""
    content = read_text(path)
    csv.field_size_limit(max(len(content), 1))
    try:
        rows = [row for row in csv.reader(io.StringIO(content, newline="")) if row]
    except csv.Error as error:
        raise Error(f"{path}: {error}") from error
    if not rows or any(len(row) != 3 for row in rows):
        raise Error(f"{path}: every row must have three fields")
    title, base_name, name = rows[0]
    if title != "key" or base_name != catalog.base.name:
        raise Error(f"{path}: the first row must be key,{catalog.base.name},LANG")
    return catalog.translation(name), rows[1:]


# ---------------------------------------------------------------- check

PROBLEMS = {
    "missing": "missing",
    "empty": "empty",
    "extra": "extra",
    "placeholders": "placeholders differ",
    "spaces": "outer spaces differ",
}


def problem_kinds(base_text, text):
    """The kinds of all problems of a key, in the order of PROBLEMS.

    A text is None if the language does not have the key.
    """
    if text is None:
        return ["missing"]
    if base_text is None:
        return ["extra"]
    if not text:
        return ["empty"] if base_text else []
    kinds = []
    if base_text:
        if placeholders(base_text) != placeholders(text):
            kinds.append("placeholders")
        if outer_spaces(base_text) != outer_spaces(text):
            kinds.append("spaces")
    return kinds


def command_check(catalog, names, options, changes):
    ignored = set(options["--ignore"])
    if not ignored <= PROBLEMS.keys():
        raise Error("unknown kind of problem for --ignore")
    base = catalog.base
    languages = catalog.select(names)
    lines = []
    for language in languages:
        extra = [key for key in language.texts if key not in base.texts]
        for key in [*base.texts, *extra]:
            kinds = problem_kinds(base.texts.get(key), language.texts.get(key))
            reported = [kind for kind in kinds if kind not in ignored]
            if reported:
                lines.append(f"{language.name}: {key}: {PROBLEMS[reported[0]]}")
    summary = f"{len(lines)} problems in {len(languages)} languages"
    return lines + [summary], 1 if lines else 0


# ---------------------------------------------------------------- sync

def sync_language(language, base, fill, prune):
    """Give the language the keys of the base; return the numbers added, filled, removed."""
    added = filled = 0
    for key, base_text in base.texts.items():
        if key not in language.texts:
            language.texts[key] = base_text if fill else ""
            added += 1
        elif fill and base_text and not language.texts[key]:
            language.texts[key] = base_text
            filled += 1
    before = len(language.texts)
    if prune:
        language.texts = {key: language.texts[key] for key in base.texts}
    else:
        language.arrange(base)
    return added, filled, before - len(language.texts)


def command_sync(catalog, names, options, changes):
    if options["--fill"] not in (None, "empty", "base"):
        raise Error("--fill must be empty or base")
    created = set(options["--create"])
    languages = catalog.select(names) if names or not created else []
    for name in created:
        catalog.create(name)
        languages.append(catalog.languages[name])
    languages.sort(key=lambda language: language.name)

    lines = []
    any_written = False
    for language in languages:
        added, filled, removed = sync_language(
            language, catalog.base, options["--fill"] == "base", options["--prune"])
        written = language.save(changes)
        any_written = any_written or written
        lines.append(f"{language.name}: added {added}, filled {filled}, removed {removed}, "
                     + ("written" if written else "unchanged"))
    return lines, 1 if options["--dry-run"] and any_written else 0


# ---------------------------------------------------------------- export

def keys_to_export(base, only):
    """The base keys that --only allows, in base order."""
    for path in only:
        if not base.has(path):
            raise Error(f"the base has no key or group {path}")
    if not only:
        return list(base.texts)
    chosen = {key for path in only for key in base.keys_at(path)}
    return [key for key in base.texts if key in chosen]


def command_export(catalog, names, options, changes):
    base = catalog.base
    folder = "translate" if options["--out"] is None else options["--out"]
    languages = catalog.select(names)
    keys = keys_to_export(base, options["--only"])
    lines = []
    for language in languages:
        rows = [(key, base.texts[key], language.texts.get(key, "")) for key in keys
                if options["--all"] or (base.texts[key] and language.is_untranslated(key))]
        path = os.path.join(folder, language.name + ".csv")
        if rows:
            header = ("key", base.name, language.name)
            changes.write(path, "".join(map(csv_row, [header, *rows])))
        else:
            changes.delete(path)
        lines.append(f"{language.name}: {len(rows)} rows")
    return lines, 0


# ---------------------------------------------------------------- import

SET, SAME, SKIPPED = "set", "same", "skipped"


def import_row(row, language, base, overwrite):
    """Handle one row; return SET, SAME, SKIPPED or the reason for refusing it."""
    key, base_text, text = row
    if not text:
        return SKIPPED
    if key not in base.texts:
        return "unknown key"
    if base_text != base.texts[key]:
        return "base text changed"
    if placeholders(base_text) != placeholders(text):
        return "placeholders differ"
    if language.texts.get(key) == text:
        return SAME
    if not language.is_untranslated(key) and not overwrite:
        return "already translated"
    language.texts[key] = text
    return SET


def command_import(catalog, paths, options, changes):
    if not paths:
        raise Error("import needs a CSV file")
    files = [(path, *read_translations(path, catalog)) for path in paths]
    lines = []
    changed = {}
    accepted = []
    for path, language, rows in files:
        counts = {SET: 0, SAME: 0, SKIPPED: 0}
        refused = 0
        for row in rows:
            result = import_row(row, language, catalog.base, options["--overwrite"])
            if result in counts:
                counts[result] += 1
            else:
                refused += 1
                lines.append(f"{path}: {row[0]}: {result}")
        lines.append(f"{path}: set {counts[SET]}, same {counts[SAME]}, "
                     f"skipped {counts[SKIPPED]}, refused {refused}")
        if counts[SET]:
            changed[language.name] = language
        if not refused:
            accepted.append(path)

    any_refused = len(accepted) < len(files)
    if not (options["--strict"] and any_refused):
        for language in changed.values():
            language.arrange(catalog.base)
            language.save(changes)
        if options["--delete"]:
            for path in accepted:
                changes.delete(path)
    return lines, 1 if any_refused else 0


# ---------------------------------------------------------------- rename

def check_rename(catalog, old, new):
    if not catalog.base.has(old):
        raise Error(f"the base has no key or group {old}")
    if not all(new.split(".")):
        raise Error(f"not a valid key: {new}")
    if old == new or is_below(old, new) or is_below(new, old):
        raise Error(f"{old} and {new} overlap")
    for language in catalog.all():
        if language.has(new):
            raise Error(f"{language.name} has {new} already")
        for group in groups_above(new):
            if group in language.texts:
                raise Error(f"{group} is a text in {language.name}")


def command_rename(catalog, arguments, options, changes):
    if len(arguments) != 2:
        raise Error("rename needs OLD and NEW")
    old, new = arguments
    check_rename(catalog, old, new)
    lines = []
    for language in catalog.all():
        if not language.has(old):
            continue
        renamed = set(language.keys_at(old))
        language.texts = {new + key[len(old):] if key in renamed else key: text
                          for key, text in language.texts.items()}
        language.save(changes)
        lines.append(f"{language.name}: {len(renamed)} keys")
    return lines, 0


# ---------------------------------------------------------------- main program

# Each command is a function (catalog, arguments, options, changes) that plans
# its file changes and returns its output lines and the exit status.
COMMANDS = {
    "check": (command_check, {"--ignore": LIST}),
    "sync": (command_sync, {"--create": LIST, "--fill": VALUE, "--prune": FLAG,
                            "--dry-run": FLAG}),
    "export": (command_export, {"--out": VALUE, "--all": FLAG, "--only": LIST}),
    "import": (command_import, {"--overwrite": FLAG, "--strict": FLAG, "--delete": FLAG}),
    "rename": (command_rename, {"--dry-run": FLAG}),
}


def run(args):
    if not args or args[0] not in COMMANDS:
        raise Error(USAGE)
    command, kinds = COMMANDS[args[0]]
    arguments, options = parse_arguments(args[1:], {**COMMON_OPTIONS, **kinds})
    folder = "locales" if options["--dir"] is None else options["--dir"]
    base_name = "en" if options["--base"] is None else options["--base"]
    catalog = Catalog(folder, base_name)
    changes = Changes()
    lines, status = command(catalog, arguments, options, changes)
    if not options.get("--dry-run"):
        changes.apply()
    return lines, status


def main():
    try:
        lines, status = run(sys.argv[1:])
    except (Error, OSError) as error:
        print(f"locales.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.write("".join(line + "\n" for line in lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
