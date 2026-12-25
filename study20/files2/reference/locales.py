"""Keep the translation files of a program complete."""
import argparse
import csv
import io
import json
import os
import re
import sys

LANGUAGE_RE = re.compile(r"[A-Za-z0-9_-]+")
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z0-9_]+\}")
KINDS = ["missing", "empty", "extra", "placeholders", "spaces"]


class Failure(Exception):
    """An error with exit status 2."""


# ---------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="ascii", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError) as error:
        raise Failure("cannot read %s: %s" % (path, error))


def write_text(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="ascii", newline="") as handle:
        handle.write(text)


# ------------------------------------------------------- language files

def flatten(tree, prefix, path):
    """Return {key: text} for nested groups, in file order."""
    if not isinstance(tree, dict):
        raise Failure("%s: not an object" % path)
    texts = {}
    for name, value in tree.items():
        if not name or "." in name:
            raise Failure("%s: bad name '%s'" % (path, name))
        if isinstance(value, str):
            texts[prefix + name] = value
        else:
            texts.update(flatten(value, prefix + name + ".", path))
    return texts


def format_language(texts):
    tree = {}
    for key, text in texts.items():
        *groups, name = key.split(".")
        place = tree
        for group in groups:
            place = place.setdefault(group, {})
        place[name] = text
    return json.dumps(tree, indent=2) + "\n"


class Catalog:
    """All language files of a folder; texts maps language to {key: text}."""

    def __init__(self, folder, base):
        self.folder = folder
        self.base = base
        self.texts = {}
        self.contents = {}
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            language, ending = os.path.splitext(name)
            path = self.path(language)
            if (ending != ".json" or not LANGUAGE_RE.fullmatch(language)
                    or not os.path.isfile(path)):
                continue
            self.contents[language] = read_text(path)
            try:
                tree = json.loads(self.contents[language])
            except ValueError as error:
                raise Failure("%s: %s" % (path, error))
            self.texts[language] = flatten(tree, "", path)
        if base not in self.texts:
            raise Failure("there is no base file %s" % self.path(base))

    def path(self, language):
        return os.path.join(self.folder, language + ".json")

    def base_texts(self):
        return self.texts[self.base]

    def is_translation(self, language):
        return language in self.texts and language != self.base

    def choose(self, names):
        """The languages meant by the LANG arguments, sorted."""
        for name in names:
            if not self.is_translation(name):
                raise Failure("no language %s" % name)
        if names:
            return sorted(set(names))
        return sorted(name for name in self.texts if name != self.base)

    def has_changed(self, language):
        new = format_language(self.texts[language])
        return new != self.contents.get(language)

    def save(self, language):
        if self.has_changed(language):
            write_text(self.path(language), format_language(self.texts[language]))


def is_below(key, group):
    return key.startswith(group + ".")


def collides(key, others):
    """Is key a text where one of the others needs a group, or reverse?"""
    return any(is_below(key, other) or is_below(other, key) for other in others)


def arrange(texts, base):
    """Put texts in base order, then the extra keys that can stay."""
    result = {key: texts[key] for key in base if key in texts}
    extra = [key for key in texts
             if key not in base and not collides(key, result)]
    result.update((key, texts[key]) for key in extra)
    return result


# ---------------------------------------------------------------- check

def placeholders(text):
    return set(PLACEHOLDER_RE.findall(text))


def outer_spaces(text):
    return (len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" ")))


def find_problem(key, base, texts, ignored):
    """Return the first problem of a key that is not ignored, or None."""
    original, text = base.get(key), texts.get(key)
    if original is None:
        found = [("extra", "extra")]
    elif text is None:
        found = [("missing", "missing")]
    elif not text or not original:
        found = [("empty", "empty")] if original else []
    else:
        found = []
        if placeholders(original) != placeholders(text):
            found.append(("placeholders", "placeholders differ"))
        if outer_spaces(original) != outer_spaces(text):
            found.append(("spaces", "outer spaces differ"))
    return next((text for kind, text in found if kind not in ignored), None)


def command_check(options, catalog):
    languages = catalog.choose(options.languages)
    base = catalog.base_texts()
    count = 0
    for language in languages:
        texts = catalog.texts[language]
        for key in list(base) + [key for key in texts if key not in base]:
            problem = find_problem(key, base, texts, options.ignore)
            if problem:
                count += 1
                print("%s: %s: %s" % (language, key, problem))
    print("%d problems in %d languages" % (count, len(languages)))
    return 1 if count else 0


# ----------------------------------------------------------------- sync

def sync_language(texts, base, options):
    """Return (new texts, number added, number filled, number removed)."""
    new = dict(texts)
    added = filled = 0
    for key, original in base.items():
        if key not in new:
            new[key] = original if options.fill == "base" else ""
            added += 1
        elif not new[key] and original and options.fill == "base":
            new[key] = original
            filled += 1
    result = arrange(new, base)
    if options.prune:
        result = {key: result[key] for key in base}
    return result, added, filled, len(new) - len(result)


def command_sync(options, catalog):
    for language in options.create:
        if not LANGUAGE_RE.fullmatch(language) or language in catalog.contents:
            raise Failure("cannot create %s" % language)
    languages = []
    if options.languages or not options.create:
        languages = catalog.choose(options.languages)
    for language in options.create:
        catalog.texts[language] = {}
    changed = False
    for language in sorted(set(languages + options.create)):
        catalog.texts[language], added, filled, removed = sync_language(
            catalog.texts[language], catalog.base_texts(), options)
        status = "written" if catalog.has_changed(language) else "unchanged"
        changed = changed or status == "written"
        if not options.dry_run:
            catalog.save(language)
        print("%s: added %d, filled %d, removed %d, %s"
              % (language, added, filled, removed, status))
    return 1 if options.dry_run and changed else 0


# --------------------------------------------------------------- export

def format_csv(row):
    return ",".join('"%s"' % field.replace('"', '""')
                    if re.search('[,"\n]', field) else field
                    for field in row) + "\n"


def command_export(options, catalog):
    languages = catalog.choose(options.languages)
    base = catalog.base_texts()
    keys = list(base)
    if options.only:
        for wanted in options.only:
            if not any(key == wanted or is_below(key, wanted) for key in base):
                raise Failure("the base has no %s" % wanted)
        keys = [key for key in base if any(key == wanted or is_below(key, wanted)
                                           for wanted in options.only)]
    for language in languages:
        texts = catalog.texts[language]
        rows = [(key, base[key], texts.get(key, "")) for key in keys
                if options.all or (base[key] and not texts.get(key))]
        path = os.path.join(options.out, language + ".csv")
        if rows:
            header = ("key", catalog.base, language)
            write_text(path, "".join(map(format_csv, [header] + rows)))
        elif os.path.isfile(path):
            os.remove(path)
        print("%s: %d rows" % (language, len(rows)))
    return 0


# --------------------------------------------------------------- import

def read_rows(path, catalog):
    """Return (language, rows) of a CSV file."""
    try:
        reader = csv.reader(io.StringIO(read_text(path), newline=""), strict=True)
        rows = [row for row in reader if row]
    except csv.Error as error:
        raise Failure("%s: %s" % (path, error))
    if not rows or any(len(row) != 3 for row in rows):
        raise Failure("%s: every row needs three fields" % path)
    key, base, language = rows[0]
    if (key, base) != ("key", catalog.base) or not catalog.is_translation(language):
        raise Failure("%s: bad first row" % path)
    return language, rows[1:]


def judge_row(row, base, texts, overwrite):
    """Return "set", "same", "skipped" or the reason of a refusal."""
    key, original, text = row
    if not text:
        return "skipped"
    if key not in base:
        return "unknown key"
    if original != base[key]:
        return "base text changed"
    if placeholders(original) != placeholders(text):
        return "placeholders differ"
    if texts.get(key) == text:
        return "same"
    if texts.get(key) and not overwrite:
        return "already translated"
    return "set"


def command_import(options, catalog):
    tables = [(path,) + read_rows(path, catalog) for path in options.files]
    base = catalog.base_texts()
    changed, clean = set(), set()
    any_refused = False
    for path, language, rows in tables:
        texts = catalog.texts[language]
        counts = {"set": 0, "same": 0, "skipped": 0}
        refused = 0
        for row in rows:
            result = judge_row(row, base, texts, options.overwrite)
            if result in counts:
                counts[result] += 1
            else:
                refused += 1
                print("%s: %s: %s" % (path, row[0], result))
            if result == "set":
                texts[row[0]] = row[2]
                changed.add(language)
        print("%s: set %d, same %d, skipped %d, refused %d"
              % ((path,) + tuple(counts.values()) + (refused,)))
        any_refused = any_refused or refused > 0
        if not refused:
            clean.add(path)
    if not (any_refused and options.strict):
        for language in changed:
            catalog.texts[language] = arrange(catalog.texts[language], base)
            catalog.save(language)
        for path in clean if options.delete else ():
            if os.path.exists(path):
                os.remove(path)
    return 1 if any_refused else 0


# --------------------------------------------------------------- rename

def check_rename(old, new, catalog):
    if not all(new.split(".")):
        raise Failure("%s is not a key" % new)
    if old == new or is_below(old, new) or is_below(new, old):
        raise Failure("%s and %s overlap" % (old, new))
    if not any(key == old or is_below(key, old) for key in catalog.base_texts()):
        raise Failure("the base has no %s" % old)
    for language, texts in catalog.texts.items():
        if new in texts or collides(new, texts):
            raise Failure("%s: no place for %s" % (language, new))


def command_rename(options, catalog):
    old, new = options.old, options.new
    check_rename(old, new, catalog)
    for language in sorted(catalog.texts):
        texts = {}
        count = 0
        for key, text in catalog.texts[language].items():
            if key == old or is_below(key, old):
                key = new + key[len(old):]
                count += 1
            texts[key] = text
        if count:
            catalog.texts[language] = texts
            print("%s: %d keys" % (language, count))
            if not options.dry_run:
                catalog.save(language)
    return 0


# --------------------------------------------------------- command line

def parse_arguments():
    parser = argparse.ArgumentParser(prog="locales.py", allow_abbrev=False)
    commands = parser.add_subparsers(required=True)

    def command(name, function):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--dir", default="locales")
        sub.add_argument("--base", default="en")
        sub.set_defaults(function=function)
        return sub

    sub = command("check", command_check)
    sub.add_argument("languages", nargs="*")
    sub.add_argument("--ignore", action="append", default=[], choices=KINDS)

    sub = command("sync", command_sync)
    sub.add_argument("languages", nargs="*")
    sub.add_argument("--create", action="append", default=[])
    sub.add_argument("--fill", choices=["empty", "base"], default="empty")
    sub.add_argument("--prune", action="store_true")
    sub.add_argument("--dry-run", action="store_true")

    sub = command("export", command_export)
    sub.add_argument("languages", nargs="*")
    sub.add_argument("--out", default="translate")
    sub.add_argument("--all", action="store_true")
    sub.add_argument("--only", action="append", default=[])

    sub = command("import", command_import)
    sub.add_argument("files", nargs="+")
    sub.add_argument("--overwrite", action="store_true")
    sub.add_argument("--strict", action="store_true")
    sub.add_argument("--delete", action="store_true")

    sub = command("rename", command_rename)
    sub.add_argument("old")
    sub.add_argument("new")
    sub.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main():
    options = parse_arguments()
    try:
        return options.function(options, Catalog(options.dir, options.base))
    except Failure as failure:
        print("locales.py: %s" % failure, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
