#!/usr/bin/env python3
"""stock - a small stock book.

Every command works on a Book in memory and returns a Result: the lines to
print and the files to write or delete. Nothing on the disk changes until a
command has succeeded and all its files are known to be writable.
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field

EXIT_OK = 0
EXIT_FAILED = 1

STDIN = "-"
DEFAULT_PLACE_WORD = "-"  # in the files of apply
MOVEMENT_KINDS = ("receive", "issue", "count", "move")
LOG_KINDS = ("receive", "issue", "move", "count", "remove")
ORDERS_NAME = "orders.txt"


class StockError(Exception):
    """An error that ends the program without any change."""


# --- Files -----------------------------------------------------------------

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_text(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.write(text)


def check_writable(path):
    """Raise StockError if path is a folder or cannot get its folders."""
    if os.path.isdir(path):
        raise StockError(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise StockError(f"{folder} is not a folder")


@dataclass
class Result:
    """What a command wants to print and to change on the disk."""
    output: list = field(default_factory=list)
    save_book: bool = False
    files: dict = field(default_factory=dict)     # further files to write: path -> text
    deletions: list = field(default_factory=list)


# --- The words of the command line and of the files of apply ---------------

def matcher(pattern, description):
    """Return a function that checks a text and raises ValueError if it is wrong."""
    regex = re.compile(pattern)

    def check(text):
        if not regex.fullmatch(text):
            raise ValueError(f"wrong {description}: {text!r}")
        return text
    return check


parse_sku = matcher(r"[A-Z0-9][A-Z0-9-]*", "SKU")
parse_word = matcher(r"[a-z][a-z0-9_-]*", "word")
parse_text = matcher(r"[^\t\n\r]*", "text")
check_digits = matcher(r"[0-9]+", "number")
check_price = matcher(r"[0-9]+(\.[0-9]{1,2})?", "price")


def parse_number(text):
    return int(check_digits(text))


def parse_cents(text):
    whole, _, cents = check_price(text).partition(".")
    return int(whole) * 100 + int(cents.ljust(2, "0"))


def parse_quantity(kind, text):
    quantity = parse_number(text)
    if quantity == 0 and kind != "count":
        raise ValueError(f"the quantity of {kind} must not be 0")
    return quantity


def format_cents(cents):
    return f"{cents // 100}.{cents % 100:02d}"


# --- The book: store and log -----------------------------------------------

@dataclass
class Item:
    name: str
    unit: str = "pcs"
    minimum: int = 0
    price: int = 0  # in cents
    tags: list = field(default_factory=list)
    places: dict = field(default_factory=dict)

    @property
    def quantity(self):
        return sum(self.places.values())

    @property
    def is_low(self):
        return self.quantity < self.minimum


@dataclass
class Movement:
    """A receive, issue, count or move; place None is the default place."""
    kind: str
    sku: str
    quantity: int
    place: str = None
    target: str = None  # only for move
    note: str = ""


class Book:
    """The items of the store and the log lines that are to be added."""

    def __init__(self, place, next_number=1, items=None):
        self.place = place
        self.next_number = next_number
        self.items = items if items is not None else {}
        self.new_log_lines = []

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
        items = {sku: Item(entry["name"], entry["unit"], entry["min"],
                           parse_cents(entry["price"]), entry["tags"], entry["places"])
                 for sku, entry in data["items"].items()}
        return cls(data["place"], data["next"], items)

    def to_json(self):
        items = {}
        for sku, item in sorted(self.items.items()):
            items[sku] = {
                "name": item.name,
                "unit": item.unit,
                "min": item.minimum,
                "price": format_cents(item.price),
                "tags": sorted(item.tags),
                "places": dict(sorted(item.places.items())),
            }
        return to_json({"place": self.place, "next": self.next_number, "items": items})

    def item(self, sku):
        if sku not in self.items:
            raise StockError(f"there is no item {sku}")
        return self.items[sku]

    def low_items(self):
        return {sku for sku, item in self.items.items() if item.is_low}

    def set_quantity(self, kind, sku, place, quantity, note=""):
        """Change one quantity, log it, and return the line that reports it."""
        places = self.items[sku].places
        before = places.pop(place, 0)
        if quantity > 0:
            places[place] = quantity
        self.new_log_lines.append("\t".join([
            str(self.next_number), kind, sku, place, f"{quantity - before:+d}", str(quantity), note]))
        self.next_number += 1
        return f"{sku} {place}: {before} -> {quantity}"

    def carry_out(self, movement):
        """Book a movement and return the lines that report it.

        If the movement is not possible, StockError is raised and the book
        is unchanged.
        """
        kind, sku, quantity = movement.kind, movement.sku, movement.quantity
        place = movement.place or self.place
        held = self.item(sku).places.get(place, 0)
        if kind in ("issue", "move") and held < quantity:
            raise StockError(f"there are only {held} of {sku} in {place}")

        if kind == "move":
            target = movement.target or self.place
            if target == place:
                raise StockError(f"{sku} cannot be moved from {place} to {place}")
            target_held = self.items[sku].places.get(target, 0)
            return [self.set_quantity(kind, sku, place, held - quantity, movement.note),
                    self.set_quantity(kind, sku, target, target_held + quantity, movement.note)]

        after = {"receive": held + quantity, "issue": held - quantity, "count": quantity}[kind]
        return [self.set_quantity(kind, sku, place, after, movement.note)]

    def newly_low_lines(self, low_before):
        """Report the items that are low now but not in the set low_before."""
        return [f"low {sku}: {self.items[sku].quantity} of {self.items[sku].minimum}"
                for sku in sorted(self.low_items() - low_before)]


def to_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def read_book(path):
    if not os.path.exists(path):
        raise StockError(f"there is no store {path}")
    return Book.from_json(read_text(path))


# --- Commands: items -------------------------------------------------------

def command_init(_book, options):
    if os.path.exists(options.store) and not options.force:
        raise StockError(f"{options.store} exists already")
    result = Result([f"created {options.store}"])
    result.files[options.store] = Book(options.place).to_json()
    if os.path.exists(options.log):
        result.deletions.append(options.log)
    return result


def command_add(book, options):
    if options.update:
        item = book.item(options.sku)
        item.name = options.name
    elif options.sku in book.items:
        raise StockError(f"there is already an item {options.sku}")
    else:
        item = book.items[options.sku] = Item(options.name)

    if options.unit is not None:
        item.unit = options.unit
    if options.min is not None:
        item.minimum = options.min
    if options.price is not None:
        item.price = options.price
    if options.tag is not None:
        item.tags = sorted(set(options.tag))
    return Result([f"{'updated' if options.update else 'added'} {options.sku}"], save_book=True)


def command_remove(book, options):
    item = book.item(options.sku)
    if item.places and not options.force:
        raise StockError(f"there is still stock of {options.sku}")
    for place in sorted(item.places):
        book.set_quantity("remove", options.sku, place, 0)
    del book.items[options.sku]
    return Result([f"removed {options.sku}"], save_book=True)


# --- Commands: movements ---------------------------------------------------

def command_movement(book, options):
    low_before = book.low_items()
    movement = Movement(options.command, options.sku, options.quantity, options.place,
                        options.target, options.note)
    output = book.carry_out(movement)
    return Result(output + book.newly_low_lines(low_before), save_book=True)


def parse_movement(line):
    """Read a line of an apply file; raise ValueError if it has a wrong form."""
    def parse_place(word):
        return None if word == DEFAULT_PLACE_WORD else parse_word(word)

    words = [word for word in line.split(" ") if word]
    kind = words[0]
    if kind not in MOVEMENT_KINDS:
        raise ValueError(f"unknown movement: {kind!r}")
    needed = 5 if kind == "move" else 4
    if len(words) < needed:
        raise ValueError("too few words")
    return Movement(kind, parse_sku(words[1]), parse_quantity(kind, words[2]),
                    place=parse_place(words[3]),
                    target=parse_place(words[4]) if kind == "move" else None,
                    note=parse_text(" ".join(words[needed:])))


def read_movement_lines(path):
    """Return (line number, text) for the lines that are not empty or comments."""
    text = sys.stdin.read() if path == STDIN else read_text(path)
    stripped = [line.strip(" ") for line in text.split("\n")]
    return [(number, line) for number, line in enumerate(stripped, 1)
            if line and not line.startswith("#")]


def command_apply(book, options):
    low_before = book.low_items()
    applied = 0
    rejected = []
    for path in options.files:
        for number, line in read_movement_lines(path):
            try:
                book.carry_out(parse_movement(line))
                applied += 1
            except (ValueError, StockError) as error:
                if not options.keep_going:
                    raise StockError(f"{path}:{number}: {error}") from error
                rejected.append(f"{path}:{number}: {line}\n")
    result = Result([f"applied {applied}, rejected {len(rejected)}"], save_book=applied > 0)
    result.output += book.newly_low_lines(low_before)
    if options.rejects is not None:
        result.files[options.rejects] = "".join(rejected)
    return result


# --- Commands: reports -----------------------------------------------------

@dataclass
class Row:
    """An item as list shows it."""
    sku: str
    name: str
    quantity: int
    unit: str
    value: int  # in cents


def command_list(book, options):
    rows = []
    for sku, item in book.items.items():
        if not set(options.tag or []) <= set(item.tags):
            continue
        if options.low and not item.is_low:
            continue
        if options.at is not None and options.at not in item.places:
            continue
        quantity = item.quantity if options.at is None else item.places[options.at]
        rows.append(Row(sku, item.name, quantity, item.unit, quantity * item.price))
    rows.sort(key=lambda row: (getattr(row, options.sort), row.sku), reverse=options.reverse)

    if options.format == "json":
        data = [{"sku": row.sku, "name": row.name, "quantity": row.quantity,
                 "unit": row.unit, "value": format_cents(row.value)} for row in rows]
        return Result(to_json(data).rstrip("\n").split("\n"))
    lines = [f"{row.sku}  {row.name}  {row.quantity} {row.unit}  {format_cents(row.value)}"
             for row in rows]
    total = format_cents(sum(row.value for row in rows))
    return Result(lines + [f"items {len(rows)}, value {total}"])


def command_log(_book, options):
    text = read_text(options.log) if os.path.exists(options.log) else ""
    lines = []
    for line in text.split("\n"):
        if not line:
            continue
        _number, kind, sku = line.split("\t")[:3]
        if options.sku in (None, sku) and (not options.kind or kind in options.kind):
            lines.append(line)
    if options.last is not None:
        lines = lines[max(len(lines) - options.last, 0):]
    return Result(lines)


def csv_line(fields):
    quoted = ['"' + text.replace('"', '""') + '"' if "," in text or '"' in text else text
              for text in fields]
    return ",".join(quoted) + "\n"


def export_files(book):
    """Return the files of export as a dictionary from name to text."""
    files = {}
    orders = []
    for sku, item in sorted(book.items.items()):
        for place, quantity in item.places.items():
            name = place + ".csv"
            files.setdefault(name, csv_line(["sku", "name", "quantity", "unit"]))
            files[name] += csv_line([sku, item.name, str(quantity), item.unit])
        if item.is_low:
            orders.append(f"{sku} {item.minimum - item.quantity} {item.unit}\n")
    if orders:
        files[ORDERS_NAME] = "".join(orders)
    return files


def command_export(book, options):
    folder = options.folder
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise StockError(f"{folder} is not a folder")
    files = export_files(book)
    old_names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    result = Result()
    for name in old_names:
        path = os.path.join(folder, name)
        is_ours = name.endswith(".csv") or name == ORDERS_NAME
        if is_ours and name not in files and os.path.isfile(path):
            result.deletions.append(path)
            result.output.append(f"deleted {path}")
    for name in sorted(files):
        path = os.path.join(folder, name)
        result.files[path] = files[name]
        result.output.append(f"wrote {path}")
    return result


# --- Command line ----------------------------------------------------------

def argument(parse):
    """Make a parse function report its ValueError as a usage error."""
    def convert(text):
        try:
            return parse(text)
        except ValueError as error:
            raise argparse.ArgumentTypeError(str(error)) from error
    return convert


SKU = argument(parse_sku)
WORD = argument(parse_word)
TEXT = argument(parse_text)
NUMBER = argument(parse_number)
PRICE = argument(parse_cents)


def add_movement_parsers(add_command):
    for kind in MOVEMENT_KINDS:
        command = add_command(kind, command_movement)
        command.add_argument("sku", type=SKU, metavar="SKU")
        command.add_argument("quantity", metavar="QTY",
                             type=argument(lambda text, kind=kind: parse_quantity(kind, text)))
        if kind == "move":
            command.add_argument("place", type=WORD, metavar="FROM")
            command.add_argument("target", type=WORD, metavar="TO")
        else:
            command.add_argument("--at", dest="place", type=WORD, metavar="PLACE")
            command.set_defaults(target=None)
        command.add_argument("--note", type=TEXT, default="", metavar="TEXT")


def build_parser():
    parser = argparse.ArgumentParser(prog="stock", add_help=False, allow_abbrev=False)
    parser.add_argument("--store", default="stock.json", metavar="FILE")
    parser.add_argument("--log", default="stock.log", metavar="FILE")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add_command(name, function):
        command = commands.add_parser(name, add_help=False, allow_abbrev=False)
        command.set_defaults(function=function)
        return command

    init = add_command("init", command_init)
    init.add_argument("--place", type=WORD, default="main", metavar="PLACE")
    init.add_argument("--force", action="store_true")

    add = add_command("add", command_add)
    add.add_argument("sku", type=SKU, metavar="SKU")
    add.add_argument("name", type=TEXT, metavar="NAME")
    add.add_argument("--unit", type=WORD, metavar="UNIT")
    add.add_argument("--min", type=NUMBER, metavar="N")
    add.add_argument("--price", type=PRICE, metavar="PRICE")
    add.add_argument("--tag", type=WORD, action="append", metavar="TAG")
    add.add_argument("--update", action="store_true")

    remove = add_command("remove", command_remove)
    remove.add_argument("sku", type=SKU, metavar="SKU")
    remove.add_argument("--force", action="store_true")

    add_movement_parsers(add_command)

    apply = add_command("apply", command_apply)
    apply.add_argument("files", nargs="+", metavar="FILE")
    apply.add_argument("--keep-going", action="store_true")
    apply.add_argument("--rejects", metavar="FILE")

    show = add_command("list", command_list)
    show.add_argument("--tag", type=WORD, action="append", metavar="TAG")
    show.add_argument("--at", type=WORD, metavar="PLACE")
    show.add_argument("--low", action="store_true")
    show.add_argument("--sort", choices=("sku", "name", "quantity", "value"), default="sku")
    show.add_argument("--reverse", action="store_true")
    show.add_argument("--format", choices=("text", "json"), default="text")

    log = add_command("log", command_log)
    log.add_argument("--sku", type=SKU, metavar="SKU")
    log.add_argument("--kind", choices=LOG_KINDS, action="append")
    log.add_argument("--last", type=NUMBER, metavar="N")

    export = add_command("export", command_export)
    export.add_argument("folder", metavar="FOLDER")
    return parser


def parse_arguments(arguments):
    parser = build_parser()
    options = parser.parse_args(arguments)
    if options.command == "apply":
        if options.rejects is not None and not options.keep_going:
            parser.error("--rejects needs --keep-going")
        if options.files.count(STDIN) > 1:
            parser.error("stdin can be read only once")
    return options


def run(options):
    """Carry out the command and return the lines to print."""
    book = None if options.command == "init" else read_book(options.store)
    result = options.function(book, options)

    log_lines = book.new_log_lines if book else []
    if result.save_book:
        result.files[options.store] = book.to_json()
    for path in [*result.files, *([options.log] if log_lines else [])]:
        check_writable(path)

    if log_lines:
        write_text(options.log, "".join(line + "\n" for line in log_lines), mode="a")
    for path, text in result.files.items():
        write_text(path, text)
    for path in result.deletions:
        os.remove(path)
    return result.output


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    options = parse_arguments(sys.argv[1:])
    try:
        output = run(options)
    except (StockError, OSError) as error:
        print(f"stock: {error}", file=sys.stderr)
        return EXIT_FAILED
    for line in output:
        print(line)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
