#!/usr/bin/env python3
"""locales.py - keep the translation files of a program complete.

Commands: check, sync, export, import, rename. A language is held as a flat
dictionary from KEY ("menu.file.open") to text, in file order; the nesting is
rebuilt only when a file is written.
"""

import json
import os
import re
import sys

LANGUAGE_RE = re.compile(r"[A-Za-z0-9_\-]+")
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z0-9_]+\}")
KINDS = ["missing", "empty", "extra", "placeholders", "spaces"]

VALUE_OPTIONS = {
    "check": ["--ignore"],
    "sync": ["--create", "--fill"],
    "export": ["--out", "--only"],
    "import": [],
    "rename": [],
}
FLAG_OPTIONS = {
    "check": [],
    "sync": ["--prune", "--dry-run"],
    "export": ["--all"],
    "import": ["--overwrite", "--strict", "--delete"],
    "rename": ["--dry-run"],
}


class LocaleError(Exception):
    """Any error that ends the program with status 2."""


class Arguments:
    def __init__(self, command):
        self.command = command
        self.positionals = []
        self.values = {}
        self.flags = []

    def last(self, option, default):
        if option in self.values:
            return self.values[option][-1]
        return default

    def every(self, option):
        return self.values.get(option, [])


class Language:
    def __init__(self, name, path):
        self.name = name
        self.path = path
        self.source = ""
        self.exists = False
        self.texts = {}
        self.groups = {}


# ------------------------------------------------------------------- reading

def read_file(path):
    """Read a file; latin-1 keeps every byte as it is."""
    with open(path, "rb") as handle:
        return handle.read().decode("latin-1")


def write_file(path, text):
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(text.encode("latin-1", "replace"))


def add_members(language, members, prefix):
    for name, value in members.items():
        if name == "" or "." in name:
            raise LocaleError(language.path + ": bad name")
        key = prefix + name
        if isinstance(value, str):
            language.texts[key] = value
        elif isinstance(value, dict):
            language.groups[key] = True
            add_members(language, value, key + ".")
        else:
            raise LocaleError(language.path + ": " + key + " is no text")


def load_language(name, path):
    language = Language(name, path)
    language.source = read_file(path)
    language.exists = True
    try:
        data = json.loads(language.source)
    except ValueError:
        raise LocaleError(path + ": bad JSON")
    if not isinstance(data, dict):
        raise LocaleError(path + ": not an object")
    add_members(language, data, "")
    return language


def load_languages(folder, base):
    """All language files of `folder` by name."""
    languages = {}
    for filename in sorted(os.listdir(folder)):
        path = os.path.join(folder, filename)
        if not filename.endswith(".json") or not os.path.isfile(path):
            continue
        name = filename[:-len(".json")]
        if LANGUAGE_RE.fullmatch(name) is not None:
            languages[name] = load_language(name, path)
    if base not in languages:
        raise LocaleError("no base language " + base)
    return languages


# ------------------------------------------------------------------- writing

def quote_text(text):
    return json.dumps(text, ensure_ascii=False)


def object_text(items, indent):
    """One JSON object; `items` is a list of (names of the path, text)."""
    if len(items) == 0:
        return "{}"
    members = {}
    for names, text in items:
        if names[0] not in members:
            members[names[0]] = []
        members[names[0]].append((names[1:], text))
    inner = indent + "  "
    lines = []
    for name, below in members.items():
        if len(below[0][0]) == 0:
            value = quote_text(below[0][1])
        else:
            value = object_text(below, inner)
        lines.append(inner + quote_text(name) + ": " + value)
    return "{\n" + ",\n".join(lines) + "\n" + indent + "}"


def file_text(keys, texts):
    """The content of a language file with these keys in this order."""
    items = [(key.split("."), texts[key]) for key in keys]
    return object_text(items, "") + "\n"


def parent_keys(key):
    """The groups above a key: "a.b.c" gives "a" and "a.b"."""
    names = key.split(".")
    return [".".join(names[:count]) for count in range(1, len(names))]


def groups_of(keys):
    groups = {}
    for key in keys:
        for parent in parent_keys(key):
            groups[parent] = True
    return groups


def conflicts(key, taken, taken_groups):
    """Is `key` unable to stand beside the keys in `taken`?"""
    if key in taken_groups:
        return True
    return any([parent in taken for parent in parent_keys(key)])


def is_below(key, group):
    return key == group or key.startswith(group + ".")


# ----------------------------------------------------------------------- CSV

def csv_field(field):
    if "," in field or '"' in field or "\n" in field:
        return '"' + field.replace('"', '""') + '"'
    return field


def csv_row(fields):
    return ",".join([csv_field(field) for field in fields]) + "\n"


def parse_csv(text):
    """The rows of a CSV text; empty lines are left out."""
    rows = []
    row = []
    field = []
    quoted = False
    started = False
    position = 0
    while position < len(text):
        char = text[position]
        if quoted:
            if char != '"':
                field.append(char)
            elif position + 1 < len(text) and text[position + 1] == '"':
                field.append('"')
                position += 1
            else:
                quoted = False
        elif char == '"':
            quoted = True
            started = True
        elif char == ",":
            row.append("".join(field))
            field = []
            started = True
        elif char == "\n":
            if started:
                row.append("".join(field))
                rows.append(row)
            row = []
            field = []
            started = False
        else:
            field.append(char)
            started = True
        position += 1
    if started:
        row.append("".join(field))
        rows.append(row)
    return rows


# ----------------------------------------------------------------- arguments

def parse_arguments(argv):
    if len(argv) == 0 or argv[0] not in VALUE_OPTIONS:
        raise LocaleError("usage: locales.py check|sync|export|import|rename ...")
    arguments = Arguments(argv[0])
    command = arguments.command
    index = 1
    while index < len(argv) and not argv[index].startswith("--"):
        arguments.positionals.append(argv[index])
        index += 1
    while index < len(argv):
        option = argv[index]
        index += 1
        if option in FLAG_OPTIONS[command]:
            arguments.flags.append(option)
        elif option in ["--dir", "--base"] or option in VALUE_OPTIONS[command]:
            if index >= len(argv):
                raise LocaleError("missing value for " + option)
            if option not in arguments.values:
                arguments.values[option] = []
            arguments.values[option].append(argv[index])
            index += 1
        else:
            raise LocaleError("unexpected argument " + option)
    if command == "import" and len(arguments.positionals) == 0:
        raise LocaleError("import needs a CSVFILE")
    if command == "rename" and len(arguments.positionals) != 2:
        raise LocaleError("rename needs OLD and NEW")
    for kind in arguments.every("--ignore"):
        if kind not in KINDS:
            raise LocaleError("unknown kind " + kind)
    if arguments.last("--fill", "empty") not in ["empty", "base"]:
        raise LocaleError("bad --fill")
    return arguments


def chosen_languages(names, languages, base):
    """The languages named, or all but the base; sorted, each once."""
    for name in names:
        if name not in languages or name == base:
            raise LocaleError("bad language " + name)
    if len(names) == 0:
        return sorted([name for name in languages if name != base])
    return sorted(set(names))


# --------------------------------------------------------------------- check

def placeholders(text):
    return sorted(set(PLACEHOLDER_RE.findall(text)))


def outer_spaces(text):
    return (len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" ")))


def key_problem(key, base_texts, texts, ignored):
    """The problem of one key, or an empty string."""
    problems = []
    if key not in texts:
        problems.append(("missing", "missing"))
    elif key not in base_texts:
        problems.append(("extra", "extra"))
    else:
        original = base_texts[key]
        text = texts[key]
        if text == "" and original != "":
            problems.append(("empty", "empty"))
        if text != "" and original != "":
            if placeholders(text) != placeholders(original):
                problems.append(("placeholders", "placeholders differ"))
            if outer_spaces(text) != outer_spaces(original):
                problems.append(("spaces", "outer spaces differ"))
    for kind, problem in problems:
        if kind not in ignored:
            return problem
    return ""


def command_check(arguments, languages, base):
    names = chosen_languages(arguments.positionals, languages, base)
    base_texts = languages[base].texts
    ignored = arguments.every("--ignore")
    count = 0
    for name in names:
        texts = languages[name].texts
        keys = list(base_texts)
        keys.extend([key for key in texts if key not in base_texts])
        for key in keys:
            problem = key_problem(key, base_texts, texts, ignored)
            if problem != "":
                print(name + ": " + key + ": " + problem)
                count += 1
    print(str(count) + " problems in " + str(len(names)) + " languages")
    if count > 0:
        return 1
    return 0


# ---------------------------------------------------------------------- sync

def add_created(arguments, languages, folder):
    """Add the new languages of --create; returns their names."""
    created = []
    for name in arguments.every("--create"):
        if name in created:
            continue
        path = os.path.join(folder, name + ".json")
        if LANGUAGE_RE.fullmatch(name) is None or name in languages or os.path.exists(path):
            raise LocaleError("cannot create language " + name)
        languages[name] = Language(name, path)
        created.append(name)
    return created


def command_sync(arguments, languages, base, folder):
    created = add_created(arguments, languages, folder)
    wanted = list(arguments.positionals)
    if len(created) > 0:
        wanted.extend(created)
    names = chosen_languages(wanted, languages, base)
    fill = arguments.last("--fill", "empty") == "base"
    prune = "--prune" in arguments.flags
    dry_run = "--dry-run" in arguments.flags
    base_texts = languages[base].texts
    base_groups = groups_of(base_texts)
    any_written = False
    for name in names:
        language = languages[name]
        result = {}
        added = 0
        filled = 0
        removed = 0
        for key, original in base_texts.items():
            if key not in language.texts:
                added += 1
                result[key] = original if fill else ""
            elif fill and language.texts[key] == "" and original != "":
                filled += 1
                result[key] = original
            else:
                result[key] = language.texts[key]
        for key, text in language.texts.items():
            if key in base_texts:
                continue
            if prune or conflicts(key, base_texts, base_groups):
                removed += 1
            else:
                result[key] = text
        content = file_text(list(result), result)
        status = "unchanged"
        if not language.exists or content != language.source:
            status = "written"
            any_written = True
            if not dry_run:
                write_file(language.path, content)
        print(name + ": added " + str(added) + ", filled " + str(filled)
              + ", removed " + str(removed) + ", " + status)
    if dry_run and any_written:
        return 1
    return 0


# -------------------------------------------------------------------- export

def exported_keys(arguments, base_texts):
    """The base keys that --only leaves."""
    only = arguments.every("--only")
    if len(only) == 0:
        return list(base_texts)
    for group in only:
        if not any([is_below(key, group) for key in base_texts]):
            raise LocaleError("the base has no key " + group)
    return [key for key in base_texts if any([is_below(key, group) for group in only])]


def check_target(path, will_write):
    if os.path.isdir(path):
        raise LocaleError(path + " is a folder")
    if not will_write:
        return
    above = os.path.dirname(path)
    while above != "" and above != "/":
        if os.path.exists(above) and not os.path.isdir(above):
            raise LocaleError(above + " is not a folder")
        above = os.path.dirname(above)


def command_export(arguments, languages, base):
    names = chosen_languages(arguments.positionals, languages, base)
    base_texts = languages[base].texts
    keys = exported_keys(arguments, base_texts)
    out = arguments.last("--out", "translate")
    if out == "":
        raise LocaleError("empty --out")
    everything = "--all" in arguments.flags
    files = []
    for name in names:
        texts = languages[name].texts
        rows = []
        for key in keys:
            text = texts.get(key, "")
            if everything or (text == "" and base_texts[key] != ""):
                rows.append(csv_row([key, base_texts[key], text]))
        path = os.path.join(out, name + ".csv")
        check_target(path, len(rows) > 0)
        files.append((name, path, rows))
    for name, path, rows in files:
        if len(rows) > 0:
            write_file(path, csv_row(["key", base, name]) + "".join(rows))
        elif os.path.isfile(path):
            os.remove(path)
        print(name + ": " + str(len(rows)) + " rows")
    return 0


# -------------------------------------------------------------------- import

def load_table(path, languages, base):
    """Read one CSV file; returns its language and its rows."""
    rows = parse_csv(read_file(path))
    if len(rows) == 0:
        raise LocaleError(path + ": no header")
    for row in rows:
        if len(row) != 3:
            raise LocaleError(path + ": a row without three fields")
    header = rows[0]
    name = header[2]
    if header[0] != "key" or header[1] != base or name not in languages or name == base:
        raise LocaleError(path + ": bad header")
    return name, rows[1:]


def judge_row(key, original, text, base_texts, texts, overwrite):
    """What to do with a row: "skip", "same", "set" or the reason to refuse."""
    if text == "":
        return "skip"
    if key not in base_texts:
        return "unknown key"
    if original != base_texts[key]:
        return "base text changed"
    if placeholders(original) != placeholders(text):
        return "placeholders differ"
    current = texts.get(key, "")
    if key in texts and current == text:
        return "same"
    if current != "" and not overwrite:
        return "already translated"
    return "set"


def imported_content(language, base_texts):
    present = {}
    for key in base_texts:
        if key in language.texts:
            present[key] = True
    present_groups = groups_of(present)
    keys = list(present)
    for key in language.texts:
        if key not in base_texts and not conflicts(key, present, present_groups):
            keys.append(key)
    return file_text(keys, language.texts)


def command_import(arguments, languages, base):
    tables = []
    for path in arguments.positionals:
        name, rows = load_table(path, languages, base)
        tables.append((path, name, rows))
    base_texts = languages[base].texts
    overwrite = "--overwrite" in arguments.flags
    changed = {}
    clean_files = []
    total_refused = 0
    for path, name, rows in tables:
        texts = languages[name].texts
        done = 0
        same = 0
        skipped = 0
        refused = 0
        for row in rows:
            key = row[0]
            verdict = judge_row(key, row[1], row[2], base_texts, texts, overwrite)
            if verdict == "skip":
                skipped += 1
            elif verdict == "same":
                same += 1
            elif verdict == "set":
                texts[key] = row[2]
                changed[name] = True
                done += 1
            else:
                refused += 1
                print(path + ": " + key + ": " + verdict)
        print(path + ": set " + str(done) + ", same " + str(same) + ", skipped " + str(skipped)
              + ", refused " + str(refused))
        total_refused += refused
        if refused == 0:
            clean_files.append(path)
    if total_refused == 0 or "--strict" not in arguments.flags:
        for name in sorted(changed):
            language = languages[name]
            content = imported_content(language, base_texts)
            if content != language.source:
                write_file(language.path, content)
        if "--delete" in arguments.flags:
            for path in clean_files:
                if os.path.exists(path):
                    os.remove(path)
    if total_refused > 0:
        return 1
    return 0


# -------------------------------------------------------------------- rename

def check_rename(old, new, languages, base):
    if not any([is_below(key, old) for key in languages[base].texts]):
        raise LocaleError("the base has no key " + old)
    if "" in new.split("."):
        raise LocaleError("bad key " + new)
    if is_below(old, new) or is_below(new, old):
        raise LocaleError("OLD and NEW overlap")
    for language in languages.values():
        if new in language.texts or new in language.groups:
            raise LocaleError(language.name + " has " + new + " already")
        for parent in parent_keys(new):
            if parent in language.texts:
                raise LocaleError(language.name + " has a text at " + parent)


def command_rename(arguments, languages, base):
    old = arguments.positionals[0]
    new = arguments.positionals[1]
    check_rename(old, new, languages, base)
    for name in sorted(languages):
        language = languages[name]
        keys = []
        texts = {}
        count = 0
        for key, text in language.texts.items():
            target = key
            if is_below(key, old):
                target = new + key[len(old):]
                count += 1
            keys.append(target)
            texts[target] = text
        if count == 0:
            continue
        if "--dry-run" not in arguments.flags:
            content = file_text(keys, texts)
            if content != language.source:
                write_file(language.path, content)
        print(name + ": " + str(count) + " keys")
    return 0


def run(argv):
    arguments = parse_arguments(argv)
    folder = arguments.last("--dir", "locales")
    base = arguments.last("--base", "en")
    languages = load_languages(folder, base)
    command = arguments.command
    if command == "check":
        return command_check(arguments, languages, base)
    if command == "sync":
        return command_sync(arguments, languages, base, folder)
    if command == "export":
        return command_export(arguments, languages, base)
    if command == "import":
        return command_import(arguments, languages, base)
    return command_rename(arguments, languages, base)


def main():
    try:
        status = run(sys.argv[1:])
    except (LocaleError, OSError, RecursionError) as error:
        sys.stderr.write("locales.py: " + str(error) + "\n")
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
