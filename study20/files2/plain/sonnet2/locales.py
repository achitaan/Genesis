#!/usr/bin/env python3
"""locales.py - keep the translation files of a program complete.

A language file is handled as a flat, ordered mapping from dotted keys to
texts; the nesting is only rebuilt when a file is written. Every command reads
and validates everything it needs before it changes any file, so that an error
(exit status 2) leaves no trace.
"""

import csv
import io
import json
import os
import re
import sys

LANGUAGE_NAME = re.compile(r"[A-Za-z0-9_-]+")
PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+\}")


class Error(Exception):
    """Wrong usage or unusable input."""


# ---------------------------------------------------------------- keys

def prefixes(key):
    """The paths of the groups that contain `key`, outermost first."""
    parts = key.split(".")
    return [".".join(parts[:i]) for i in range(1, len(parts))]


def is_at_or_below(key, path):
    return key == path or key.startswith(path + ".")


def extra_keys(texts, base_keys):
    """The keys of `texts` that the base does not have, in their order."""
    return [key for key in texts if key not in base_keys]


def compatible_extras(texts, base_keys, present):
    """Extra keys that can stand beside the base keys in `present`.

    A key cannot stand beside another if one of them is a text where the other
    needs a group.
    """
    groups = {group for key in present for group in prefixes(key)}
    return [
        key for key in extra_keys(texts, base_keys)
        if key not in groups and not any(p in present for p in prefixes(key))
    ]


# ---------------------------------------------------------------- files

def read_ascii(path):
    try:
        with open(path, encoding="ascii", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError) as error:
        raise Error(f"cannot read {path}: {error}") from error


def write_text(path, content):
    with open(path, "w", encoding="ascii", newline="") as handle:
        handle.write(content)


class LanguageFile:
    """One LANG.json: its texts by key, and which groups it contains."""

    def __init__(self, path, content=None):
        self.path = path
        self.content = content  # None if the file does not exist yet
        self.texts = {}
        self.groups = set()
        if content is not None:
            self._parse(content)

    def _parse(self, content):
        try:
            tree = json.loads(content)
        except (ValueError, RecursionError) as error:
            raise Error(f"{self.path}: not a JSON file: {error}") from error
        if not isinstance(tree, dict):
            raise Error(f"{self.path}: not an object")
        self._flatten(tree, "")

    def _flatten(self, group, prefix):
        for name, value in group.items():
            if not name or "." in name:
                raise Error(f"{self.path}: bad member name {name!r}")
            key = prefix + name
            if isinstance(value, str):
                self.texts[key] = value
            elif isinstance(value, dict):
                self.groups.add(key)
                self._flatten(value, key + ".")
            else:
                raise Error(f"{self.path}: {key} is neither text nor group")

    def has(self, path):
        return path in self.texts or path in self.groups

    def differs_from(self, texts):
        return render_json(texts) != self.content

    def save(self, texts):
        """Write `texts`, but only if that changes the file."""
        if self.differs_from(texts):
            write_text(self.path, render_json(texts))


ESCAPES = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\t": "\\t"}


def quote(text):
    def escape(char):
        if char in ESCAPES:
            return ESCAPES[char]
        if " " <= char <= "~":
            return char
        # Not expected in these files; keep the output valid ASCII JSON.
        return json.dumps(char)[1:-1]

    return '"' + "".join(map(escape, text)) + '"'


def render_json(texts):
    """The canonical layout of a language file with these texts, in order."""
    tree = {}
    for key, text in texts.items():
        *groups, name = key.split(".")
        node = tree
        for group in groups:
            node = node.setdefault(group, {})
        node[name] = text

    def render(node, indent):
        if not node:
            return "{}"
        inner = indent + "  "
        members = [
            inner + quote(name) + ": "
            + (quote(value) if isinstance(value, str) else render(value, inner))
            for name, value in node.items()
        ]
        return "{\n" + ",\n".join(members) + "\n" + indent + "}"

    return render(tree, "") + "\n"


class Project:
    """All language files of a folder."""

    def __init__(self, folder, base_name):
        self.folder = folder
        self.base_name = base_name
        self.files = {}
        try:
            names = os.listdir(folder)
        except OSError as error:
            raise Error(f"cannot read folder {folder}: {error}") from error
        for name in names:
            stem, extension = os.path.splitext(name)
            path = os.path.join(folder, name)
            if (extension == ".json" and LANGUAGE_NAME.fullmatch(stem)
                    and os.path.isfile(path)):
                self.files[stem] = LanguageFile(path, read_ascii(path))
        if base_name not in self.files:
            raise Error(f"no base language file for {base_name}")

    @property
    def base(self):
        return self.files[self.base_name]

    def others(self):
        return sorted(name for name in self.files if name != self.base_name)

    def select(self, names):
        """The languages meant by LANG arguments (all if there are none)."""
        for name in names:
            if name == self.base_name or name not in self.files:
                raise Error(f"not a language to work on: {name}")
        return sorted(set(names)) if names else self.others()

    def create(self, name):
        if not LANGUAGE_NAME.fullmatch(name):
            raise Error(f"bad language name: {name}")
        path = os.path.join(self.folder, name + ".json")
        if name in self.files or os.path.lexists(path):
            raise Error(f"language exists already: {name}")
        self.files[name] = LanguageFile(path)


# ---------------------------------------------------------------- check

def outer_spaces(text):
    return (len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" ")))


def placeholders(text):
    return set(PLACEHOLDER.findall(text))


PROBLEMS = {
    "missing": "missing",
    "empty": "empty",
    "extra": "extra",
    "placeholders": "placeholders differ",
    "spaces": "outer spaces differ",
}


def problem_kinds(base_text, text):
    """All kinds that apply to one key, in order of priority.

    None stands for a key that the file does not have.
    """
    if text is None:
        yield "missing"
    elif base_text is None:
        yield "extra"
    else:
        if text == "" and base_text != "":
            yield "empty"
        if text and base_text:
            if placeholders(text) != placeholders(base_text):
                yield "placeholders"
            if outer_spaces(text) != outer_spaces(base_text):
                yield "spaces"


def command_check(project, args):
    languages = project.select(args.positional)
    base = project.base.texts
    lines = []
    for language in languages:
        texts = project.files[language].texts
        for key in [*base, *extra_keys(texts, base)]:
            for kind in problem_kinds(base.get(key), texts.get(key)):
                if kind not in args.ignore:
                    lines.append(f"{language}: {key}: {PROBLEMS[kind]}")
                    break
    status = 1 if lines else 0
    lines.append(f"{len(lines)} problems in {len(languages)} languages")
    return lines, status


# ---------------------------------------------------------------- sync

def synchronise(base, texts, fill_base, prune):
    """Return the new texts and the numbers of added, filled, removed keys."""
    result = {}
    added = filled = 0
    for key, base_text in base.items():
        if key not in texts:
            added += 1
            result[key] = base_text if fill_base else ""
        elif fill_base and not texts[key] and base_text:
            filled += 1
            result[key] = base_text
        else:
            result[key] = texts[key]
    extras = extra_keys(texts, base)
    kept = [] if prune else compatible_extras(texts, base, base)
    result.update((key, texts[key]) for key in kept)
    return result, added, filled, len(extras) - len(kept)


def command_sync(project, args):
    for name in dict.fromkeys(args.create):
        project.create(name)
    names = [*args.positional, *args.create]
    languages = project.select(names)
    lines, writes = [], []
    for language in languages:
        file = project.files[language]
        texts, added, filled, removed = synchronise(
            project.base.texts, file.texts, args.fill == "base", args.prune)
        changed = file.differs_from(texts)
        if changed:
            writes.append((file, texts))
        lines.append(
            f"{language}: added {added}, filled {filled}, removed {removed}, "
            + ("written" if changed else "unchanged"))
    if args.dry_run:
        return lines, 1 if writes else 0
    for file, texts in writes:
        file.save(texts)
    return lines, 0


# ---------------------------------------------------------------- export

def csv_field(text):
    if any(char in text for char in ',"\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def csv_document(rows):
    return "".join(",".join(map(csv_field, row)) + "\n" for row in rows)


def command_export(project, args):
    languages = project.select(args.positional)
    base = project.base
    for path in args.only:
        if not base.has(path):
            raise Error(f"the base does not have {path}")
    keys = [
        key for key in base.texts
        if not args.only or any(is_at_or_below(key, p) for p in args.only)
    ]
    documents = {}  # path -> content, or None for a file to delete
    lines = []
    for language in languages:
        texts = project.files[language].texts
        rows = [
            (key, base.texts[key], texts.get(key, "")) for key in keys
            if args.all or (base.texts[key] and not texts.get(key))
        ]
        path = os.path.join(args.out, language + ".csv")
        if os.path.isdir(path):
            raise Error(f"{path} is a folder")
        header = ("key", project.base_name, language)
        documents[path] = csv_document([header, *rows]) if rows else None
        lines.append(f"{language}: {len(rows)} rows")

    if any(content is not None for content in documents.values()):
        os.makedirs(args.out, exist_ok=True)
    for path, content in documents.items():
        if content is not None:
            write_text(path, content)
        elif os.path.lexists(path):
            os.remove(path)
    return lines, 0


# ---------------------------------------------------------------- import

def read_translations(path, project):
    """Read a CSV file; return its language and its data rows."""
    reader = csv.reader(io.StringIO(read_ascii(path), newline=""), strict=True)
    try:
        rows = [row for row in reader if row]
    except csv.Error as error:
        raise Error(f"{path}: {error}") from error
    if not rows:
        raise Error(f"{path}: no header row")
    header, *data = rows
    if (len(header) != 3 or header[:2] != ["key", project.base_name]
            or header[2] == project.base_name
            or header[2] not in project.files):
        raise Error(f"{path}: wrong header row")
    if any(len(row) != 3 for row in data):
        raise Error(f"{path}: every row must have three fields")
    return header[2], data


def judge_row(base, texts, row, overwrite):
    """Decide about a row: ("skip"|"same"|"set", None) or ("refuse", why)."""
    key, base_text, text = row
    if not text:
        return "skip", None
    if key not in base:
        return "refuse", "unknown key"
    if base_text != base[key]:
        return "refuse", "base text changed"
    if placeholders(base_text) != placeholders(text):
        return "refuse", "placeholders differ"
    if texts.get(key) == text:
        return "same", None
    if texts.get(key) and not overwrite:
        return "refuse", "already translated"
    return "set", None


def ordered_like_base(base, texts):
    present = {key: texts[key] for key in base if key in texts}
    for key in compatible_extras(texts, base, present):
        present[key] = texts[key]
    return present


def command_import(project, args):
    inputs = [(path, *read_translations(path, project))
              for path in args.positional]
    base = project.base.texts
    changed = {}  # language -> its texts including what was imported
    lines = []
    refused_files = set()
    for path, language, rows in inputs:
        texts = changed.get(language)
        if texts is None:
            texts = dict(project.files[language].texts)
        counts = dict.fromkeys(("set", "same", "skip", "refuse"), 0)
        for row in rows:
            verdict, reason = judge_row(base, texts, row, args.overwrite)
            counts[verdict] += 1
            if verdict == "set":
                texts[row[0]] = row[2]
                changed[language] = texts
            elif verdict == "refuse":
                lines.append(f"{path}: {row[0]}: {reason}")
                refused_files.add(os.path.realpath(path))
        lines.append(
            f"{path}: set {counts['set']}, same {counts['same']}, "
            f"skipped {counts['skip']}, refused {counts['refuse']}")

    status = 1 if refused_files else 0
    if args.strict and refused_files:
        return lines, status
    for language in sorted(changed):
        project.files[language].save(ordered_like_base(base, changed[language]))
    if args.delete:
        clean = {os.path.realpath(p): p for p in args.positional}
        for real_path, path in clean.items():
            if real_path not in refused_files:
                os.remove(path)
    return lines, status


# ---------------------------------------------------------------- rename

def renamed(texts, old, new):
    """Return the texts with OLD moved to NEW, and the number of moved keys."""
    result, count = {}, 0
    for key, text in texts.items():
        if is_at_or_below(key, old):
            key = new + key[len(old):]
            count += 1
        result[key] = text
    return result, count


def command_rename(project, args):
    old, new = args.positional
    if not project.base.has(old):
        raise Error(f"the base does not have {old}")
    if not all(new.split(".")):
        raise Error(f"not a valid key: {new!r}")
    if is_at_or_below(old, new) or is_at_or_below(new, old):
        raise Error("OLD and NEW overlap")
    for file in project.files.values():
        if file.has(new) or any(p in file.texts for p in prefixes(new)):
            raise Error(f"{file.path}: {new} is taken")
    lines = []
    for language in sorted(project.files):
        file = project.files[language]
        if not file.has(old):
            continue
        texts, count = renamed(file.texts, old, new)
        lines.append(f"{language}: {count} keys")
        if not args.dry_run:
            file.save(texts)
    return lines, 0


# ---------------------------------------------------------------- command line

class Arguments:
    """The parsed command line; unused options keep their defaults."""

    def __init__(self):
        self.positional = []
        self.dir = "locales"
        self.base = "en"
        self.out = "translate"
        self.fill = "empty"
        self.ignore = []
        self.create = []
        self.only = []
        self.prune = self.dry_run = self.all = False
        self.overwrite = self.strict = self.delete = False


FLAGS = {"--prune", "--dry-run", "--all", "--overwrite", "--strict", "--delete"}
REPEATABLE = {"--ignore", "--create", "--only"}
CHOICES = {"--fill": ("empty", "base"), "--ignore": tuple(PROBLEMS)}
COMMON_OPTIONS = {"--dir", "--base"}

# command: (function, least and most arguments, own options)
COMMANDS = {
    "check": (command_check, 0, None, {"--ignore"}),
    "sync": (command_sync, 0, None,
             {"--create", "--fill", "--prune", "--dry-run"}),
    "export": (command_export, 0, None, {"--out", "--all", "--only"}),
    "import": (command_import, 1, None,
               {"--overwrite", "--strict", "--delete"}),
    "rename": (command_rename, 2, 2, {"--dry-run"}),
}


def parse_command_line(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Error("usage: locales.py check|sync|export|import|rename ...")
    function, least, most, options = COMMANDS[argv[0]]
    args = Arguments()
    words = argv[1:]
    while words and not words[0].startswith("--"):
        args.positional.append(words.pop(0))
    if len(args.positional) < least or (
            most is not None and len(args.positional) > most):
        raise Error("wrong number of arguments")
    while words:
        option = words.pop(0)
        if option not in options | COMMON_OPTIONS:
            raise Error(f"unexpected argument: {option}")
        name = option[2:].replace("-", "_")
        if option in FLAGS:
            setattr(args, name, True)
            continue
        if not words:
            raise Error(f"{option} needs a value")
        value = words.pop(0)
        if option in CHOICES and value not in CHOICES[option]:
            raise Error(f"bad value for {option}: {value}")
        if option in REPEATABLE:
            getattr(args, name).append(value)
        else:
            setattr(args, name, value)
    return function, args


def main(argv):
    try:
        function, args = parse_command_line(argv)
        lines, status = function(Project(args.dir, args.base), args)
    except (Error, OSError) as error:
        print(f"locales.py: {error}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
