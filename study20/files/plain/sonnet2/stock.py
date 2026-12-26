#!/usr/bin/env python3
"""stock - a small stock book kept in a JSON file, with a log of all changes."""
import json
import os
import re
import sys

SKU = re.compile(r"[A-Z0-9][A-Z0-9-]*")
WORD = re.compile(r"[a-z][a-z0-9_-]*")          # PLACE, UNIT and TAG
NUMBER = re.compile(r"[0-9]+")
PRICE = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
KINDS = ("receive", "issue", "move", "count", "remove")
SORT_KEYS = ("sku", "name", "quantity", "value")


class UsageError(Exception):
    pass


class StockError(Exception):
    """An error that ends the program with status 1; nothing has been written."""


# ------------------------------------------------------------- argument values

def checked(pattern, what):
    def check(value):
        if not pattern.fullmatch(value):
            raise UsageError(f"wrong {what}: {value!r}")
        return value
    return check


sku_value = checked(SKU, "SKU")
place_value = checked(WORD, "place")
unit_value = checked(WORD, "unit")
tag_value = checked(WORD, "tag")


def number_value(value):
    return int(checked(NUMBER, "number")(value))


def quantity_value(value):
    number = number_value(value)
    if number == 0:
        raise UsageError("the quantity must not be 0")
    return number


def price_value(value):
    """A price as a number of cents."""
    checked(PRICE, "price")(value)
    whole, _, fraction = value.partition(".")
    return int(whole) * 100 + int(fraction.ljust(2, "0"))


def text_value(value):
    if any(c in value for c in "\t\n\r"):
        raise UsageError("tabs and line breaks are not allowed")
    return value


def choice(*choices):
    def check(value):
        if value not in choices:
            raise UsageError(f"{value!r} is not one of {', '.join(choices)}")
        return value
    return check


def any_value(value):
    return value


def format_money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


# ----------------------------------------------------------------- command line

class Command:
    def __init__(self, arguments=(), flags=(), options=None, repeatable=()):
        self.arguments = arguments          # (name, check) pairs
        self.flags = flags
        self.options = options or {}        # option -> check
        self.repeatable = repeatable


MOVEMENT = Command([("sku", sku_value), ("qty", quantity_value)],
                   options={"--at": place_value, "--note": text_value})

COMMANDS = {
    "init": Command(flags=("--force",), options={"--place": place_value}),
    "add": Command([("sku", sku_value), ("name", text_value)], flags=("--update",),
                   options={"--unit": unit_value, "--min": number_value,
                            "--price": price_value, "--tag": tag_value},
                   repeatable=("--tag",)),
    "remove": Command([("sku", sku_value)], flags=("--force",)),
    "receive": MOVEMENT,
    "issue": MOVEMENT,
    "count": Command([("sku", sku_value), ("qty", number_value)],
                     options={"--at": place_value, "--note": text_value}),
    "move": Command([("sku", sku_value), ("qty", quantity_value),
                     ("source", place_value), ("target", place_value)],
                    options={"--note": text_value}),
    "apply": Command([("files", any_value)], flags=("--keep-going",),
                     options={"--rejects": any_value}),
    "list": Command(flags=("--low", "--reverse"),
                    options={"--tag": tag_value, "--at": place_value,
                             "--sort": choice(*SORT_KEYS),
                             "--format": choice("text", "json")},
                    repeatable=("--tag",)),
    "log": Command(options={"--sku": sku_value, "--kind": choice(*KINDS),
                            "--last": number_value},
                   repeatable=("--kind",)),
    "export": Command([("folder", any_value)]),
}


def option_value(args, option):
    value = next(args, None)
    if value is None or value.startswith("-"):
        raise UsageError(f"missing value for {option}")
    return value


def parse_args(argv):
    """Return (command name, dict of arguments and options)."""
    args = iter(argv)
    result = {"store": "stock.json", "log": "stock.log"}
    for arg in args:
        if arg in ("--store", "--log"):
            result[arg[2:]] = option_value(args, arg)
        elif arg in COMMANDS:
            name = arg
            break
        else:
            raise UsageError(f"unknown command or option {arg}")
    else:
        raise UsageError("no command")

    command = COMMANDS[name]
    positional = []
    closed = False
    for arg in args:
        # A lone "-" is stdin, and only apply has a use for it.
        if not arg.startswith("-") or (arg == "-" and name == "apply"):
            if closed:
                raise UsageError("the arguments must stand together")
            positional.append(arg)
            continue
        closed = bool(positional)
        if arg in command.flags:
            result[arg[2:]] = True
        elif arg in command.options:
            value = command.options[arg](option_value(args, arg))
            if arg in command.repeatable:
                result.setdefault(arg[2:], []).append(value)
            else:
                result[arg[2:]] = value
        else:
            raise UsageError(f"unknown option {arg}")

    if name == "apply":
        if not positional:
            raise UsageError("no FILE given")
        if positional.count("-") > 1:
            raise UsageError('"-" may be given only once')
        if "rejects" in result and "keep-going" not in result:
            raise UsageError("--rejects needs --keep-going")
        result["files"] = positional
    else:
        if len(positional) != len(command.arguments):
            raise UsageError(f"wrong number of arguments for {name}")
        for (key, check), value in zip(command.arguments, positional):
            result[key] = check(value)
    return name, result


# ----------------------------------------------------------------------- files

def check_writable(path):
    """Fail early if path cannot become a file, so that nothing is half done."""
    if os.path.isdir(path):
        raise StockError(f"{path} is a folder")
    check_folder(os.path.dirname(path))


def check_folder(path):
    while path and not os.path.exists(path):
        path = os.path.dirname(path)
    if path and not os.path.isdir(path):
        raise StockError(f"{path} is a file")


def make_parent(path):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)


def write_file(path, text, mode="w"):
    make_parent(path)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


def read_lines(path_or_stdin):
    if path_or_stdin == "-":
        data = sys.stdin.buffer.read()
    else:
        with open(path_or_stdin, "rb") as f:
            data = f.read()
    lines = data.decode("utf-8", "surrogateescape").split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


# ----------------------------------------------------------------------- store

def quantity(item):
    return sum(item["places"].values())


def is_low(item):
    return quantity(item) < item["min"]


def load_store(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            return json.load(f)
    except FileNotFoundError:
        raise StockError(f"there is no store {path}")


def store_text(store):
    items = {}
    for sku in sorted(store["items"]):
        item = store["items"][sku]
        items[sku] = {
            "name": item["name"],
            "unit": item["unit"],
            "min": item["min"],
            "price": item["price"],
            "tags": sorted(item["tags"]),
            "places": dict(sorted(item["places"].items())),
        }
    ordered = {"place": store["place"], "next": store["next"], "items": items}
    return json.dumps(ordered, indent=2, ensure_ascii=False) + "\n"


class Book:
    """The store together with the log lines that are still to be written."""

    def __init__(self, options):
        self.store_path = options["store"]
        self.log_path = options["log"]
        self.store = load_store(self.store_path)
        self.new_lines = []

    def item(self, sku):
        try:
            return self.store["items"][sku]
        except KeyError:
            raise StockError(f"there is no item {sku}")

    def record(self, kind, sku, place, new, note):
        """Set the quantity of an item in a place and log the change."""
        places = self.item(sku)["places"]
        old = places.get(place, 0)
        if new:
            places[place] = new
        else:
            places.pop(place, None)
        number = self.store["next"]
        self.store["next"] = number + 1
        self.new_lines.append(
            f"{number}\t{kind}\t{sku}\t{place}\t{new - old:+d}\t{new}\t{note}\n")
        return f"{sku} {place}: {old} -> {new}"

    def movement(self, kind, sku, qty, place, note):
        """receive, issue or count; returns the line to print."""
        place = place or self.store["place"]
        old = self.item(sku)["places"].get(place, 0)
        if kind == "receive":
            new = old + qty
        elif kind == "issue":
            if qty > old:
                raise StockError(f"only {old} of {sku} in {place}")
            new = old - qty
        else:
            new = qty
        return self.record(kind, sku, place, new, note)

    def move(self, sku, qty, source, target, note):
        """Returns the two lines to print."""
        places = self.item(sku)["places"]
        if source == target:
            raise StockError("cannot move to the same place")
        have = places.get(source, 0)
        if qty > have:
            raise StockError(f"only {have} of {sku} in {source}")
        there = places.get(target, 0)
        return [self.record("move", sku, source, have - qty, note),
                self.record("move", sku, target, there + qty, note)]

    def check_writable(self):
        check_writable(self.store_path)
        if self.new_lines:
            check_writable(self.log_path)

    def save(self):
        self.check_writable()
        if self.new_lines:
            write_file(self.log_path, "".join(self.new_lines), "a")
        write_file(self.store_path, store_text(self.store))


def low_line(sku, item):
    return f"low {sku}: {quantity(item)} of {item['min']}"


# -------------------------------------------------------------------- commands

def cmd_init(options):
    path, log = options["store"], options["log"]
    if os.path.exists(path) and not options.get("force"):
        raise StockError(f"{path} exists already")
    check_writable(path)
    if os.path.isdir(log):
        raise StockError(f"{log} is a folder")
    if os.path.lexists(log):
        os.remove(log)
    store = {"place": options.get("place", "main"), "next": 1, "items": {}}
    write_file(path, store_text(store))
    print(f"created {path}")


def cmd_add(options):
    book = Book(options)
    items = book.store["items"]
    sku = options["sku"]
    if options.get("update"):
        item = book.item(sku)
    else:
        if sku in items:
            raise StockError(f"{sku} exists already")
        item = items[sku] = {"unit": "pcs", "min": 0, "price": "0.00",
                             "tags": [], "places": {}}
    item["name"] = options["name"]
    for key in ("unit", "min"):
        if key in options:
            item[key] = options[key]
    if "price" in options:
        item["price"] = format_money(options["price"])
    if "tag" in options:
        item["tags"] = sorted(set(options["tag"]))
    book.save()
    print(f"{'updated' if options.get('update') else 'added'} {sku}")


def cmd_remove(options):
    book = Book(options)
    sku = options["sku"]
    places = book.item(sku)["places"]
    if places and not options.get("force"):
        raise StockError(f"{sku} is still in stock")
    for place in sorted(places):
        book.record("remove", sku, place, 0, "")
    del book.store["items"][sku]
    book.save()
    print(f"removed {sku}")


def cmd_movement(kind, options):
    book = Book(options)
    sku = options["sku"]
    item = book.item(sku)
    was_low = is_low(item)
    note = options.get("note", "")
    if kind == "move":
        output = book.move(sku, options["qty"], options["source"],
                           options["target"], note)
    else:
        output = [book.movement(kind, sku, options["qty"], options.get("at"), note)]
    if is_low(item) and not was_low:
        output.append(low_line(sku, item))
    book.save()
    print("\n".join(output))


def apply_line(book, text):
    """Carry out one line of a movement file; raise if the line is bad."""
    if "\t" in text or "\r" in text:
        raise UsageError("tabs and line breaks are not allowed")
    words = [w for w in text.split(" ") if w]
    kind = words[0]

    def place(word):
        return book.store["place"] if word == "-" else place_value(word)

    if kind in ("receive", "issue", "count") and len(words) >= 4:
        sku = sku_value(words[1])
        qty = (number_value if kind == "count" else quantity_value)(words[2])
        book.movement(kind, sku, qty, place(words[3]), " ".join(words[4:]))
    elif kind == "move" and len(words) >= 5:
        sku = sku_value(words[1])
        qty = quantity_value(words[2])
        book.move(sku, qty, place(words[3]), place(words[4]), " ".join(words[5:]))
    else:
        raise UsageError("not a movement")


def cmd_apply(options):
    book = Book(options)
    files = []
    for path in options["files"]:
        try:
            files.append((path, read_lines(path)))
        except OSError as e:
            raise StockError(f"cannot read {path}: {e.strerror}")
    items = book.store["items"]
    low_before = {sku for sku, item in items.items() if is_low(item)}

    applied = 0
    rejected = []
    for path, lines in files:
        for number, line in enumerate(lines, 1):
            text = line.strip(" ")
            if not text or text.startswith("#"):
                continue
            # A bad line raises before it has changed anything.
            try:
                apply_line(book, text)
            except (UsageError, StockError, ValueError) as e:
                if not options.get("keep-going"):
                    raise StockError(f"{path}:{number}: {e}")
                rejected.append(f"{path}:{number}: {text}\n")
            else:
                applied += 1

    rejects = options.get("rejects")
    if rejects is not None:
        check_writable(rejects)
    if applied:
        book.save()
    if rejects is not None:
        write_file(rejects, "".join(rejected))
    print(f"applied {applied}, rejected {len(rejected)}")
    for sku in sorted(items):
        if is_low(items[sku]) and sku not in low_before:
            print(low_line(sku, items[sku]))


def cmd_list(options):
    book = Book(options)
    place = options.get("at")
    rows = []
    for sku, item in book.store["items"].items():
        if not set(options.get("tag", [])) <= set(item["tags"]):
            continue
        if options.get("low") and not is_low(item):
            continue
        if place and place not in item["places"]:
            continue
        count = item["places"][place] if place else quantity(item)
        rows.append({"sku": sku, "name": item["name"], "quantity": count,
                     "unit": item["unit"],
                     "value": count * price_value(item["price"])})
    key = options.get("sort", "sku")
    rows.sort(key=lambda row: (row[key], row["sku"]))
    if options.get("reverse"):
        rows.reverse()
    total = sum(row["value"] for row in rows)
    for row in rows:
        row["value"] = format_money(row["value"])
    if options.get("format") == "json":
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    for row in rows:
        print("{sku}  {name}  {quantity} {unit}  {value}".format(**row))
    print(f"items {len(rows)}, value {format_money(total)}")


def cmd_log(options):
    load_store(options["store"])
    if not os.path.exists(options["log"]):
        return
    try:
        lines = read_lines(options["log"])
    except OSError as e:
        raise StockError(f"cannot read {options['log']}: {e.strerror}")
    kinds = options.get("kind")
    chosen = []
    for line in lines:
        fields = line.split("\t")
        if "sku" in options and fields[2] != options["sku"]:
            continue
        if kinds and fields[1] not in kinds:
            continue
        chosen.append(line)
    if "last" in options:
        chosen = chosen[max(0, len(chosen) - options["last"]):]
    for line in chosen:
        print(line)


def csv_field(value):
    text = str(value)
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def export_files(items):
    """The files that export writes, as a dict from name to text."""
    places = {}
    orders = []
    for sku in sorted(items):
        item = items[sku]
        for place, count in item["places"].items():
            row = (sku, item["name"], count, item["unit"])
            places.setdefault(place, []).append(",".join(map(csv_field, row)) + "\n")
        if is_low(item):
            orders.append(f"{sku} {item['min'] - quantity(item)} {item['unit']}\n")
    files = {f"{place}.csv": "sku,name,quantity,unit\n" + "".join(rows)
             for place, rows in places.items()}
    if orders:
        files["orders.txt"] = "".join(orders)
    return files


def cmd_export(options):
    book = Book(options)
    folder = options["folder"]
    if not folder:
        raise StockError("the FOLDER has no name")
    check_folder(folder)
    files = export_files(book.store["items"])
    for name in files:
        if os.path.isdir(os.path.join(folder, name)):
            raise StockError(f"{folder}/{name} is a folder")
    stale = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if ((name.endswith(".csv") or name == "orders.txt")
                    and name not in files and not os.path.isdir(path)):
                stale.append(name)
    os.makedirs(folder, exist_ok=True)
    for name in stale:
        os.remove(os.path.join(folder, name))
        print(f"deleted {folder}/{name}")
    for name in sorted(files):
        write_file(os.path.join(folder, name), files[name])
        print(f"wrote {folder}/{name}")


HANDLERS = {
    "init": cmd_init,
    "add": cmd_add,
    "remove": cmd_remove,
    "apply": cmd_apply,
    "list": cmd_list,
    "log": cmd_log,
    "export": cmd_export,
}


def main(argv):
    try:
        name, options = parse_args(argv)
        if name in HANDLERS:
            HANDLERS[name](options)
        else:
            cmd_movement(name, options)
    except UsageError as e:
        print(f"stock: {e}", file=sys.stderr)
        return 2
    except (StockError, OSError) as e:
        print(f"stock: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
