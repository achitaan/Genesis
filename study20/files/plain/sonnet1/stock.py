#!/usr/bin/env python3
"""stock - a small stock book kept in a JSON file, with a log of changes."""

import json
import os
import re
import sys
from dataclasses import dataclass

ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}
KINDS = ("receive", "issue", "move", "count", "remove")
SORT_KEYS = ("sku", "name", "quantity", "value")


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class StockError(Exception):
    """A command cannot be carried out (exit status 1)."""


# ---------------------------------------------------------------- values

def validator(test, what):
    def check(text):
        if not test(text):
            raise UsageError(f"bad {what}: {text!r}")
        return text
    return check


def pattern(regex, what):
    return validator(re.compile(regex).fullmatch, what)


sku = pattern(r"[A-Z0-9][A-Z0-9-]*", "SKU")
word = pattern(r"[a-z][a-z0-9_-]*", "name of a place, unit or tag")
free_text = pattern(r"[^\t\r\n]*", "text")
digits = pattern(r"[0-9]+", "number")
price_text = pattern(r"[0-9]+(\.[0-9]{1,2})?", "price")


def whole(text):
    return int(digits(text))


def positive(text):
    number = whole(text)
    if not number:
        raise UsageError("QTY must be above 0")
    return number


def price(text):
    """The price in the form of the store, such as 0.50."""
    units, _, cents = price_text(text).partition(".")
    return f"{int(units)}.{cents:0<2}"


def one_of(*choices):
    return validator(lambda text: text in choices, "value")


def to_cents(amount):
    units, cents = amount.split(".")
    return int(units) * 100 + int(cents)


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


# ---------------------------------------------------------------- command line

@dataclass
class Command:
    positionals: list  # (name, parser)
    options: dict      # option -> parser, or None for a flag
    repeated: tuple = ()
    rest: bool = False  # the last positional may be given several times


MOVEMENT = Command([("sku", sku), ("qty", positive)],
                   {"--at": word, "--note": free_text})
COMMANDS = {
    "init": Command([], {"--place": word, "--force": None}),
    "add": Command(
        [("sku", sku), ("name", free_text)],
        {"--unit": word, "--min": whole, "--price": price, "--tag": word,
         "--update": None},
        repeated=("--tag",)),
    "remove": Command([("sku", sku)], {"--force": None}),
    "receive": MOVEMENT,
    "issue": MOVEMENT,
    "count": Command([("sku", sku), ("qty", whole)], MOVEMENT.options),
    "move": Command([("sku", sku), ("qty", positive), ("source", word),
                     ("dest", word)], {"--note": free_text}),
    "apply": Command([("files", str)],
                     {"--keep-going": None, "--rejects": str}, rest=True),
    "list": Command(
        [], {"--tag": word, "--at": word, "--low": None,
             "--sort": one_of(*SORT_KEYS), "--reverse": None,
             "--format": one_of("text", "json")},
        repeated=("--tag",)),
    "log": Command([], {"--sku": sku, "--kind": one_of(*KINDS), "--last": whole},
                   repeated=("--kind",)),
    "export": Command([("folder", str)], {}),
}


def option_value(argv, index):
    if index + 1 >= len(argv) or argv[index + 1].startswith("-"):
        raise UsageError(f"{argv[index]} needs a value")
    return argv[index + 1]


def parse_command_line(argv):
    """Return (command name, arguments as a dict)."""
    args = {"store": "stock.json", "log_file": "stock.log"}
    index = 0
    while index < len(argv) and argv[index] in ("--store", "--log"):
        key = "store" if argv[index] == "--store" else "log_file"
        args[key] = option_value(argv, index)
        index += 2
    if index == len(argv) or argv[index] not in COMMANDS:
        raise UsageError("missing or unknown command")
    name = argv[index]
    command = COMMANDS[name]
    index += 1

    words = []
    for option in command.repeated:
        args[option[2:]] = []
    while index < len(argv):
        item = argv[index]
        if item in command.options:
            parse = command.options[item]
            key = item[2:].replace("-", "_")
            if parse is None:
                args[key] = True
                index += 1
                continue
            value = parse(option_value(argv, index))
            if item in command.repeated:
                args[key].append(value)
            else:
                args[key] = value
            index += 2
        elif item.startswith("-") and not (item == "-" and name == "apply"):
            raise UsageError(f"unknown option {item}")
        else:
            words.append(item)
            index += 1

    expected = len(command.positionals)
    if len(words) < expected or (len(words) > expected and not command.rest):
        raise UsageError("missing or superfluous argument")
    for position, (key, parse) in enumerate(command.positionals):
        if command.rest and position == expected - 1:
            args[key] = [parse(w) for w in words[position:]]
        else:
            args[key] = parse(words[position])

    if name == "apply":
        if args["files"].count("-") > 1:
            raise UsageError("stdin can be read only once")
        if "rejects" in args and "keep_going" not in args:
            raise UsageError("--rejects needs --keep-going")
    return name, args


# ---------------------------------------------------------------- files

def check_writable(path):
    """Fail before anything is changed if path cannot become a file."""
    if os.path.isdir(path):
        raise StockError(f"{path} is a folder")
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise StockError(f"{parent} is not a folder")
        parent = os.path.dirname(parent)


def write_file(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, newline="", **ENCODING) as file:
        file.write(text)


def to_json(value, indent=""):
    """JSON in the store's layout; only double quote and backslash escaped."""
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(value, int):
        return str(value)
    inner = indent + "  "
    if isinstance(value, dict):
        opening, closing = "{}"
        items = [f"{to_json(k)}: {to_json(v, inner)}" for k, v in value.items()]
    else:
        opening, closing = "[]"
        items = [to_json(v, inner) for v in value]
    if not items:
        return opening + closing
    body = ",\n".join(inner + item for item in items)
    return f"{opening}\n{body}\n{indent}{closing}"


# ---------------------------------------------------------------- store

class Store:
    """The items in memory, and the log lines of the changes made to them."""

    def __init__(self, data):
        self.place = data["place"]
        self.next = data["next"]
        self.items = data["items"]
        self.new_lines = []

    @classmethod
    def load(cls, path):
        if not os.path.isfile(path):
            raise StockError(f"there is no store {path}")
        with open(path, **ENCODING) as file:
            return cls(json.loads(file.read(), strict=False))

    def text(self):
        items = {}
        for code in sorted(self.items):
            item = self.items[code]
            items[code] = {
                "name": item["name"],
                "unit": item["unit"],
                "min": item["min"],
                "price": item["price"],
                "tags": sorted(item["tags"]),
                "places": dict(sorted(item["places"].items())),
            }
        data = {"place": self.place, "next": self.next, "items": items}
        return to_json(data) + "\n"

    def item(self, code):
        if code not in self.items:
            raise StockError(f"no item {code}")
        return self.items[code]

    def quantity(self, code):
        return sum(self.items[code]["places"].values())

    def at(self, code, place):
        return self.item(code)["places"].get(place, 0)

    def is_low(self, code):
        return self.quantity(code) < self.items[code]["min"]

    def low_line(self, code):
        return f"low {code}: {self.quantity(code)} of {self.items[code]['min']}"

    def book(self, kind, code, place, quantity, note):
        """Set the quantity in a place and log it; return the printed line."""
        places = self.items[code]["places"]
        before = places.get(place, 0)
        if quantity:
            places[place] = quantity
        else:
            places.pop(place, None)
        fields = [self.next, kind, code, place, f"{quantity - before:+d}",
                  quantity, note]
        self.new_lines.append("\t".join(map(str, fields)) + "\n")
        self.next += 1
        return f"{code} {place}: {before} -> {quantity}"

    # The movements check everything before they change anything.

    def receive(self, code, qty, place, note):
        return [self.book("receive", code, place, self.at(code, place) + qty, note)]

    def issue(self, code, qty, place, note):
        return [self.book("issue", code, place, self.enough(code, qty, place), note)]

    def count(self, code, qty, place, note):
        self.item(code)
        return [self.book("count", code, place, qty, note)]

    def move(self, code, qty, source, dest, note):
        left = self.enough(code, qty, source)
        if source == dest:
            raise StockError("FROM and TO are the same")
        return [self.book("move", code, source, left, note),
                self.book("move", code, dest, self.at(code, dest) + qty, note)]

    def enough(self, code, qty, place):
        """What remains in place after taking qty."""
        there = self.at(code, place)
        if there < qty:
            raise StockError(f"only {there} of {code} in {place}")
        return there - qty

    def save(self, args):
        """Write the store and append the new log lines."""
        check_writable(args["store"])
        if self.new_lines:
            check_writable(args["log_file"])
        write_file(args["store"], self.text())
        if self.new_lines:
            write_file(args["log_file"], "".join(self.new_lines), "a")


# ---------------------------------------------------------------- commands

def cmd_init(args):
    path, log = args["store"], args["log_file"]
    if os.path.exists(path) and "force" not in args:
        raise StockError(f"{path} exists")
    check_writable(path)
    if os.path.isdir(log):
        raise StockError(f"{log} is a folder")
    store = Store({"place": args.get("place", "main"), "next": 1, "items": {}})
    write_file(path, store.text())
    if os.path.isfile(log):
        os.remove(log)
    print(f"created {path}")


def cmd_add(args):
    store = Store.load(args["store"])
    code, update = args["sku"], "update" in args
    if update:
        item = store.item(code)
    elif code in store.items:
        raise StockError(f"{code} exists")
    else:
        item = store.items[code] = {
            "unit": "pcs", "min": 0, "price": "0.00", "tags": [], "places": {}}
    item["name"] = args["name"]
    for key in ("unit", "min", "price"):
        if key in args:
            item[key] = args[key]
    if args["tag"]:
        item["tags"] = sorted(set(args["tag"]))
    store.save(args)
    print(f"{'updated' if update else 'added'} {code}")


def cmd_remove(args):
    store = Store.load(args["store"])
    code = args["sku"]
    places = sorted(store.item(code)["places"])
    if places and "force" not in args:
        raise StockError(f"{code} still has stock")
    for place in places:
        store.book("remove", code, place, 0, "")
    del store.items[code]
    store.save(args)
    print(f"removed {code}")


def movement(name, args):
    """receive, issue, count and move."""
    store = Store.load(args["store"])
    code = args["sku"]
    store.item(code)
    was_low = store.is_low(code)
    note = args.get("note", "")
    if name == "move":
        lines = store.move(code, args["qty"], args["source"], args["dest"], note)
    else:
        place = args.get("at", store.place)
        lines = getattr(store, name)(code, args["qty"], place, note)
    if store.is_low(code) and not was_low:
        lines.append(store.low_line(code))
    store.save(args)
    print("\n".join(lines))


def apply_line(store, text):
    """Carry out one line of a movement file."""
    words = [w for w in text.split(" ") if w]
    name = words[0]
    try:
        if name in ("receive", "issue", "count"):
            fixed = 4
        elif name == "move":
            fixed = 5
        else:
            raise StockError(f"unknown command {name}")
        if len(words) < fixed:
            raise StockError("words are missing")
        code = sku(words[1])
        qty = (whole if name == "count" else positive)(words[2])
        places = [store.place if p == "-" else word(p) for p in words[3:fixed]]
        note = free_text(" ".join(words[fixed:]))
    except UsageError as error:
        raise StockError(str(error))
    getattr(store, name)(code, qty, *places, note)


def read_movements(path):
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, **ENCODING) as file:
                text = file.read()
    except OSError as error:
        raise StockError(f"cannot read {path}: {error}")
    return text.split("\n")


def cmd_apply(args):
    store = Store.load(args["store"])
    files = [(path, read_movements(path)) for path in args["files"]]
    low_before = {code for code in store.items if store.is_low(code)}
    applied, rejects = 0, []
    for path, lines in files:
        for number, line in enumerate(lines, 1):
            line = line.strip(" ")
            if not line or line.startswith("#"):
                continue
            try:
                apply_line(store, line)
                applied += 1
            except StockError as error:
                if "keep_going" not in args:
                    raise StockError(f"{path}:{number}: {error}")
                rejects.append(f"{path}:{number}: {line}\n")

    if "rejects" in args:
        check_writable(args["rejects"])
    store.save(args)
    if "rejects" in args:
        write_file(args["rejects"], "".join(rejects))
    print(f"applied {applied}, rejected {len(rejects)}")
    for code in sorted(store.items):
        if store.is_low(code) and code not in low_before:
            print(store.low_line(code))


def listed_items(store, args):
    """The rows that list shows, in order."""
    rows = []
    for code, item in store.items.items():
        if not set(args["tag"]) <= set(item["tags"]):
            continue
        if "low" in args and not store.is_low(code):
            continue
        if "at" in args:
            if args["at"] not in item["places"]:
                continue
            quantity = item["places"][args["at"]]
        else:
            quantity = store.quantity(code)
        rows.append({"sku": code, "name": item["name"], "quantity": quantity,
                     "unit": item["unit"],
                     "value": quantity * to_cents(item["price"])})
    key = args.get("sort", "sku")
    rows.sort(key=lambda row: (row[key], row["sku"]),
              reverse="reverse" in args)
    return rows


def cmd_list(args):
    rows = listed_items(Store.load(args["store"]), args)
    if args.get("format") == "json":
        print(to_json([dict(row, value=money(row["value"])) for row in rows]))
        return
    for row in rows:
        print(f"{row['sku']}  {row['name']}  {row['quantity']} {row['unit']}"
              f"  {money(row['value'])}")
    total = sum(row["value"] for row in rows)
    print(f"items {len(rows)}, value {money(total)}")


def cmd_log(args):
    Store.load(args["store"])
    if not os.path.exists(args["log_file"]):
        return
    with open(args["log_file"], newline="", **ENCODING) as file:
        lines = [line for line in file.read().split("\n") if line]
    chosen = []
    for line in lines:
        fields = line.split("\t")
        if "sku" in args and fields[2] != args["sku"]:
            continue
        if args["kind"] and fields[1] not in args["kind"]:
            continue
        chosen.append(line)
    if "last" in args:
        chosen = chosen[max(len(chosen) - args["last"], 0):]
    for line in chosen:
        print(line)


def csv_line(values):
    fields = []
    for value in map(str, values):
        if "," in value or '"' in value:
            value = '"' + value.replace('"', '""') + '"'
        fields.append(value)
    return ",".join(fields) + "\n"


def export_files(store):
    """Return {file name: contents} of everything export writes."""
    files = {}
    for code in sorted(store.items):
        item = store.items[code]
        for place, quantity in item["places"].items():
            name = f"{place}.csv"
            files.setdefault(name, csv_line(["sku", "name", "quantity", "unit"]))
            files[name] += csv_line([code, item["name"], quantity, item["unit"]])
    orders = "".join(
        f"{code} {store.items[code]['min'] - store.quantity(code)} "
        f"{store.items[code]['unit']}\n"
        for code in sorted(store.items) if store.is_low(code))
    if orders:
        files["orders.txt"] = orders
    return files


def cmd_export(args):
    files = export_files(Store.load(args["store"]))
    folder = args["folder"]
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise StockError(f"{folder} is a file")
    for name in files:
        check_writable(os.path.join(folder, name))
    os.makedirs(folder, exist_ok=True)

    stale = sorted(
        name for name in os.listdir(folder)
        if (name.endswith(".csv") or name == "orders.txt") and name not in files
        and not os.path.isdir(os.path.join(folder, name)))
    for name in stale:
        os.remove(os.path.join(folder, name))
        print(f"deleted {os.path.join(folder, name)}")
    for name in sorted(files):
        write_file(os.path.join(folder, name), files[name])
        print(f"wrote {os.path.join(folder, name)}")


def run(argv):
    name, args = parse_command_line(argv)
    if name in ("receive", "issue", "count", "move"):
        movement(name, args)
    else:
        globals()[f"cmd_{name}"](args)


def main(argv):
    sys.stdout.reconfigure(newline="\n", **ENCODING)
    sys.stdin.reconfigure(**ENCODING)
    try:
        run(argv)
    except UsageError as error:
        print(f"stock: {error}", file=sys.stderr)
        return 2
    except (StockError, OSError, ValueError) as error:
        print(f"stock: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
