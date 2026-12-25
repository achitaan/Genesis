"""Keep the translation files of a program complete."""
import json
import os
import sys

KINDS = ["missing", "empty", "extra", "placeholders", "spaces"]
MESSAGES = {
    "missing": "missing",
    "empty": "empty",
    "extra": "extra",
    "placeholders": "placeholders differ",
    "spaces": "outer spaces differ",
}
WORD_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"

# For each command: the options that take a value and the options that are flags.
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


class Failure(Exception):
    """Wrong usage or another error that ends the program with status 2."""


class Language:
    """One language file: its texts by key, in file order, and its groups."""

    def __init__(self, name, path):
        self.name = name
        self.path = path
        self.texts = {}
        self.groups = set()
        self.content = ""
        self.exists = False


class Command:
    """The command line, split into arguments and options."""

    def __init__(self, argv):
        if not argv or argv[0] not in VALUE_OPTIONS:
            raise Failure("expected a command: check, sync, export, import, rename")
        self.name = argv[0]
        self.arguments = []
        self.options = {}
        position = 1
        while position < len(argv) and not argv[position].startswith("--"):
            self.arguments.append(argv[position])
            position += 1
        while position < len(argv):
            option = argv[position]
            if option in FLAG_OPTIONS[self.name]:
                value = ""
                position += 1
            elif option in ["--dir", "--base"] or option in VALUE_OPTIONS[self.name]:
                if position + 1 >= len(argv):
                    raise Failure("missing value of " + option)
                value = argv[position + 1]
                position += 2
            else:
                raise Failure("unexpected argument " + option)
            if option not in self.options:
                self.options[option] = []
            self.options[option].append(value)

    def flag(self, option):
        return option in self.options

    def values(self, option):
        if option in self.options:
            return self.options[option]
        return []

    def value(self, option, default):
        if option in self.options:
            return self.options[option][-1]
        return default


# ---------------------------------------------------------------- language files

def valid_language_name(name):
    if name == "":
        return False
    for character in name:
        if character not in WORD_CHARACTERS and character != "-":
            return False
    return True


def flatten(value, prefix, language):
    """Add the members of a parsed JSON object to a language."""
    for name in value:
        if name == "" or "." in name:
            raise Failure("bad member name in " + language.path)
        child = value[name]
        key = prefix + name
        if isinstance(child, str):
            language.texts[key] = child
        elif isinstance(child, dict):
            language.groups.add(key)
            flatten(child, key + ".", language)
        else:
            raise Failure("not a text or group in " + language.path)


def read_text(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def write_text(path, content):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)


def read_language(name, path):
    language = Language(name, path)
    language.content = read_text(path)
    language.exists = True
    try:
        parsed = json.loads(language.content)
    except ValueError:
        raise Failure("not JSON: " + path)
    if not isinstance(parsed, dict):
        raise Failure("not a JSON object: " + path)
    flatten(parsed, "", language)
    return language


def read_languages(folder):
    languages = {}
    if not os.path.isdir(folder):
        raise Failure("no folder " + folder)
    for filename in sorted(os.listdir(folder)):
        path = os.path.join(folder, filename)
        if not filename.endswith(".json") or not os.path.isfile(path):
            continue
        name = filename[:-len(".json")]
        if valid_language_name(name):
            languages[name] = read_language(name, path)
    return languages


def quoted(text):
    text = text.replace("\\", "\\\\").replace("\"", "\\\"")
    text = text.replace("\n", "\\n").replace("\t", "\\t")
    return "\"" + text + "\""


def format_group(entries, indent):
    """Format a list of (path parts, text) pairs as a JSON object."""
    if not entries:
        return "{}"
    names = []
    members = {}
    for parts, text in entries:
        name = parts[0]
        if name not in members:
            members[name] = []
            names.append(name)
        members[name].append((parts[1:], text))
    inner = indent + "  "
    lines = []
    for name in names:
        children = members[name]
        if len(children[0][0]) == 0:
            value = quoted(children[0][1])
        else:
            value = format_group(children, inner)
        lines.append(inner + quoted(name) + ": " + value)
    return "{\n" + ",\n".join(lines) + "\n" + indent + "}"


def format_language(keys, texts):
    entries = []
    for key in keys:
        entries.append((key.split("."), texts[key]))
    return format_group(entries, "") + "\n"


def prefixes(key):
    """The paths of the groups that a key stands in."""
    parts = key.split(".")
    result = []
    for length in range(1, len(parts)):
        result.append(".".join(parts[:length]))
    return result


def output_keys(base, texts, prune):
    """The keys to write: base keys first, then the extra keys that may stay."""
    keys = []
    groups = set()
    for key in base.texts:
        if key in texts:
            keys.append(key)
            groups.update(prefixes(key))
    present = set(keys)
    if prune:
        return keys
    for key in texts:
        if key in base.texts or key in groups:
            continue
        blocked = False
        for prefix in prefixes(key):
            if prefix in present:
                blocked = True
        if not blocked:
            keys.append(key)
    return keys


def selected_languages(languages, names, base_name):
    for name in names:
        if name not in languages or name == base_name:
            raise Failure("not a language to work on: " + name)
    if names:
        return sorted(set(names))
    return [name for name in sorted(languages) if name != base_name]


# ---------------------------------------------------------------- check

def placeholders(text):
    found = set()
    start = text.find("{")
    while start >= 0:
        end = start + 1
        while end < len(text) and text[end] in WORD_CHARACTERS:
            end += 1
        if end > start + 1 and end < len(text) and text[end] == "}":
            found.add(text[start:end + 1])
        start = text.find("{", start + 1)
    return found


def outer_spaces(text):
    leading = len(text) - len(text.lstrip(" "))
    trailing = len(text) - len(text.rstrip(" "))
    return (leading, trailing)


def problems_of_key(base, language, key):
    """All problems that apply to a key, in the order of their priority."""
    if key not in language.texts:
        return ["missing"]
    if key not in base.texts:
        return ["extra"]
    original = base.texts[key]
    translated = language.texts[key]
    found = []
    if translated == "" and original != "":
        found.append("empty")
    if translated != "" and original != "":
        if placeholders(original) != placeholders(translated):
            found.append("placeholders")
        if outer_spaces(original) != outer_spaces(translated):
            found.append("spaces")
    return found


def check(command, languages, base):
    ignored = command.values("--ignore")
    for kind in ignored:
        if kind not in KINDS:
            raise Failure("unknown kind " + kind)
    names = selected_languages(languages, command.arguments, base.name)
    count = 0
    for name in names:
        language = languages[name]
        keys = list(base.texts)
        keys.extend([key for key in language.texts if key not in base.texts])
        for key in keys:
            for kind in problems_of_key(base, language, key):
                if kind not in ignored:
                    print(name + ": " + key + ": " + MESSAGES[kind])
                    count += 1
                    break
    print(str(count) + " problems in " + str(len(names)) + " languages")
    return 1 if count else 0


# ---------------------------------------------------------------- sync

def sync(command, languages, base, folder):
    fill = command.value("--fill", "empty")
    if fill not in ["empty", "base"]:
        raise Failure("--fill takes empty or base")
    created = []
    for name in command.values("--create"):
        if not valid_language_name(name):
            raise Failure("bad language name " + name)
        if name in created:
            continue
        path = os.path.join(folder, name + ".json")
        if name in languages or os.path.exists(path):
            raise Failure("language exists: " + name)
        languages[name] = Language(name, path)
        created.append(name)
    wanted = command.arguments + created
    names = selected_languages(languages, wanted, base.name)
    dry_run = command.flag("--dry-run")
    changed = False
    for name in names:
        language = languages[name]
        texts = dict(language.texts)
        added = 0
        filled = 0
        for key in base.texts:
            original = base.texts[key]
            if key not in texts:
                texts[key] = original if fill == "base" else ""
                added += 1
            elif fill == "base" and texts[key] == "" and original != "":
                texts[key] = original
                filled += 1
        keys = output_keys(base, texts, command.flag("--prune"))
        removed = len(texts) - len(keys)
        content = format_language(keys, texts)
        status = "unchanged"
        if not language.exists or content != language.content:
            status = "written"
            changed = True
            if not dry_run:
                write_text(language.path, content)
        print(name + ": added " + str(added) + ", filled " + str(filled)
              + ", removed " + str(removed) + ", " + status)
    return 1 if dry_run and changed else 0


# ---------------------------------------------------------------- export

def csv_field(text):
    if "," in text or "\"" in text or "\n" in text:
        return "\"" + text.replace("\"", "\"\"") + "\""
    return text


def csv_line(fields):
    return ",".join([csv_field(field) for field in fields]) + "\n"


def limited_keys(base, only):
    """The base keys, limited to the keys and groups named with --only."""
    if not only:
        return list(base.texts)
    for wanted in only:
        if wanted not in base.texts and wanted not in base.groups:
            raise Failure("the base has no " + wanted)
    keys = []
    for key in base.texts:
        for wanted in only:
            if key == wanted or key.startswith(wanted + "."):
                keys.append(key)
                break
    return keys


def export(command, languages, base):
    names = selected_languages(languages, command.arguments, base.name)
    keys = limited_keys(base, command.values("--only"))
    everything = command.flag("--all")
    folder = command.value("--out", "translate")
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise Failure("not a folder: " + folder)
    for name in names:
        if os.path.isdir(os.path.join(folder, name + ".csv")):
            raise Failure("a folder is in the way in " + folder)
    for name in names:
        language = languages[name]
        lines = [csv_line(["key", base.name, name])]
        for key in keys:
            original = base.texts[key]
            translated = language.texts.get(key, "")
            if everything or (translated == "" and original != ""):
                lines.append(csv_line([key, original, translated]))
        path = os.path.join(folder, name + ".csv")
        rows = len(lines) - 1
        if rows:
            os.makedirs(folder, exist_ok=True)
            write_text(path, "".join(lines))
        elif os.path.isfile(path):
            os.remove(path)
        print(name + ": " + str(rows) + " rows")
    return 0


# ---------------------------------------------------------------- import

def parse_csv(content):
    """Split CSV text into rows of fields; empty lines are left out."""
    rows = []
    row = []
    field = ""
    in_quotes = False
    used = False
    position = 0
    while position < len(content):
        character = content[position]
        if in_quotes:
            if character != "\"":
                field += character
            elif content[position + 1:position + 2] == "\"":
                field += "\""
                position += 1
            else:
                in_quotes = False
        elif character == "\"":
            in_quotes = True
            used = True
        elif character == ",":
            row.append(field)
            field = ""
            used = True
        elif character == "\n":
            if used:
                row.append(field)
                rows.append(row)
            row = []
            field = ""
            used = False
        else:
            field += character
            used = True
        position += 1
    if used:
        row.append(field)
        rows.append(row)
    return rows


def read_csv(path, languages, base):
    if not os.path.isfile(path):
        raise Failure("no file " + path)
    rows = parse_csv(read_text(path))
    if not rows:
        raise Failure("no header in " + path)
    for row in rows:
        if len(row) != 3:
            raise Failure("a row without three fields in " + path)
    header = rows[0]
    if header[0] != "key" or header[1] != base.name:
        raise Failure("bad header in " + path)
    if header[2] not in languages or header[2] == base.name:
        raise Failure("unknown language in " + path)
    return rows


def refusal(base, language, row, overwrite):
    """What happens to one row: "set", "same", "skipped" or why it is refused."""
    key = row[0]
    if row[2] == "":
        return "skipped"
    if key not in base.texts:
        return "unknown key"
    if row[1] != base.texts[key]:
        return "base text changed"
    if placeholders(row[1]) != placeholders(row[2]):
        return "placeholders differ"
    current = language.texts.get(key, "")
    if current == row[2]:
        return "same"
    if current != "" and not overwrite:
        return "already translated"
    return "set"


def import_files(command, languages, base):
    if not command.arguments:
        raise Failure("no CSV file given")
    tables = []
    for path in command.arguments:
        tables.append(read_csv(path, languages, base))
    changed = set()
    refused_files = set()
    for number in range(len(command.arguments)):
        path = command.arguments[number]
        rows = tables[number]
        language = languages[rows[0][2]]
        counts = {"set": 0, "same": 0, "skipped": 0}
        refused = 0
        for row in rows[1:]:
            outcome = refusal(base, language, row, command.flag("--overwrite"))
            if outcome in counts:
                counts[outcome] += 1
            else:
                refused += 1
                refused_files.add(path)
                print(path + ": " + row[0] + ": " + outcome)
            if outcome == "set":
                language.texts[row[0]] = row[2]
                changed.add(language.name)
        print(path + ": set " + str(counts["set"]) + ", same " + str(counts["same"])
              + ", skipped " + str(counts["skipped"]) + ", refused " + str(refused))
    if not (command.flag("--strict") and refused_files):
        for name in sorted(changed):
            language = languages[name]
            keys = output_keys(base, language.texts, False)
            content = format_language(keys, language.texts)
            if content != language.content:
                write_text(language.path, content)
        if command.flag("--delete"):
            for path in command.arguments:
                if path not in refused_files and os.path.isfile(path):
                    os.remove(path)
    return 1 if refused_files else 0


# ---------------------------------------------------------------- rename

def is_below(key, group):
    return key == group or key.startswith(group + ".")


def rename(command, languages, base):
    if len(command.arguments) != 2:
        raise Failure("rename takes OLD and NEW")
    old = command.arguments[0]
    new = command.arguments[1]
    if old not in base.texts and old not in base.groups:
        raise Failure("the base has no " + old)
    if "" in new.split("."):
        raise Failure("not a valid key: " + new)
    if is_below(old, new) or is_below(new, old):
        raise Failure("OLD and NEW overlap")
    for name in sorted(languages):
        language = languages[name]
        if new in language.texts or new in language.groups:
            raise Failure(new + " exists in " + language.path)
        for prefix in prefixes(new):
            if prefix in language.texts:
                raise Failure("a text stands where " + new + " needs a group")
    for name in sorted(languages):
        language = languages[name]
        if old not in language.texts and old not in language.groups:
            continue
        keys = []
        texts = {}
        count = 0
        for key in language.texts:
            target = key
            if is_below(key, old):
                target = new + key[len(old):]
                count += 1
            keys.append(target)
            texts[target] = language.texts[key]
        print(name + ": " + str(count) + " keys")
        content = format_language(keys, texts)
        if content != language.content and not command.flag("--dry-run"):
            write_text(language.path, content)
    return 0


def run(argv):
    command = Command(argv)
    folder = command.value("--dir", "locales")
    base_name = command.value("--base", "en")
    languages = read_languages(folder)
    if base_name not in languages:
        raise Failure("no base language " + base_name)
    base = languages[base_name]
    if command.name == "check":
        return check(command, languages, base)
    if command.name == "sync":
        return sync(command, languages, base, folder)
    if command.name == "export":
        return export(command, languages, base)
    if command.name == "import":
        return import_files(command, languages, base)
    return rename(command, languages, base)


def main():
    try:
        status = run(sys.argv[1:])
    except Failure as failure:
        print("locales.py: " + str(failure), file=sys.stderr)
        status = 2
    except OSError as error:
        print("locales.py: " + str(error), file=sys.stderr)
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
