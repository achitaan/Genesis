#!/usr/bin/env python3
"""stock - a small stock book kept in a JSON file with a log of changes."""

import os
import re
import sys

SKU_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9-]*")
WORD_PATTERN = re.compile(r"[a-z][a-z0-9_-]*")
NUMBER_PATTERN = re.compile(r"[0-9]+")
PRICE_PATTERN = re.compile(r"[0-9]+(\.[0-9][0-9]?)?")

MOVEMENTS = ("receive", "issue", "count", "move")
LOG_KINDS = ("receive", "issue", "move", "count", "remove")
SORT_KEYS = ("sku", "name", "quantity", "value")
FORMATS = ("text", "json")


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class StockError(Exception):
    """The command cannot be carried out (exit status 1)."""


# ---------------------------------------------------------------------------
# Checking the words of commands

def is_text(value):
    return "\t" not in value and "\n" not in value and "\r" not in value


def check_sku(value):
    if SKU_PATTERN.fullmatch(value) is None:
        raise UsageError("bad SKU: " + value)
    return value


def check_word(value):
    """A PLACE, UNIT or TAG."""
    if WORD_PATTERN.fullmatch(value) is None:
        raise UsageError("bad place, unit or tag: " + value)
    return value


def check_number(value):
    if NUMBER_PATTERN.fullmatch(value) is None:
        raise UsageError("not a whole number: " + value)
    return int(value)


def check_quantity(value, command):
    quantity = check_number(value)
    if quantity == 0 and command != "count":
        raise UsageError("QTY must not be 0")
    return quantity


def check_price(value):
    """Return the price in cents."""
    if PRICE_PATTERN.fullmatch(value) is None:
        raise UsageError("bad price: " + value)
    whole, dot, fraction = value.partition(".")
    return int(whole) * 100 + int((fraction + "00")[:2])


def check_text(value):
    if not is_text(value):
        raise UsageError("tabs and line breaks are not allowed")
    return value


def format_money(cents):
    return str(cents // 100) + "." + str(cents % 100).zfill(2)


# ---------------------------------------------------------------------------
# Command line

class Syntax:
    """What one command accepts."""

    def __init__(self, least, most, options, flags):
        self.least = least
        self.most = most      # None: no limit
        self.options = options
        self.flags = flags


COMMANDS = {
    "init": Syntax(0, 0, ("--place",), ("--force",)),
    "add": Syntax(2, 2, ("--unit", "--min", "--price", "--tag"),
                  ("--update",)),
    "remove": Syntax(1, 1, (), ("--force",)),
    "receive": Syntax(2, 2, ("--at", "--note"), ()),
    "issue": Syntax(2, 2, ("--at", "--note"), ()),
    "count": Syntax(2, 2, ("--at", "--note"), ()),
    "move": Syntax(4, 4, ("--note",), ()),
    "apply": Syntax(1, None, ("--rejects",), ("--keep-going",)),
    "list": Syntax(0, 0, ("--tag", "--at", "--sort", "--format"),
                   ("--low", "--reverse")),
    "log": Syntax(0, 0, ("--sku", "--kind", "--last"), ()),
    "export": Syntax(1, 1, (), ()),
}


class Options:
    def __init__(self):
        self.store_file = "stock.json"
        self.log_file = "stock.log"
        self.command = ""
        self.arguments = []
        self.flags = set()
        self.place = "main"
        self.unit = None
        self.minimum = None
        self.price = None
        self.tags = []
        self.at = None
        self.note = ""
        self.rejects = None
        self.sort = "sku"
        self.format = "text"
        self.sku = None
        self.kinds = []
        self.last = None

    def set_value(self, name, value):
        if name == "--place":
            self.place = check_word(value)
        elif name == "--unit":
            self.unit = check_word(value)
        elif name == "--min":
            self.minimum = check_number(value)
        elif name == "--price":
            self.price = check_price(value)
        elif name == "--tag":
            self.tags.append(check_word(value))
        elif name == "--at":
            self.at = check_word(value)
        elif name == "--note":
            self.note = check_text(value)
        elif name == "--rejects":
            self.rejects = value
        elif name == "--sort":
            if value not in SORT_KEYS:
                raise UsageError("unknown key: " + value)
            self.sort = value
        elif name == "--format":
            if value not in FORMATS:
                raise UsageError("unknown format: " + value)
            self.format = value
        elif name == "--sku":
            self.sku = check_sku(value)
        elif name == "--kind":
            if value not in LOG_KINDS:
                raise UsageError("unknown kind: " + value)
            self.kinds.append(value)
        else:
            self.last = check_number(value)


def option_value(args, index):
    if index + 1 >= len(args) or args[index + 1].startswith("-"):
        raise UsageError("missing value for " + args[index])
    return args[index + 1]


def parse_command_line(args):
    options = Options()
    index = 0
    while index < len(args) and args[index].startswith("-"):
        if args[index] == "--store":
            options.store_file = option_value(args, index)
        elif args[index] == "--log":
            options.log_file = option_value(args, index)
        else:
            raise UsageError("unknown option " + args[index])
        index += 2
    if index >= len(args):
        raise UsageError("no command")
    options.command = args[index]
    if options.command not in COMMANDS:
        raise UsageError("unknown command " + options.command)
    syntax = COMMANDS[options.command]
    index += 1
    while index < len(args):
        name = args[index]
        if name in syntax.options:
            options.set_value(name, option_value(args, index))
            index += 2
            continue
        if name in syntax.flags:
            options.flags.add(name)
        elif name.startswith("-") and not (name == "-" and
                                           options.command == "apply"):
            raise UsageError("unknown option " + name)
        else:
            options.arguments.append(name)
        index += 1
    check_arguments(options, syntax)
    return options


def check_arguments(options, syntax):
    arguments = options.arguments
    if len(arguments) < syntax.least:
        raise UsageError("missing argument")
    if syntax.most is not None and len(arguments) > syntax.most:
        raise UsageError("too many arguments")
    command = options.command
    if command in ("add", "remove") or command in MOVEMENTS:
        check_sku(arguments[0])
    if command == "add":
        check_text(arguments[1])
    if command in MOVEMENTS:
        check_quantity(arguments[1], command)
    if command == "move":
        check_word(arguments[2])
        check_word(arguments[3])
    if command == "apply":
        if arguments.count("-") > 1:
            raise UsageError("- given twice")
        if options.rejects is not None and "--keep-going" not in options.flags:
            raise UsageError("--rejects needs --keep-going")


# ---------------------------------------------------------------------------
# Files

def check_writable(path):
    """Fail early if path cannot become a file."""
    if os.path.isdir(path):
        raise StockError(path + " is a folder")
    parent = os.path.dirname(path)
    while parent:
        if os.path.isfile(parent):
            raise StockError(parent + " is not a folder")
        parent = os.path.dirname(parent)


def write_file(path, mode, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="") as handle:
        handle.write(text)


def csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def json_block(opening, closing, members, depth):
    """An object or a list whose members are already laid out."""
    if not members:
        return opening + closing
    indent = "  " * (depth + 1)
    body = ",\n".join([indent + member for member in members])
    return opening + "\n" + body + "\n" + "  " * depth + closing


# ---------------------------------------------------------------------------
# The store

class Item:
    def __init__(self, name):
        self.name = name
        self.unit = "pcs"
        self.minimum = 0
        self.price = 0      # in cents
        self.tags = []
        self.places = {}    # place -> quantity above 0

    def quantity(self):
        return sum(self.places.values())

    def is_low(self):
        return self.quantity() < self.minimum

    def stock_at(self, place):
        return self.places.get(place, 0)

    def set_stock(self, place, quantity):
        if quantity > 0:
            self.places[place] = quantity
        elif place in self.places:
            del self.places[place]

    def to_json(self):
        tags = [json_string(tag) for tag in self.tags]
        places = [json_string(place) + ": " + str(self.places[place])
                  for place in sorted(self.places)]
        members = [
            '"name": ' + json_string(self.name),
            '"unit": ' + json_string(self.unit),
            '"min": ' + str(self.minimum),
            '"price": ' + json_string(format_money(self.price)),
            '"tags": ' + json_block("[", "]", tags, 3),
            '"places": ' + json_block("{", "}", places, 3),
        ]
        return json_block("{", "}", members, 2)


class Store:
    """The items, and the log lines that are not written yet."""

    def __init__(self, place):
        self.place = place
        self.next = 1
        self.items = {}
        self.new_lines = []

    def item(self, sku):
        if sku not in self.items:
            raise StockError("no item " + sku)
        return self.items[sku]

    def log(self, kind, sku, place, difference, quantity, note):
        sign = "+" if difference >= 0 else "-"
        fields = [str(self.next), kind, sku, place,
                  sign + str(abs(difference)), str(quantity), note]
        self.new_lines.append("\t".join(fields) + "\n")
        self.next += 1

    def change(self, kind, sku, place, quantity, note):
        """Set the stock of an item in a place; return the printed line."""
        item = self.item(sku)
        before = item.stock_at(place)
        item.set_stock(place, quantity)
        self.log(kind, sku, place, quantity - before, quantity, note)
        return (sku + " " + place + ": " + str(before) +
                " -> " + str(quantity))

    def require(self, sku, place, quantity):
        have = self.item(sku).stock_at(place)
        if have < quantity:
            raise StockError("only " + str(have) + " of " + sku +
                             " in " + place)
        return have

    def book(self, kind, sku, quantity, places, note):
        """Carry out receive, issue, count or move; return printed lines.

        Everything is checked before anything is changed.
        """
        place = places[0]
        have = self.item(sku).stock_at(place)
        if kind == "receive":
            return [self.change(kind, sku, place, have + quantity, note)]
        if kind == "count":
            return [self.change(kind, sku, place, quantity, note)]
        if kind == "issue":
            have = self.require(sku, place, quantity)
            return [self.change(kind, sku, place, have - quantity, note)]
        target = places[1]
        if place == target:
            raise StockError("FROM and TO are the same")
        have = self.require(sku, place, quantity)
        first = self.change(kind, sku, place, have - quantity, note)
        there = self.item(sku).stock_at(target)
        return [first,
                self.change(kind, sku, target, there + quantity, note)]

    def low_skus(self):
        return [sku for sku in sorted(self.items) if self.items[sku].is_low()]

    def low_line(self, sku):
        item = self.items[sku]
        return ("low " + sku + ": " + str(item.quantity()) +
                " of " + str(item.minimum))

    def to_json(self):
        items = [json_string(sku) + ": " + self.items[sku].to_json()
                 for sku in sorted(self.items)]
        members = [
            '"place": ' + json_string(self.place),
            '"next": ' + str(self.next),
            '"items": ' + json_block("{", "}", items, 1),
        ]
        return json_block("{", "}", members, 0) + "\n"


def unquote(text):
    """The contents of a JSON string that uses only \\" and \\\\."""
    result = ""
    index = 1
    while index < len(text) - 1:
        if text[index] == "\\":
            index += 1
        result += text[index]
        index += 1
    return result


class StoreReader:
    """Reads a store file, which has one member or element on each line."""

    def __init__(self, text):
        self.lines = text.split("\n")
        self.position = 0

    def next_line(self):
        """The next line without indentation and trailing comma."""
        line = self.lines[self.position].strip(" ")
        self.position += 1
        if line.endswith(","):
            line = line[:-1]
        return line

    def member(self):
        """The next line as (name, value as written)."""
        name, colon, value = self.next_line().partition(": ")
        return unquote(name), value

    def read_store(self):
        self.next_line()    # the opening "{"
        store = Store(unquote(self.member()[1]))
        store.next = int(self.member()[1])
        if self.member()[1] == "{":
            line = self.next_line()
            while line != "}":
                sku = unquote(line.partition(": ")[0])
                store.items[sku] = self.read_item()
                line = self.next_line()
        return store

    def read_item(self):
        item = Item(unquote(self.member()[1]))
        item.unit = unquote(self.member()[1])
        item.minimum = int(self.member()[1])
        item.price = check_price(unquote(self.member()[1]))
        if self.member()[1] == "[":
            line = self.next_line()
            while line != "]":
                item.tags.append(unquote(line))
                line = self.next_line()
        if self.member()[1] == "{":
            line = self.next_line()
            while line != "}":
                place, colon, quantity = line.partition(": ")
                item.places[unquote(place)] = int(quantity)
                line = self.next_line()
        self.next_line()    # the closing "}" of the item
        return item


def load_store(path):
    if not os.path.isfile(path):
        raise StockError("no store " + path)
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return StoreReader(handle.read()).read_store()


def save(store, options):
    """Append the new log lines and write the store."""
    check_writable(options.store_file)
    if store.new_lines:
        check_writable(options.log_file)
        write_file(options.log_file, "a", "".join(store.new_lines))
    write_file(options.store_file, "w", store.to_json())


# ---------------------------------------------------------------------------
# Commands

def command_init(options):
    path = options.store_file
    if os.path.exists(path) and "--force" not in options.flags:
        raise StockError(path + " exists")
    check_writable(path)
    if os.path.exists(options.log_file):
        os.remove(options.log_file)
    write_file(path, "w", Store(options.place).to_json())
    print("created " + path)


def command_add(store, options):
    sku = options.arguments[0]
    name = options.arguments[1]
    update = "--update" in options.flags
    if update:
        item = store.item(sku)
        item.name = name
    else:
        if sku in store.items:
            raise StockError(sku + " exists")
        item = Item(name)
        store.items[sku] = item
    if options.unit is not None:
        item.unit = options.unit
    if options.minimum is not None:
        item.minimum = options.minimum
    if options.price is not None:
        item.price = options.price
    if options.tags:
        item.tags = sorted(set(options.tags))
    save(store, options)
    print(("updated " if update else "added ") + sku)


def command_remove(store, options):
    sku = options.arguments[0]
    item = store.item(sku)
    if item.places and "--force" not in options.flags:
        raise StockError(sku + " has stock")
    for place in sorted(item.places):
        store.change("remove", sku, place, 0, "")
    del store.items[sku]
    save(store, options)
    print("removed " + sku)


def command_movement(store, options):
    kind = options.command
    sku = options.arguments[0]
    quantity = int(options.arguments[1])
    if kind == "move":
        places = options.arguments[2:]
    else:
        places = [options.at or store.place]
    was_low = store.item(sku).is_low()
    lines = store.book(kind, sku, quantity, places, options.note)
    if store.item(sku).is_low() and not was_low:
        lines.append(store.low_line(sku))
    save(store, options)
    for line in lines:
        print(line)


def apply_line(store, text):
    """Carry out one movement line; raise if it is bad."""
    words = [word for word in text.split(" ") if word != ""]
    kind = words[0]
    if kind not in MOVEMENTS:
        raise StockError("unknown movement")
    place_count = 2 if kind == "move" else 1
    note_start = 3 + place_count
    if len(words) < note_start:
        raise StockError("too few words")
    sku = check_sku(words[1])
    quantity = check_quantity(words[2], kind)
    places = []
    for word in words[3:note_start]:
        if word == "-":
            places.append(store.place)
        else:
            places.append(check_word(word))
    note = check_text(" ".join(words[note_start:]))
    store.book(kind, sku, quantity, places, note)


def read_movements(path):
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
    except (OSError, UnicodeError):
        raise StockError("cannot read " + path)
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def command_apply(store, options):
    keep_going = "--keep-going" in options.flags
    files = [(path, read_movements(path)) for path in options.arguments]
    low_before = set(store.low_skus())
    applied = 0
    rejected = []
    for path, lines in files:
        for index, line in enumerate(lines):
            text = line.strip(" ")
            if text == "" or text.startswith("#"):
                continue
            where = path + ":" + str(index + 1) + ": "
            try:
                apply_line(store, text)
                applied += 1
            except (UsageError, StockError) as error:
                if not keep_going:
                    raise StockError(where + str(error))
                rejected.append(where + text + "\n")
    if options.rejects is not None:
        check_writable(options.rejects)
    save(store, options)
    if options.rejects is not None:
        write_file(options.rejects, "w", "".join(rejected))
    print("applied " + str(applied) + ", rejected " + str(len(rejected)))
    for sku in store.low_skus():
        if sku not in low_before:
            print(store.low_line(sku))


class Listing:
    """One item as shown by list."""

    def __init__(self, sku, item, place):
        self.sku = sku
        self.name = item.name
        self.unit = item.unit
        if place is None:
            self.quantity = item.quantity()
        else:
            self.quantity = item.stock_at(place)
        self.value = self.quantity * item.price

    def sort_key(self, key):
        if key == "name":
            return (self.name, 0, self.sku)
        if key == "quantity":
            return ("", self.quantity, self.sku)
        if key == "value":
            return ("", self.value, self.sku)
        return ("", 0, self.sku)

    def to_text(self):
        return (self.sku + "  " + self.name + "  " + str(self.quantity) +
                " " + self.unit + "  " + format_money(self.value))

    def to_json(self):
        members = [
            '"sku": ' + json_string(self.sku),
            '"name": ' + json_string(self.name),
            '"quantity": ' + str(self.quantity),
            '"unit": ' + json_string(self.unit),
            '"value": ' + json_string(format_money(self.value)),
        ]
        return json_block("{", "}", members, 1)


def command_list(store, options):
    shown = []
    for sku, item in store.items.items():
        if any(tag not in item.tags for tag in options.tags):
            continue
        if "--low" in options.flags and not item.is_low():
            continue
        if options.at is not None and options.at not in item.places:
            continue
        shown.append(Listing(sku, item, options.at))
    shown = sorted(shown, key=lambda entry: entry.sort_key(options.sort))
    if "--reverse" in options.flags:
        shown.reverse()
    if options.format == "json":
        members = [entry.to_json() for entry in shown]
        print(json_block("[", "]", members, 0))
        return
    total = 0
    for entry in shown:
        print(entry.to_text())
        total += entry.value
    print("items " + str(len(shown)) + ", value " + format_money(total))


def command_log(options):
    if not os.path.exists(options.log_file):
        return
    with open(options.log_file, "r", encoding="utf-8", newline="") as handle:
        lines = handle.read().split("\n")
    if lines[-1] == "":
        lines.pop()
    shown = []
    for line in lines:
        fields = line.split("\t")
        if options.sku is not None and fields[2] != options.sku:
            continue
        if options.kinds and fields[1] not in options.kinds:
            continue
        shown.append(line)
    if options.last is not None:
        shown = shown[max(0, len(shown) - options.last):]
    for line in shown:
        print(line)


def export_contents(store):
    """The files of an export as {name: text}."""
    tables = {}
    orders = ""
    for sku in sorted(store.items):
        item = store.items[sku]
        for place in item.places:
            name = place + ".csv"
            if name not in tables:
                tables[name] = "sku,name,quantity,unit\n"
            fields = [sku, item.name, str(item.places[place]), item.unit]
            tables[name] += ",".join([csv_field(f) for f in fields]) + "\n"
        if item.is_low():
            missing = item.minimum - item.quantity()
            orders += sku + " " + str(missing) + " " + item.unit + "\n"
    if orders:
        tables["orders.txt"] = orders
    return tables


def command_export(store, options):
    folder = options.arguments[0]
    if os.path.isfile(folder):
        raise StockError(folder + " is a file")
    contents = export_contents(store)
    for name in contents:
        check_writable(folder + "/" + name)
    stale = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            old = name.endswith(".csv") or name == "orders.txt"
            if (old and name not in contents
                    and not os.path.isdir(folder + "/" + name)):
                stale.append(name)
    for name in stale:
        os.remove(folder + "/" + name)
        print("deleted " + folder + "/" + name)
    for name in sorted(contents):
        write_file(folder + "/" + name, "w", contents[name])
        print("wrote " + folder + "/" + name)


def run(options):
    if options.command == "init":
        command_init(options)
        return
    store = load_store(options.store_file)
    if options.command == "add":
        command_add(store, options)
    elif options.command == "remove":
        command_remove(store, options)
    elif options.command == "apply":
        command_apply(store, options)
    elif options.command == "list":
        command_list(store, options)
    elif options.command == "log":
        command_log(options)
    elif options.command == "export":
        command_export(store, options)
    else:
        command_movement(store, options)


def main(args):
    try:
        run(parse_command_line(args))
    except UsageError as error:
        print("stock: " + str(error), file=sys.stderr)
        return 2
    except (StockError, OSError, UnicodeError) as error:
        print("stock: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
