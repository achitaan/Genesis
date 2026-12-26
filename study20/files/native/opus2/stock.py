"""stock - a small stock book with a JSON store and a log of all changes."""

import os
import string
import sys

LOWER = string.ascii_lowercase
SKU_CHARS = string.ascii_uppercase + string.digits + "-"
WORD_CHARS = LOWER + string.digits + "-_"

LOG_KINDS = ("receive", "issue", "move", "count", "remove")
SORT_KEYS = ("sku", "name", "quantity", "value")
FORMATS = ("text", "json")

ORDERS_FILE = "orders.txt"

USAGE = "usage: stock [--store FILE] [--log FILE] COMMAND ..."


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class StockError(Exception):
    """The command cannot be carried out (exit status 1)."""


# --- the form of values ---------------------------------------------------


def consists_of(text: str, allowed: str) -> bool:
    """Whether text is not empty and has only allowed characters."""
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


def is_number(text: str) -> bool:
    return consists_of(text, string.digits)


def is_sku(text: str) -> bool:
    return consists_of(text, SKU_CHARS) and not text.startswith("-")


def is_word(text: str) -> bool:
    """Whether text can be a PLACE, UNIT or TAG."""
    return consists_of(text, WORD_CHARS) and text[0] in LOWER


def is_text(text: str) -> bool:
    return "\t" not in text and "\n" not in text and "\r" not in text


def is_price(text: str) -> bool:
    whole, point, cents = text.partition(".")
    if not is_number(whole):
        return False
    return point == "" or (is_number(cents) and len(cents) <= 2)


def price_to_cents(text: str) -> int:
    whole, _, cents = text.partition(".")
    return int(whole) * 100 + int((cents + "00")[:2])


def cents_to_text(cents: int) -> str:
    return str(cents // 100) + "." + str(cents % 100).rjust(2, "0")


# --- files ----------------------------------------------------------------


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", newline="") as file:
        return file.read()


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(text)


def append_text(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8", newline="") as file:
        file.write(text)


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def prepare_target(path: str) -> None:
    """Make sure that the file path can be written: make its folder."""
    if os.path.isdir(path):
        raise StockError(path + " is a folder")
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


# --- the store ------------------------------------------------------------


class Item:
    def __init__(self, sku: str, name: str) -> None:
        self.sku: str = sku
        self.name: str = name
        self.unit: str = "pcs"
        self.minimum: int = 0
        self.price: int = 0  # in hundredths
        self.tags: list[str] = []  # sorted, each one once
        self.places: dict[str, int] = {}  # only quantities above 0

    def quantity(self) -> int:
        return sum(self.places.values())

    def is_low(self) -> bool:
        return self.quantity() < self.minimum

    def quantity_in(self, place: str) -> int:
        return self.places.get(place, 0)

    def set_quantity(self, place: str, quantity: int) -> None:
        if quantity > 0:
            self.places[place] = quantity
        elif place in self.places:
            del self.places[place]

    def low_line(self) -> str:
        return "low " + self.sku + ": " + str(self.quantity()) + " of " + str(self.minimum)


class Store:
    def __init__(self, place: str, next_number: int) -> None:
        self.place: str = place  # the default place
        self.next_number: int = next_number  # of the next log line
        self.items: dict[str, Item] = {}
        self.new_log_lines: list[str] = []  # not yet in the log file

    def item(self, sku: str) -> Item:
        if sku not in self.items:
            raise StockError("no item " + sku)
        return self.items[sku]

    def sorted_items(self) -> list[Item]:
        return [self.items[sku] for sku in sorted(self.items)]

    def change(self, kind: str, item: Item, place: str, quantity: int, note: str) -> str:
        """Set and log the quantity in a place; returns the line to print."""
        before = item.quantity_in(place)
        difference = quantity - before
        sign = "+" if difference >= 0 else "-"
        fields = [
            str(self.next_number),
            kind,
            item.sku,
            place,
            sign + str(abs(difference)),
            str(quantity),
            note,
        ]
        self.new_log_lines.append("\t".join(fields))
        self.next_number += 1
        item.set_quantity(place, quantity)
        return item.sku + " " + place + ": " + str(before) + " -> " + str(quantity)


def quoted(text: str) -> str:
    """A JSON string."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def block(start: str, members: list[str], end: str, indent: str) -> str:
    """A JSON list or object, each member on a line of its own.

    The members are finished texts; indent is that of the line where the
    block begins.
    """
    if not members:
        return start + end
    inner = indent + "  "
    return start + "\n" + inner + (",\n" + inner).join(members) + "\n" + indent + end


def item_to_json(item: Item, indent: str) -> str:
    inner = indent + "  "
    tags = [quoted(tag) for tag in item.tags]
    places = [quoted(place) + ": " + str(item.places[place]) for place in sorted(item.places)]
    members = [
        '"name": ' + quoted(item.name),
        '"unit": ' + quoted(item.unit),
        '"min": ' + str(item.minimum),
        '"price": ' + quoted(cents_to_text(item.price)),
        '"tags": ' + block("[", tags, "]", inner),
        '"places": ' + block("{", places, "}", inner),
    ]
    return block("{", members, "}", indent)


def store_to_json(store: Store) -> str:
    items = [
        quoted(item.sku) + ": " + item_to_json(item, "    ") for item in store.sorted_items()
    ]
    members = [
        '"place": ' + quoted(store.place),
        '"next": ' + str(store.next_number),
        '"items": ' + block("{", items, "}", "  "),
    ]
    return block("{", members, "}", "") + "\n"


def unquoted(text: str) -> str:
    """The text of a JSON string; only \\" and \\\\ are used as escapes."""
    parts: list[str] = []
    index = 1
    while index < len(text) - 1:
        if text[index] == "\\":
            index += 1
        parts.append(text[index])
        index += 1
    return "".join(parts)


def set_member(item: Item, key: str, value: str) -> None:
    """Set a simple member of an item from its JSON text."""
    if key == "name":
        item.name = unquoted(value)
    elif key == "unit":
        item.unit = unquoted(value)
    elif key == "min":
        item.minimum = int(value)
    elif key == "price":
        item.price = price_to_cents(unquoted(value))


def store_from_json(text: str) -> Store:
    """Read a store that has exactly the form that store_to_json gives it.

    As every member is on a line of its own, the indent tells its level.
    """
    store = Store("", 0)
    item = Item("", "")
    for line in text.split("\n"):
        member = line.lstrip(" ")
        level = (len(line) - len(member)) // 2
        if member.endswith(","):
            member = member[:-1]
        if not member.startswith('"'):
            continue  # only brackets
        key_text, colon, value = member.partition(": ")
        key = unquoted(key_text)
        if level == 1 and key == "place":
            store.place = unquoted(value)
        elif level == 1 and key == "next":
            store.next_number = int(value)
        elif level == 2:
            item = Item(key, "")
            store.items[key] = item
        elif level == 3:
            set_member(item, key, value)
        elif level == 4 and colon == "":
            item.tags.append(key)
        elif level == 4:
            item.places[key] = int(value)
    return store


def load_store(path: str) -> Store:
    if not os.path.isfile(path):
        raise StockError("no store " + path)
    return store_from_json(read_text(path))


def save_store(store: Store, store_path: str, log_path: str) -> None:
    """Write the store, and the new log lines if there are any."""
    prepare_target(store_path)
    if store.new_log_lines:
        prepare_target(log_path)
        append_text(log_path, join_lines(store.new_log_lines))
    write_text(store_path, store_to_json(store))


# --- movements ------------------------------------------------------------


class Movement:
    """A receive, issue, count or move, not yet carried out.

    place is where it happens, for move the place it goes from; target is
    only used by move. "" stands for the default place.
    """

    def __init__(self, kind: str, sku: str, quantity: int) -> None:
        self.kind: str = kind
        self.sku: str = sku
        self.quantity: int = quantity
        self.place: str = ""
        self.target: str = ""
        self.note: str = ""


def parse_movement(kind: str, sku: str, quantity: str) -> Movement:
    """Check what all movements have in common; raises UsageError."""
    if not is_sku(sku):
        raise UsageError("wrong SKU: " + sku)
    if not is_number(quantity):
        raise UsageError("wrong quantity: " + quantity)
    movement = Movement(kind, sku, int(quantity))
    if movement.quantity == 0 and kind != "count":
        raise UsageError("the quantity of " + kind + " cannot be 0")
    return movement


def quantity_after_taking(item: Item, place: str, quantity: int) -> int:
    rest = item.quantity_in(place) - quantity
    if rest < 0:
        raise StockError("not enough " + item.sku + " in " + place)
    return rest


def carry_out(store: Store, movement: Movement) -> list[str]:
    """Change the store; returns the lines to print, without "low" lines.

    If the movement is not possible StockError is raised and nothing changes.
    """
    item = store.item(movement.sku)
    kind = movement.kind
    quantity = movement.quantity
    note = movement.note
    place = movement.place if movement.place != "" else store.place
    if kind == "move":
        target = movement.target if movement.target != "" else store.place
        if place == target:
            raise StockError("cannot move from " + place + " to the same place")
        rest = quantity_after_taking(item, place, quantity)
        return [
            store.change(kind, item, place, rest, note),
            store.change(kind, item, target, item.quantity_in(target) + quantity, note),
        ]
    if kind == "receive":
        new_quantity = item.quantity_in(place) + quantity
    elif kind == "issue":
        new_quantity = quantity_after_taking(item, place, quantity)
    else:
        new_quantity = quantity
    return [store.change(kind, item, place, new_quantity, note)]


# --- command line ---------------------------------------------------------


class CommandForm:
    """The arguments and options that a command has."""

    def __init__(
        self, least: int, most: int, value_options: tuple[str, ...], flags: tuple[str, ...]
    ) -> None:
        self.least: int = least  # number of arguments
        self.most: int = most  # -1 for any number
        self.value_options: tuple[str, ...] = value_options
        self.flags: tuple[str, ...] = flags


COMMANDS: dict[str, CommandForm] = {
    "init": CommandForm(0, 0, ("--place",), ("--force",)),
    "add": CommandForm(2, 2, ("--unit", "--min", "--price", "--tag"), ("--update",)),
    "remove": CommandForm(1, 1, (), ("--force",)),
    "receive": CommandForm(2, 2, ("--at", "--note"), ()),
    "issue": CommandForm(2, 2, ("--at", "--note"), ()),
    "count": CommandForm(2, 2, ("--at", "--note"), ()),
    "move": CommandForm(4, 4, ("--note",), ()),
    "apply": CommandForm(1, -1, ("--rejects",), ("--keep-going",)),
    "list": CommandForm(0, 0, ("--tag", "--at", "--sort", "--format"), ("--low", "--reverse")),
    "log": CommandForm(0, 0, ("--sku", "--kind", "--last"), ()),
    "export": CommandForm(1, 1, (), ()),
}


class CommandLine:
    def __init__(self) -> None:
        self.store_path: str = "stock.json"
        self.log_path: str = "stock.log"
        self.command: str = ""
        self.arguments: list[str] = []
        self.flags: set[str] = set()
        self.values: dict[str, list[str]] = {}  # by option, in the order given

    def has(self, option: str) -> bool:
        return option in self.values

    def value(self, option: str, default: str) -> str:
        """The value of an option; the last one if it is given twice."""
        if option in self.values:
            return self.values[option][-1]
        return default

    def all_values(self, option: str) -> list[str]:
        if option in self.values:
            return self.values[option]
        return []


def is_option_value(option: str, value: str) -> bool:
    """Whether value has the form that option asks for."""
    if option in ("--place", "--at", "--unit", "--tag"):
        return is_word(value)
    if option in ("--min", "--last"):
        return is_number(value)
    if option == "--price":
        return is_price(value)
    if option == "--sku":
        return is_sku(value)
    if option == "--kind":
        return value in LOG_KINDS
    if option == "--sort":
        return value in SORT_KEYS
    if option == "--format":
        return value in FORMATS
    if option == "--note":
        return is_text(value)
    return value != ""  # the files


def option_value(args: list[str], index: int) -> str:
    """The value that follows the option at index, checked."""
    option = args[index]
    if index + 1 >= len(args) or args[index + 1].startswith("-"):
        raise UsageError("missing value for " + option)
    value = args[index + 1]
    if not is_option_value(option, value):
        raise UsageError("wrong value for " + option + ": " + value)
    return value


def parse_command(line: CommandLine, form: CommandForm, args: list[str]) -> None:
    """Take in what stands behind the command."""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in form.value_options:
            value = option_value(args, index)
            if arg not in line.values:
                line.values[arg] = []
            line.values[arg].append(value)
            index += 1
        elif arg in form.flags:
            line.flags.add(arg)
        elif arg.startswith("-") and not (arg == "-" and line.command == "apply"):
            raise UsageError("unknown option: " + arg)
        else:
            line.arguments.append(arg)
        index += 1
    count = len(line.arguments)
    if count < form.least:
        raise UsageError("missing argument for " + line.command)
    if form.most >= 0 and count > form.most:
        raise UsageError("too many arguments for " + line.command)


def check_arguments(line: CommandLine) -> None:
    """Check the arguments of the commands that are not movements."""
    command = line.command
    if command in ("add", "remove") and not is_sku(line.arguments[0]):
        raise UsageError("wrong SKU: " + line.arguments[0])
    if command == "add" and not is_text(line.arguments[1]):
        raise UsageError("a name cannot have tabs or line breaks")
    if command in ("apply", "export") and "" in line.arguments:
        raise UsageError("empty file name")
    if command == "apply":
        if line.arguments.count("-") > 1:
            raise UsageError('"-" can be given only once')
        if line.has("--rejects") and "--keep-going" not in line.flags:
            raise UsageError("--rejects needs --keep-going")


def parse_args(args: list[str]) -> CommandLine:
    line = CommandLine()
    index = 0
    while index < len(args) and args[index].startswith("-"):
        option = args[index]
        if option == "--store":
            line.store_path = option_value(args, index)
        elif option == "--log":
            line.log_path = option_value(args, index)
        else:
            raise UsageError("unknown option: " + option)
        index += 2
    if index == len(args):
        raise UsageError("no command given")
    line.command = args[index]
    if line.command not in COMMANDS:
        raise UsageError("unknown command: " + line.command)
    parse_command(line, COMMANDS[line.command], args[index + 1 :])
    check_arguments(line)
    return line


# --- commands -------------------------------------------------------------
# Each command returns the lines to print; the files are written by then.


def run_init(line: CommandLine) -> list[str]:
    path = line.store_path
    if os.path.exists(path) and "--force" not in line.flags:
        raise StockError(path + " exists")
    prepare_target(path)
    write_text(path, store_to_json(Store(line.value("--place", "main"), 1)))
    if os.path.isfile(line.log_path):
        os.remove(line.log_path)
    return ["created " + path]


def run_add(line: CommandLine, store: Store) -> list[str]:
    sku = line.arguments[0]
    name = line.arguments[1]
    update = "--update" in line.flags
    if update:
        item = store.item(sku)
        item.name = name
    elif sku in store.items:
        raise StockError(sku + " exists")
    else:
        item = Item(sku, name)
        store.items[sku] = item
    item.unit = line.value("--unit", item.unit)
    if line.has("--min"):
        item.minimum = int(line.value("--min", "0"))
    if line.has("--price"):
        item.price = price_to_cents(line.value("--price", "0"))
    if line.has("--tag"):
        item.tags = sorted(set(line.all_values("--tag")))
    save_store(store, line.store_path, line.log_path)
    return [("updated " if update else "added ") + sku]


def run_remove(line: CommandLine, store: Store) -> list[str]:
    sku = line.arguments[0]
    item = store.item(sku)
    if item.places and "--force" not in line.flags:
        raise StockError("there is stock of " + sku)
    for place in sorted(item.places):
        store.change("remove", item, place, 0, "")
    del store.items[sku]
    save_store(store, line.store_path, line.log_path)
    return ["removed " + sku]


def movement_of_command(line: CommandLine) -> Movement:
    movement = parse_movement(line.command, line.arguments[0], line.arguments[1])
    if line.command == "move":
        for place in line.arguments[2:]:
            if not is_word(place):
                raise UsageError("wrong place: " + place)
        movement.place = line.arguments[2]
        movement.target = line.arguments[3]
    else:
        movement.place = line.value("--at", "")
    movement.note = line.value("--note", "")
    return movement


def run_movement(line: CommandLine, movement: Movement, store: Store) -> list[str]:
    item = store.item(movement.sku)
    was_low = item.is_low()
    output = carry_out(store, movement)
    if item.is_low() and not was_low:
        output.append(item.low_line())
    save_store(store, line.store_path, line.log_path)
    return output


class BatchLine:
    """A line of a file for apply that is neither empty nor a comment."""

    def __init__(self, place: str, text: str) -> None:
        self.place: str = place  # PATH:LINE
        self.text: str = text


def read_batch(path: str) -> list[BatchLine]:
    text = sys.stdin.read() if path == "-" else read_text(path)
    result: list[BatchLine] = []
    for index, raw_line in enumerate(text.split("\n")):
        stripped = raw_line.strip(" ")
        if stripped != "" and not stripped.startswith("#"):
            result.append(BatchLine(path + ":" + str(index + 1), stripped))
    return result


def batch_place(word: str) -> str:
    if word == "-":
        return ""
    if not is_word(word):
        raise UsageError("wrong place: " + word)
    return word


def parse_batch_line(text: str) -> Movement:
    words = [word for word in text.split(" ") if word != ""]
    kind = words[0]
    if kind not in ("receive", "issue", "count", "move"):
        raise UsageError("unknown movement: " + kind)
    note_start = 5 if kind == "move" else 4
    if len(words) < note_start:
        raise UsageError("missing word")
    movement = parse_movement(kind, words[1], words[2])
    movement.place = batch_place(words[3])
    if kind == "move":
        movement.target = batch_place(words[4])
    movement.note = " ".join(words[note_start:])
    if not is_text(movement.note):
        raise UsageError("a note cannot have tabs or line breaks")
    return movement


def run_apply(line: CommandLine, store: Store) -> list[str]:
    batch: list[BatchLine] = []
    for path in line.arguments:
        batch.extend(read_batch(path))
    low_before = set([item.sku for item in store.sorted_items() if item.is_low()])

    applied = 0
    rejected: list[str] = []
    for entry in batch:
        try:
            carry_out(store, parse_batch_line(entry.text))
            applied += 1
        except (UsageError, StockError) as error:
            if "--keep-going" not in line.flags:
                raise StockError(entry.place + ": " + str(error))
            rejected.append(entry.place + ": " + entry.text)

    if line.has("--rejects"):
        rejects_path = line.value("--rejects", "")
        prepare_target(rejects_path)
        save_store(store, line.store_path, line.log_path)
        write_text(rejects_path, join_lines(rejected))
    else:
        save_store(store, line.store_path, line.log_path)
    output = ["applied " + str(applied) + ", rejected " + str(len(rejected))]
    for item in store.sorted_items():
        if item.is_low() and item.sku not in low_before:
            output.append(item.low_line())
    return output


class Row:
    """An item as shown by list."""

    def __init__(self, item: Item, quantity: int) -> None:
        self.sku: str = item.sku
        self.name: str = item.name
        self.unit: str = item.unit
        self.quantity: int = quantity
        self.value: int = quantity * item.price  # in hundredths

    def to_text(self) -> str:
        amount = str(self.quantity) + " " + self.unit
        return self.sku + "  " + self.name + "  " + amount + "  " + cents_to_text(self.value)

    def to_json(self) -> str:
        members = [
            '"sku": ' + quoted(self.sku),
            '"name": ' + quoted(self.name),
            '"quantity": ' + str(self.quantity),
            '"unit": ' + quoted(self.unit),
            '"value": ' + quoted(cents_to_text(self.value)),
        ]
        return block("{", members, "}", "  ")


def select_rows(line: CommandLine, store: Store) -> list[Row]:
    """The rows for the items that fit the options, sorted by SKU."""
    tags = line.all_values("--tag")
    place = line.value("--at", "")
    rows: list[Row] = []
    for item in store.sorted_items():
        if "--low" in line.flags and not item.is_low():
            continue
        if place != "" and place not in item.places:
            continue
        if any([tag not in item.tags for tag in tags]):
            continue
        rows.append(Row(item, item.quantity() if place == "" else item.quantity_in(place)))
    return rows


def sort_rows(rows: list[Row], key: str) -> None:
    """Sort rows that are in the order of their SKUs."""
    if key == "name":
        rows.sort(key=lambda row: row.name)
    elif key == "quantity":
        rows.sort(key=lambda row: row.quantity)
    elif key == "value":
        rows.sort(key=lambda row: row.value)


def run_list(line: CommandLine, store: Store) -> list[str]:
    rows = select_rows(line, store)
    sort_rows(rows, line.value("--sort", "sku"))
    if "--reverse" in line.flags:
        rows.reverse()
    if line.value("--format", "text") == "json":
        return [block("[", [row.to_json() for row in rows], "]", "")]
    total = sum([row.value for row in rows])
    output = [row.to_text() for row in rows]
    output.append("items " + str(len(rows)) + ", value " + cents_to_text(total))
    return output


def run_log(line: CommandLine) -> list[str]:
    if not os.path.exists(line.log_path):
        return []
    sku = line.value("--sku", "")
    kinds = line.all_values("--kind")
    found: list[str] = []
    for text in read_text(line.log_path).split("\n"):
        if text == "":
            continue
        fields = text.split("\t")
        if (sku == "" or fields[2] == sku) and (not kinds or fields[1] in kinds):
            found.append(text)
    if line.has("--last"):
        last = int(line.value("--last", "0"))
        return found[max(len(found) - last, 0) :]
    return found


def csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def export_files(store: Store) -> dict[str, str]:
    """The contents of the files that export writes, by name."""
    tables: dict[str, list[str]] = {}
    orders: list[str] = []
    for item in store.sorted_items():
        for place, quantity in item.places.items():
            if place not in tables:
                tables[place] = ["sku,name,quantity,unit"]
            fields = [item.sku, csv_field(item.name), str(quantity), item.unit]
            tables[place].append(",".join(fields))
        if item.is_low():
            missing = item.minimum - item.quantity()
            orders.append(item.sku + " " + str(missing) + " " + item.unit)
    files: dict[str, str] = {}
    for place in tables:
        files[place + ".csv"] = join_lines(tables[place])
    if orders:
        files[ORDERS_FILE] = join_lines(orders)
    return files


def run_export(line: CommandLine, store: Store) -> list[str]:
    folder = line.arguments[0]
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise StockError(folder + " is a file")
    files = export_files(store)
    for name in files:
        prepare_target(folder + "/" + name)

    output: list[str] = []
    old_names: list[str] = os.listdir(folder) if os.path.isdir(folder) else []
    for name in sorted(old_names):
        path = folder + "/" + name
        is_export = name.endswith(".csv") or name == ORDERS_FILE
        if is_export and name not in files and os.path.isfile(path):
            os.remove(path)
            output.append("deleted " + path)
    for name in sorted(files):
        path = folder + "/" + name
        write_text(path, files[name])
        output.append("wrote " + path)
    return output


def run(line: CommandLine) -> list[str]:
    command = line.command
    if command == "init":
        return run_init(line)
    if command in ("receive", "issue", "count", "move"):
        movement = movement_of_command(line)  # usage errors come first
        return run_movement(line, movement, load_store(line.store_path))
    store = load_store(line.store_path)
    if command == "add":
        return run_add(line, store)
    if command == "remove":
        return run_remove(line, store)
    if command == "apply":
        return run_apply(line, store)
    if command == "list":
        return run_list(line, store)
    if command == "log":
        return run_log(line)
    return run_export(line, store)


def main() -> int:
    try:
        output = run(parse_args(sys.argv[1:]))
    except UsageError as error:
        print("stock: " + str(error), file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    except (StockError, OSError, UnicodeDecodeError) as error:
        print("stock: " + str(error), file=sys.stderr)
        return 1
    for text in output:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
