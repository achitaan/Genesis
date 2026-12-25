#!/usr/bin/env python3
"""Keep the translation files of a program complete.

Usage: locales.py {check|sync|export|import|rename} ARGUMENTS [options]

In memory a language is a flat dict {KEY: text} in the order of its file; the
nested layout only exists in the files. Each command reads and checks all its
input before it changes anything.
"""

import csv
import io
import json
import os
import re
import sys
from dataclasses import dataclass, field

LANG_PATTERN = r"[A-Za-z0-9_-]+"
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z0-9_]+\}")
KINDS = {
    "missing": "missing",
    "empty": "empty",
    "extra": "extra",
    "placeholders": "placeholders differ",
    "spaces": "outer spaces differ",
}


class LocalesError(Exception):
    """Ends the run with exit status 2 and no changes."""


# ----------------------------------------------------------------------- files

def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_bytes(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def check_writable(path):
    """Fail early if a file cannot be put at this path."""
    if os.path.isdir(path):
        raise LocalesError("%s is a folder" % path)
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if os.path.lexists(parent) and not os.path.isdir(parent):
            raise LocalesError("%s is not a folder" % parent)
        parent = os.path.dirname(parent)


# -------------------------------------------------------------- language files

@dataclass
class Language:
    name: str
    path: str
    texts: dict = field(default_factory=dict)  # KEY -> text, in file order
    groups: set = field(default_factory=set)   # KEYs of groups, even empty
    content: bytes = None                      # None for a new file


def flatten(tree, prefix, language):
    for name, value in tree.items():
        if not name or "." in name:
            raise LocalesError("%s: bad member name %r" % (language.path, name))
        key = prefix + name
        if isinstance(value, str):
            language.texts[key] = value
        elif isinstance(value, dict):
            language.groups.add(key)
            flatten(value, key + ".", language)
        else:
            raise LocalesError("%s: %s is no text or group"
                               % (language.path, key))


def load_language(name, path):
    language = Language(name, path, content=read_bytes(path))
    try:
        tree = json.loads(language.content.decode("utf-8"))
    except ValueError as error:
        raise LocalesError("%s: %s" % (path, error))
    if not isinstance(tree, dict):
        raise LocalesError("%s: not a JSON object" % path)
    flatten(tree, "", language)
    return language


def load_languages(folder, base):
    """All language files of the folder, as {name: Language} sorted by name."""
    found = {}
    for filename in os.listdir(folder):
        match = re.fullmatch(r"(%s)\.json" % LANG_PATTERN, filename)
        path = os.path.join(folder, filename)
        if match and os.path.isfile(path):
            found[match.group(1)] = path
    if base not in found:
        raise LocalesError("there is no base file for %s" % base)
    return {name: load_language(name, found[name]) for name in sorted(found)}


def build_tree(texts):
    tree = {}
    for key, text in texts.items():
        *groups, last = key.split(".")
        node = tree
        for name in groups:
            node = node.setdefault(name, {})
        node[last] = text
    return tree


def format_group(tree, depth):
    if not tree:
        return "{}"
    indent = "  " * (depth + 1)
    members = []
    for name, value in tree.items():
        value = (format_group(value, depth + 1) if isinstance(value, dict)
                 else json.dumps(value))
        members.append("%s%s: %s" % (indent, json.dumps(name), value))
    return "{\n%s\n%s}" % (",\n".join(members), "  " * depth)


def serialize(texts):
    return (format_group(build_tree(texts), 0) + "\n").encode("ascii")


# ------------------------------------------------------------------------ keys

def parents(key):
    """For "a.b.c" yield "a" and "a.b"."""
    names = key.split(".")
    for length in range(1, len(names)):
        yield ".".join(names[:length])


def is_within(key, group):
    """Is key the text group itself or below the group of that name?"""
    return key == group or key.startswith(group + ".")


def extra_keys(texts, base_texts, present, prune=False):
    """The keys not in the base that may stay beside the base keys present."""
    if prune:
        return []
    occupied = set(present)
    needed_groups = {p for key in present for p in parents(key)}
    return [
        key for key in texts
        if key not in base_texts
        and key not in needed_groups
        and not any(p in occupied for p in parents(key))
    ]


def placeholders(text):
    return set(PLACEHOLDER_RE.findall(text))


def outer_spaces(text):
    return (len(text) - len(text.lstrip(" ")),
            len(text) - len(text.rstrip(" ")))


def chosen_languages(languages, base, names):
    """The LANG arguments, or all languages except the base; sorted."""
    for name in names:
        if name not in languages or name == base:
            raise LocalesError("not a language to work on: %s" % name)
    wanted = set(names) or set(languages) - {base}
    return [languages[name] for name in sorted(wanted)]


# ----------------------------------------------------------------------- check

def problems_of(key, base_texts, texts):
    """All kinds of problem that apply to one key, most important first."""
    if key not in texts:
        return ["missing"]
    if key not in base_texts:
        return ["extra"]
    original, text = base_texts[key], texts[key]
    if not text:
        return ["empty"] if original else []
    if not original:
        return []
    found = []
    if placeholders(original) != placeholders(text):
        found.append("placeholders")
    if outer_spaces(original) != outer_spaces(text):
        found.append("spaces")
    return found


def command_check(languages, args):
    ignored = set(args.all("--ignore"))
    if ignored - set(KINDS):
        raise LocalesError("unknown kind of problem")
    base_texts = languages[args.base].texts
    chosen = chosen_languages(languages, args.base, args.positionals)
    count = 0
    for language in chosen:
        extras = [k for k in language.texts if k not in base_texts]
        for key in list(base_texts) + extras:
            for kind in problems_of(key, base_texts, language.texts):
                if kind not in ignored:
                    print("%s: %s: %s" % (language.name, key, KINDS[kind]))
                    count += 1
                    break
    print("%d problems in %d languages" % (count, len(chosen)))
    return 1 if count else 0


# ------------------------------------------------------------------------ sync

def sync_texts(base_texts, texts, fill_base, prune):
    """Return the new texts and the numbers of added, filled and removed."""
    result, added, filled = {}, 0, 0
    for key, original in base_texts.items():
        if key not in texts:
            added += 1
            result[key] = original if fill_base else ""
        elif fill_base and not texts[key] and original:
            filled += 1
            result[key] = original
        else:
            result[key] = texts[key]
    extras = extra_keys(texts, base_texts, base_texts, prune)
    removed = sum(k not in base_texts for k in texts) - len(extras)
    result.update((key, texts[key]) for key in extras)
    return result, added, filled, removed


def command_sync(languages, args):
    fill = args.get("--fill", "empty")
    if fill not in ("empty", "base"):
        raise LocalesError("--fill takes empty or base")
    created = set(args.all("--create"))
    for name in sorted(created):
        path = os.path.join(args.folder, name + ".json")
        if (not re.fullmatch(LANG_PATTERN, name) or name in languages
                or os.path.lexists(path)):
            raise LocalesError("cannot create language %r" % name)
        languages[name] = Language(name, path)
    names = args.positionals + sorted(created)
    chosen = chosen_languages(languages, args.base, names)
    base_texts = languages[args.base].texts

    writes, lines = [], []
    for language in chosen:
        texts, added, filled, removed = sync_texts(
            base_texts, language.texts, fill == "base", "--prune" in args.flags)
        data = serialize(texts)
        status = "unchanged"
        if data != language.content:
            status = "written"
            writes.append((language.path, data))
        lines.append("%s: added %d, filled %d, removed %d, %s"
                     % (language.name, added, filled, removed, status))
    dry_run = "--dry-run" in args.flags
    if not dry_run:
        for path, data in writes:
            write_bytes(path, data)
    for line in lines:
        print(line)
    return 1 if dry_run and writes else 0


# ---------------------------------------------------------------------- export

def csv_data(rows):
    def quote(value):
        if any(c in value for c in ',"\n'):
            return '"%s"' % value.replace('"', '""')
        return value

    text = "".join(",".join(map(quote, row)) + "\n" for row in rows)
    return text.encode("utf-8", "surrogatepass")


def selected_keys(base_texts, only):
    for wanted in only:
        if not any(is_within(key, wanted) for key in base_texts):
            raise LocalesError("the base has no key %s" % wanted)
    return [key for key in base_texts
            if not only or any(is_within(key, w) for w in only)]


def command_export(languages, args):
    chosen = chosen_languages(languages, args.base, args.positionals)
    base_texts = languages[args.base].texts
    keys = selected_keys(base_texts, args.all("--only"))
    out = args.get("--out", "translate")
    if not out:
        raise LocalesError("--out is empty")

    plans = []
    for language in chosen:
        rows = []
        for key in keys:
            text = language.texts.get(key, "")
            if "--all" in args.flags or (not text and base_texts[key]):
                rows.append((key, base_texts[key], text))
        path = os.path.join(out, language.name + ".csv")
        if rows:
            check_writable(path)
        elif os.path.isdir(path):
            raise LocalesError("%s is a folder" % path)
        plans.append((language.name, path, rows))

    for name, path, rows in plans:
        if rows:
            header = ("key", args.base, name)
            write_bytes(path, csv_data([header] + rows))
        elif os.path.lexists(path):
            os.remove(path)
    for name, _, rows in plans:
        print("%s: %d rows" % (name, len(rows)))
    return 0


# ---------------------------------------------------------------------- import

def read_csv(path, languages, base):
    """Return the language of the file and its rows."""
    text = read_bytes(path).decode("utf-8", "surrogatepass")
    csv.field_size_limit(2 ** 31 - 1)
    try:
        rows = [row for row in csv.reader(io.StringIO(text, newline=""),
                                          strict=True) if row]
    except csv.Error as error:
        raise LocalesError("%s: %s" % (path, error))
    if (not rows or len(rows[0]) != 3 or rows[0][:2] != ["key", base]
            or rows[0][2] == base or rows[0][2] not in languages):
        raise LocalesError("%s: bad first row" % path)
    if any(len(row) != 3 for row in rows):
        raise LocalesError("%s: a row does not have three fields" % path)
    return rows[0][2], rows[1:]


def judge_row(row, base_texts, texts, overwrite):
    """Return "skipped", "same", "set" or the reason for refusing."""
    key, original, text = row
    if not text:
        return "skipped"
    if key not in base_texts:
        return "unknown key"
    if original != base_texts[key]:
        return "base text changed"
    if placeholders(original) != placeholders(text):
        return "placeholders differ"
    if texts.get(key) == text:
        return "same"
    if texts.get(key) and not overwrite:
        return "already translated"
    return "set"


def merged_texts(base_texts, texts):
    """The key list for writing a language after an import."""
    result = {k: texts[k] for k in base_texts if k in texts}
    extras = extra_keys(texts, base_texts, result)
    result.update((key, texts[key]) for key in extras)
    return result


def command_import(languages, args):
    if not args.positionals:
        raise LocalesError("import needs a CSV file")
    files = [(path, *read_csv(path, languages, args.base))
             for path in args.positionals]
    base_texts = languages[args.base].texts

    lines, changed, refused_files = [], set(), set()
    for path, name, rows in files:
        texts = languages[name].texts
        counts = dict.fromkeys(("set", "same", "skipped", "refused"), 0)
        for row in rows:
            verdict = judge_row(row, base_texts, texts,
                                "--overwrite" in args.flags)
            if verdict not in counts:
                lines.append("%s: %s: %s" % (path, row[0], verdict))
                refused_files.add(os.path.realpath(path))
                verdict = "refused"
            elif verdict == "set":
                texts[row[0]] = row[2]
                changed.add(name)
            counts[verdict] += 1
        lines.append("%s: set %d, same %d, skipped %d, refused %d"
                     % (path, counts["set"], counts["same"],
                        counts["skipped"], counts["refused"]))

    if not (refused_files and "--strict" in args.flags):
        for name in sorted(changed):
            language = languages[name]
            data = serialize(merged_texts(base_texts, language.texts))
            if data != language.content:
                write_bytes(language.path, data)
        if "--delete" in args.flags:
            for path in args.positionals:
                if (os.path.realpath(path) not in refused_files
                        and os.path.lexists(path)):
                    os.remove(path)
    for line in lines:
        print(line)
    return 1 if refused_files else 0


# ---------------------------------------------------------------------- rename

def check_rename(languages, base, old, new):
    if not all(new.split(".")):
        raise LocalesError("%r is not a key" % new)
    if not any(is_within(key, old) for key in languages[base].texts):
        raise LocalesError("the base does not have %s" % old)
    if is_within(old, new) or is_within(new, old):
        raise LocalesError("OLD and NEW overlap")
    for language in languages.values():
        if new in language.texts or new in language.groups:
            raise LocalesError("%s: %s exists" % (language.name, new))
        if any(p in language.texts for p in parents(new)):
            raise LocalesError("%s: %s needs a group where a text is"
                               % (language.name, new))


def command_rename(languages, args):
    if len(args.positionals) != 2:
        raise LocalesError("rename needs OLD and NEW")
    old, new = args.positionals
    check_rename(languages, args.base, old, new)
    for language in languages.values():
        count, texts = 0, {}
        for key, text in language.texts.items():
            if is_within(key, old):
                key = new + key[len(old):]
                count += 1
            texts[key] = text
        if not count:
            continue
        if "--dry-run" not in args.flags:
            write_bytes(language.path, serialize(texts))
        print("%s: %d keys" % (language.name, count))
    return 0


# ---------------------------------------------------------------- command line

# command: (function, options that take a value, flags)
COMMANDS = {
    "check": (command_check, ("--ignore",), ()),
    "sync": (command_sync, ("--create", "--fill"), ("--prune", "--dry-run")),
    "export": (command_export, ("--out", "--only"), ("--all",)),
    "import": (command_import, (), ("--overwrite", "--strict", "--delete")),
    "rename": (command_rename, (), ("--dry-run",)),
}


@dataclass
class Arguments:
    positionals: list = field(default_factory=list)
    values: dict = field(default_factory=dict)  # option -> list of values
    flags: set = field(default_factory=set)

    def all(self, option):
        return self.values.get(option, [])

    def get(self, option, default=None):
        return self.values[option][-1] if option in self.values else default

    @property
    def folder(self):
        return self.get("--dir", "locales")

    @property
    def base(self):
        return self.get("--base", "en")


def parse_args(argv, options, flags):
    args = Arguments()
    rest = iter(argv)
    in_options = False
    for arg in rest:
        if arg in flags:
            args.flags.add(arg)
        elif arg in options or arg in ("--dir", "--base"):
            value = next(rest, None)
            if value is None:
                raise LocalesError("%s needs a value" % arg)
            args.values.setdefault(arg, []).append(value)
        elif arg.startswith("--") or in_options:
            raise LocalesError("unexpected argument %s" % arg)
        else:
            args.positionals.append(arg)
            continue
        in_options = True
    return args


def run(argv):
    if not argv or argv[0] not in COMMANDS:
        raise LocalesError(
            "usage: locales.py check|sync|export|import|rename ...")
    command, options, flags = COMMANDS[argv[0]]
    args = parse_args(argv[1:], options, flags)
    return command(load_languages(args.folder, args.base), args)


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.stderr.reconfigure(errors="backslashreplace")
    try:
        return run(sys.argv[1:])
    except (LocalesError, OSError, RecursionError) as error:
        print("locales.py: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
