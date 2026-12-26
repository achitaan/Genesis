#!/usr/bin/env python3
"""stock - a small stock book.

A StockBook holds the store in memory and collects the log lines of all
changes; it knows nothing about files or the command line. Each command
checks its arguments, works on the book, and saves store and log only when
everything has succeeded.
"""

import json
import os
import re
import sys
from dataclasses import dataclass, field

EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 2

DEFAULT_STORE = "stock.json"
DEFAULT_LOG = "stock.log"
DEFAULT_PLACE = "main"
DEFAULT_PLACE_WORD = "-"  # stands for the default place in files of apply
STDIN = "-"
ORDERS_FILE = "orders.txt"

LOG_KINDS = ("receive", "issue", "move", "count", "remove")


class UsageError(Exception):
    """The command line is wrong."""


class StockError(Exception):
    """The command cannot be carried out; nothing has been changed."""


# === Values ===
# Each parser returns the value of a text or raises ValueError.

def text_parser(description, pattern):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise ValueError(f"{text!r} is not {description}")
        return text
    return parse


parse_sku = text_parser("a SKU", "[A-Z0-9][A-Z0-9-]*")
parse_word = text_parser("a place, unit or tag", "[a-z][a-z0-9_-]*")
parse_text = text_parser("a text without tabs and line breaks", r"[^\t\n\r]*")
parse_digits = text_parser("a whole number", "[0-9]+")
parse_price_text = text_parser("a price", r"[0-9]+(\.[0-9]{1,2})?")


def parse_number(text):
    return int(parse_digits(text))


def parse_positive(text):
    number = parse_number(text)
    if number == 0:
        raise ValueError("the quantity must not be 0")
    return number


def parse_price(text):
    """Return a price in hundredths."""
    whole, _, hundredths = parse_price_text(text).partition(".")
    return int(whole) * 100 + int(hundredths.ljust(2, "0"))


def parse_path(text):
    return text


def choice_parser(*choices):
    def parse(text):
        if text not in choices:
            raise ValueError(f"{text!r} is not one of {', '.join(choices)}")
        return text
    return parse


def format_money(hundredths):
    return f"{hundredths // 100}.{hundredths % 100:02}"


# === Stock book ===

@dataclass
class Item:
    name: str
    unit: str = "pcs"
    minimum: int = 0
    price: int = 0  # in hundredths
    tags: list = field(default_factory=list)
    places: dict = field(default_factory=dict)  # place -> quantity above 0

    @property
    def quantity(self):
        return sum(self.places.values())

    @property
    def is_low(self):
        return self.quantity < self.minimum

    def quantity_at(self, place):
        return self.places.get(place, 0)

    def set_quantity(self, place, quantity):
        if quantity:
            self.places[place] = quantity
        else:
            self.places.pop(place, None)

    @classmethod
    def from_json(cls, data):
        return cls(name=data["name"], unit=data["unit"], minimum=data["min"],
                   price=parse_price(data["price"]), tags=data["tags"], places=data["places"])

    def to_json(self):
        return {
            "name": self.name,
            "unit": self.unit,
            "min": self.minimum,
            "price": format_money(self.price),
            "tags": sorted(self.tags),
            "places": dict(sorted(self.places.items())),
        }


@dataclass
class Movement:
    """What receive, issue, count or move do; a place None is the default place."""
    kind: str
    sku: str
    quantity: int
    place: str = None
    to_place: str = None  # only for move
    note: str = ""


@dataclass
class Change:
    """A new quantity of an item in one place."""
    sku: str
    place: str
    before: int
    after: int

    def describe(self):
        return f"{self.sku} {self.place}: {self.before} -> {self.after}"


@dataclass
class StockBook:
    place: str = DEFAULT_PLACE
    next_number: int = 1
    items: dict = field(default_factory=dict)  # SKU -> Item
    new_log_lines: list = field(default_factory=list)

    @classmethod
    def from_json(cls, data):
        items = {sku: Item.from_json(item) for sku, item in data["items"].items()}
        return cls(place=data["place"], next_number=data["next"], items=items)

    def to_json(self):
        return {
            "place": self.place,
            "next": self.next_number,
            "items": {sku: item.to_json() for sku, item in sorted(self.items.items())},
        }

    def item(self, sku):
        if sku not in self.items:
            raise StockError(f"there is no item {sku}")
        return self.items[sku]

    def low_skus(self):
        return sorted(sku for sku, item in self.items.items() if item.is_low)

    def remove(self, sku, force):
        item = self.item(sku)
        if item.places and not force:
            raise StockError(f"{sku} is in stock")
        self._make_changes("remove", "", [
            Change(sku, place, quantity, 0) for place, quantity in sorted(item.places.items())])
        del self.items[sku]

    def carry_out(self, movement):
        """Make a movement completely, or raise StockError and change nothing."""
        changes = self._plan_changes(movement)
        self._make_changes(movement.kind, movement.note, changes)
        return changes

    def _plan_changes(self, movement):
        item = self.item(movement.sku)
        place = movement.place or self.place
        quantity = movement.quantity
        before = item.quantity_at(place)
        if movement.kind in ("issue", "move") and before < quantity:
            raise StockError(f"there are only {before} of {movement.sku} in {place}")

        if movement.kind == "receive":
            return [Change(movement.sku, place, before, before + quantity)]
        if movement.kind == "count":
            return [Change(movement.sku, place, before, quantity)]
        taken = Change(movement.sku, place, before, before - quantity)
        if movement.kind == "issue":
            return [taken]

        to_place = movement.to_place or self.place
        if to_place == place:
            raise StockError(f"cannot move from {place} to the same place")
        to_before = item.quantity_at(to_place)
        return [taken, Change(movement.sku, to_place, to_before, to_before + quantity)]

    def _make_changes(self, kind, note, changes):
        for change in changes:
            self.items[change.sku].set_quantity(change.place, change.after)
            difference = change.after - change.before
            self.new_log_lines.append("\t".join([
                str(self.next_number), kind, change.sku, change.place,
                f"{difference:+}", str(change.after), note]))
            self.next_number += 1


def describe_new_lows(book, low_before):
    """Return a line for each item that is low now and is not in low_before."""
    return [f"low {sku}: {book.items[sku].quantity} of {book.items[sku].minimum}"
            for sku in book.low_skus() if sku not in low_before]


# === Files ===

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        return file.read()


def write_text(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.write(text)


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def split_lines(text):
    """Split at line feeds only; the last line may lack its line feed."""
    lines = text.split("\n")
    return lines if lines[-1] else lines[:-1]


def format_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False)


@dataclass
class Files:
    """The places of the store and the log."""
    store: str
    log: str

    def load_book(self):
        if not os.path.isfile(self.store):
            raise StockError(f"there is no store {self.store}")
        return StockBook.from_json(json.loads(read_text(self.store), strict=False))

    def save_book(self, book):
        write_text(self.store, format_json(book.to_json()) + "\n")
        if book.new_log_lines:
            write_text(self.log, join_lines(book.new_log_lines), mode="a")

    def read_log(self):
        return split_lines(read_text(self.log)) if os.path.exists(self.log) else []

    def delete_log(self):
        if os.path.exists(self.log):
            os.remove(self.log)


# === Command line ===

@dataclass
class Option:
    parse: object = None  # None: a flag without a value
    repeatable: bool = False


@dataclass
class Command:
    function: object  # called with Files, the arguments and the options
    parsers: list = field(default_factory=list)  # one for each argument
    options: dict = field(default_factory=dict)
    more_arguments: bool = False  # the last argument may be repeated


GLOBAL_OPTIONS = {"--store": Option(parse_path), "--log": Option(parse_path)}


def is_option(arg):
    return arg.startswith("-") and arg != STDIN


def no_values(options):
    """Return the values of options that are not given."""
    return {name: [] if option.repeatable else None if option.parse else False
            for name, option in options.items()}


def read_option(args, index, options, values):
    """Put the option at args[index] into values; return the index behind it."""
    name = args[index]
    option = options.get(name)
    if option is None:
        raise UsageError(f"unknown option {name}")
    if option.parse is None:
        values[name] = True
        return index + 1
    if index + 1 == len(args) or args[index + 1].startswith("-"):
        raise UsageError(f"{name} needs a value")
    value = parse_or_usage_error(option.parse, args[index + 1])
    if option.repeatable:
        values[name].append(value)
    else:
        values[name] = value
    return index + 2


def parse_or_usage_error(parse, text):
    try:
        return parse(text)
    except ValueError as error:
        raise UsageError(str(error)) from error


def read_command_line(command, args):
    """Return the parsed arguments, which must stand together, and the options."""
    values = no_values(command.options)
    arguments = []
    arguments_end = None
    index = 0
    while index < len(args):
        if is_option(args[index]):
            index = read_option(args, index, command.options, values)
            continue
        if arguments and index != arguments_end:
            raise UsageError(f"superfluous argument {args[index]}")
        arguments.append(args[index])
        index += 1
        arguments_end = index

    parsers = list(command.parsers)
    if len(arguments) < len(parsers):
        raise UsageError("missing argument")
    if len(arguments) > len(parsers):
        if not command.more_arguments:
            raise UsageError(f"superfluous argument {arguments[len(parsers)]}")
        parsers += parsers[-1:] * (len(arguments) - len(parsers))
    return [parse_or_usage_error(parse, text)
            for parse, text in zip(parsers, arguments)], values


# === Commands that change the store ===

def init_command(files, _arguments, options):
    if os.path.exists(files.store) and not options["--force"]:
        raise StockError(f"{files.store} exists")
    files.save_book(StockBook(place=options["--place"] or DEFAULT_PLACE))
    files.delete_log()
    print(f"created {files.store}")


def add_command(files, arguments, options):
    sku, name = arguments
    book = files.load_book()
    if options["--update"]:
        item = book.item(sku)
        item.name = name
    elif sku in book.items:
        raise StockError(f"there is already an item {sku}")
    else:
        item = book.items[sku] = Item(name)

    if options["--unit"] is not None:
        item.unit = options["--unit"]
    if options["--min"] is not None:
        item.minimum = options["--min"]
    if options["--price"] is not None:
        item.price = options["--price"]
    if options["--tag"]:
        item.tags = sorted(set(options["--tag"]))
    files.save_book(book)
    print(f"{'updated' if options['--update'] else 'added'} {sku}")


def remove_command(files, arguments, options):
    sku, = arguments
    book = files.load_book()
    book.remove(sku, force=options["--force"])
    files.save_book(book)
    print(f"removed {sku}")


def movement_command(kind):
    """Return the function of the command receive, issue, count or move."""
    def command(files, arguments, options):
        sku, quantity, *places = arguments
        places = places or [options["--at"]]
        movement = Movement(kind, sku, quantity, *places, note=options["--note"] or "")
        book = files.load_book()
        low_before = set(book.low_skus())
        changes = book.carry_out(movement)
        files.save_book(book)
        for change in changes:
            print(change.describe())
        for line in describe_new_lows(book, low_before):
            print(line)
    return command


def apply_command(files, arguments, options):
    if arguments.count(STDIN) > 1:
        raise UsageError("stdin can be given only once")
    if options["--rejects"] is not None and not options["--keep-going"]:
        raise UsageError("--rejects needs --keep-going")
    book = files.load_book()
    texts = [read_movement_file(path) for path in arguments]
    low_before = set(book.low_skus())
    applied = 0
    rejects = []
    for path, text in zip(arguments, texts):
        for number, raw_line in enumerate(split_lines(text), 1):
            line = raw_line.strip(" ")
            if not line or line.startswith("#"):
                continue
            try:
                book.carry_out(parse_movement(line))
                applied += 1
            except (ValueError, StockError) as error:
                if not options["--keep-going"]:
                    raise StockError(f"{path}:{number}: {error}") from error
                rejects.append(f"{path}:{number}: {line}")

    if options["--rejects"] is not None:
        write_text(options["--rejects"], join_lines(rejects))
    files.save_book(book)
    print(f"applied {applied}, rejected {len(rejects)}")
    for line in describe_new_lows(book, low_before):
        print(line)


def read_movement_file(path):
    if path == STDIN:
        return sys.stdin.buffer.read().decode("utf-8", errors="surrogateescape")
    return read_text(path)


def parse_movement(line):
    """Parse a line of a file of apply; raise ValueError if it is wrong."""
    kind, *words = [word for word in line.split(" ") if word]
    if kind not in QUANTITY_PARSERS:
        raise ValueError(f"unknown movement {kind}")
    place_count = 2 if kind == "move" else 1
    if len(words) < 2 + place_count:
        raise ValueError(f"{kind} needs more words")
    sku, quantity, *rest = words
    places = [None if word == DEFAULT_PLACE_WORD else parse_word(word)
              for word in rest[:place_count]]
    note = parse_text(" ".join(rest[place_count:]))
    return Movement(kind, parse_sku(sku), QUANTITY_PARSERS[kind](quantity), *places, note=note)


# === Commands that show the store ===

@dataclass
class ListedItem:
    sku: str
    item: Item
    quantity: int

    @property
    def value(self):
        return self.quantity * self.item.price


LIST_SORT_KEYS = {
    "sku": lambda listed: listed.sku,
    "name": lambda listed: listed.item.name,
    "quantity": lambda listed: listed.quantity,
    "value": lambda listed: listed.value,
}


def list_command(files, _arguments, options):
    book = files.load_book()
    listed_items = select_items(book, options["--tag"], options["--at"], options["--low"])
    listed_items.sort(key=LIST_SORT_KEYS[options["--sort"] or "sku"])
    if options["--reverse"]:
        listed_items.reverse()
    if options["--format"] == "json":
        print(format_json([listed_to_json(listed) for listed in listed_items]))
        return
    for listed in listed_items:
        print(f"{listed.sku}  {listed.item.name}  {listed.quantity} {listed.item.unit}"
              f"  {format_money(listed.value)}")
    total = sum(listed.value for listed in listed_items)
    print(f"items {len(listed_items)}, value {format_money(total)}")


def select_items(book, tags, place, only_low):
    """Return the items that fit all conditions, sorted by SKU."""
    selected = []
    for sku, item in sorted(book.items.items()):
        if (not set(tags) <= set(item.tags)
                or place is not None and place not in item.places
                or only_low and not item.is_low):
            continue
        quantity = item.quantity if place is None else item.quantity_at(place)
        selected.append(ListedItem(sku, item, quantity))
    return selected


def listed_to_json(listed):
    return {
        "sku": listed.sku,
        "name": listed.item.name,
        "quantity": listed.quantity,
        "unit": listed.item.unit,
        "value": format_money(listed.value),
    }


def log_command(files, _arguments, options):
    files.load_book()  # only to report a missing store
    lines = [line for line in files.read_log()
             if log_line_fits(line, options["--sku"], options["--kind"])]
    if options["--last"] is not None:
        lines = lines[max(len(lines) - options["--last"], 0):]
    sys.stdout.write(join_lines(lines))


def log_line_fits(line, sku, kinds):
    _, line_kind, line_sku, *_ = line.split("\t")
    return (sku is None or line_sku == sku) and (not kinds or line_kind in kinds)


def export_command(files, arguments, _options):
    folder, = arguments
    book = files.load_book()
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise StockError(f"{folder} is a file")
    contents = export_contents(book)
    outdated = [name for name in find_exported_files(folder) if name not in contents]
    for name, text in contents.items():
        write_text(f"{folder}/{name}", text)
    for name in outdated:
        os.remove(f"{folder}/{name}")
        print(f"deleted {folder}/{name}")
    for name in contents:
        print(f"wrote {folder}/{name}")


def export_contents(book):
    """Return the texts of the files that export writes, by name, sorted."""
    rows_by_place = {}
    orders = []
    for sku, item in sorted(book.items.items()):
        for place, quantity in item.places.items():
            row = [sku, item.name, str(quantity), item.unit]
            rows_by_place.setdefault(place, []).append(row)
        if item.is_low:
            orders.append(f"{sku} {item.minimum - item.quantity} {item.unit}")
    contents = {f"{place}.csv": format_csv([["sku", "name", "quantity", "unit"], *rows])
                for place, rows in rows_by_place.items()}
    if orders:
        contents[ORDERS_FILE] = join_lines(orders)
    return dict(sorted(contents.items()))


def format_csv(rows):
    return join_lines(",".join(map(quote_csv, row)) for row in rows)


def quote_csv(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def find_exported_files(folder):
    """Return the names of the files in folder that an export may have written."""
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder)
                  if (name.endswith(".csv") or name == ORDERS_FILE)
                  and os.path.isfile(f"{folder}/{name}"))


# === Table of commands ===

QUANTITY_PARSERS = {
    "receive": parse_positive,
    "issue": parse_positive,
    "count": parse_number,
    "move": parse_positive,
}


def one_place_command(kind):
    return Command(movement_command(kind), [parse_sku, QUANTITY_PARSERS[kind]],
                   {"--at": Option(parse_word), "--note": Option(parse_text)})


COMMANDS = {
    "init": Command(init_command, [], {
        "--place": Option(parse_word),
        "--force": Option(),
    }),
    "add": Command(add_command, [parse_sku, parse_text], {
        "--unit": Option(parse_word),
        "--min": Option(parse_number),
        "--price": Option(parse_price),
        "--tag": Option(parse_word, repeatable=True),
        "--update": Option(),
    }),
    "remove": Command(remove_command, [parse_sku], {"--force": Option()}),
    "receive": one_place_command("receive"),
    "issue": one_place_command("issue"),
    "count": one_place_command("count"),
    "move": Command(movement_command("move"),
                    [parse_sku, QUANTITY_PARSERS["move"], parse_word, parse_word],
                    {"--note": Option(parse_text)}),
    "apply": Command(apply_command, [parse_path], {
        "--keep-going": Option(),
        "--rejects": Option(parse_path),
    }, more_arguments=True),
    "list": Command(list_command, [], {
        "--tag": Option(parse_word, repeatable=True),
        "--at": Option(parse_word),
        "--low": Option(),
        "--sort": Option(choice_parser(*LIST_SORT_KEYS)),
        "--reverse": Option(),
        "--format": Option(choice_parser("text", "json")),
    }),
    "log": Command(log_command, [], {
        "--sku": Option(parse_sku),
        "--kind": Option(choice_parser(*LOG_KINDS), repeatable=True),
        "--last": Option(parse_number),
    }),
    "export": Command(export_command, [parse_path]),
}


def dispatch(args):
    values = no_values(GLOBAL_OPTIONS)
    index = 0
    while index < len(args) and is_option(args[index]):
        index = read_option(args, index, GLOBAL_OPTIONS, values)
    if index == len(args):
        raise UsageError("no command given")
    command = COMMANDS.get(args[index])
    if command is None:
        raise UsageError(f"unknown command {args[index]}")
    arguments, options = read_command_line(command, args[index + 1:])
    files = Files(store=values["--store"] or DEFAULT_STORE, log=values["--log"] or DEFAULT_LOG)
    command.function(files, arguments, options)


def main(args):
    # Texts may be any bytes, and numbers may have any length.
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)
    try:
        dispatch(args)
    except UsageError as error:
        print(f"stock: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (StockError, OSError) as error:
        print(f"stock: {error}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
