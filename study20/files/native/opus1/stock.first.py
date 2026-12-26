"""stock - a small stock book.

A command line is checked completely before the store is read. The commands change a Book in
memory, which also collects the new lines of the log; both are written only after everything has
gone well, so that an error never leaves a change behind.
"""

import os
import sys

DEFAULT_STORE = "stock.json"
DEFAULT_LOG = "stock.log"
DEFAULT_PLACE = "main"
ORDERS_FILE = "orders.txt"
STDIN = "-"

DIGITS = "0123456789"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = "abcdefghijklmnopqrstuvwxyz"
SKU_CHARACTERS = UPPER + DIGITS + "-"
WORD_CHARACTERS = LOWER + DIGITS + "-_"

KINDS = ["receive", "issue", "move", "count", "remove"]
SORT_KEYS = ["sku", "name", "quantity", "value"]
FORMATS = ["text", "json"]


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class StockError(Exception):
    """The command cannot be carried out (exit status 1)."""


# ---------------------------------------------------------------- forms of values


def consists_of(text: str, characters: str) -> bool:
    """Tell whether text is not empty and has only the given characters."""
    for character in text:
        if character not in characters:
            return False
    return text != ""


def is_sku(text: str) -> bool:
    return consists_of(text, SKU_CHARACTERS) and not text.startswith("-")


def is_word(text: str) -> bool:
    """Tell whether text has the form of a PLACE, UNIT or TAG."""
    return consists_of(text, WORD_CHARACTERS) and text[0] in LOWER


def is_whole(text: str) -> bool:
    return consists_of(text, DIGITS)


def is_price(text: str) -> bool:
    point = text.find(".")
    if point < 0:
        return is_whole(text)
    decimals = text[point + 1 :]
    return is_whole(text[:point]) and is_whole(decimals) and len(decimals) <= 2


def is_plain_text(text: str) -> bool:
    """Tell whether text has the form of a NAME or a note."""
    return "\t" not in text and "\n" not in text and "\r" not in text


def is_quantity(kind: str, text: str) -> bool:
    """Tell whether text is a QTY for this kind of movement."""
    return is_whole(text) and (kind == "count" or int(text) > 0)


def price_in_cents(text: str) -> int:
    point = text.find(".")
    if point < 0:
        return int(text) * 100
    decimals = text[point + 1 :]
    if len(decimals) == 1:
        decimals += "0"
    return int(text[:point]) * 100 + int(decimals)


def money(cents: int) -> str:
    decimals = str(cents % 100)
    if len(decimals) == 1:
        decimals = "0" + decimals
    return str(cents // 100) + "." + decimals


# ---------------------------------------------------------------- files


def make_folder_for(path: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


def read_text(path: str) -> str:
    try:
        with open(path, "rb") as file:
            return file.read().decode("utf-8")
    except (OSError, ValueError):
        raise StockError("cannot read " + path)


def write_text(path: str, text: str) -> None:
    make_folder_for(path)
    with open(path, "wb") as file:
        file.write(text.encode("utf-8"))


def append_text(path: str, text: str) -> None:
    make_folder_for(path)
    with open(path, "ab") as file:
        file.write(text.encode("utf-8"))


def joined_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def split_lines(text: str) -> list[str]:
    """The lines of a text, without an empty one after the last line feed."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


# ---------------------------------------------------------------- items and movements


class Item:
    """An article; price in cents, places with the quantities above 0."""

    def __init__(self, sku: str, name: str) -> None:
        self.sku = sku
        self.name = name
        self.unit = "pcs"
        self.minimum = 0
        self.price = 0
        self.tags: list[str] = []
        self.places: dict[str, int] = {}

    def quantity(self) -> int:
        return sum(self.places.values())

    def quantity_at(self, place: str) -> int:
        return self.places.get(place, 0)

    def is_low(self) -> bool:
        return self.quantity() < self.minimum

    def low_line(self) -> str:
        return f"low {self.sku}: {self.quantity()} of {self.minimum}"


class Movement:
    """A receive, issue, count or move; to_place is used only by move."""

    def __init__(self, kind: str, sku: str, quantity: int, place: str, to_place: str) -> None:
        self.kind = kind
        self.sku = sku
        self.quantity = quantity
        self.place = place
        self.to_place = to_place
        self.note = ""


class Book:
    """The contents of the store, and the lines that are to be added to the log."""

    def __init__(self, place: str) -> None:
        self.place = place
        self.next_number = 1
        self.items: dict[str, Item] = {}
        self.new_log_lines: list[str] = []

    def item(self, sku: str) -> Item:
        if sku not in self.items:
            raise StockError("no item " + sku)
        return self.items[sku]

    def sorted_items(self) -> list[Item]:
        return [self.items[sku] for sku in sorted(self.items)]

    def set_quantity(self, item: Item, place: str, quantity: int, kind: str, note: str) -> str:
        """Set and log the quantity in one place; the result is the line that reports it."""
        before = item.quantity_at(place)
        if quantity > 0:
            item.places[place] = quantity
        elif place in item.places:
            del item.places[place]
        difference = quantity - before
        sign = "+" if difference >= 0 else ""
        self.new_log_lines.append(
            f"{self.next_number}\t{kind}\t{item.sku}\t{place}\t{sign}{difference}\t{quantity}\t{note}"
        )
        self.next_number += 1
        return f"{item.sku} {place}: {before} -> {quantity}"

    def carry_out(self, movement: Movement) -> list[str]:
        """Carry out a movement, or change nothing and raise a StockError."""
        item = self.item(movement.sku)
        kind = movement.kind
        note = movement.note
        place = movement.place if movement.place != "" else self.place
        held = item.quantity_at(place)
        if (kind == "issue" or kind == "move") and held < movement.quantity:
            raise StockError(f"only {held} of {item.sku} in {place}")
        if kind == "receive":
            return [self.set_quantity(item, place, held + movement.quantity, kind, note)]
        if kind == "issue":
            return [self.set_quantity(item, place, held - movement.quantity, kind, note)]
        if kind == "count":
            return [self.set_quantity(item, place, movement.quantity, kind, note)]
        to_place = movement.to_place if movement.to_place != "" else self.place
        if to_place == place:
            raise StockError("cannot move from " + place + " to the same place")
        there = item.quantity_at(to_place)
        first = self.set_quantity(item, place, held - movement.quantity, kind, note)
        second = self.set_quantity(item, to_place, there + movement.quantity, kind, note)
        return [first, second]


# ---------------------------------------------------------------- JSON


def json_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def json_block(brackets: str, members: list[str], level: int) -> str:
    """An object or a list whose first line is indented by level."""
    if len(members) == 0:
        return brackets
    indent = "  " * (level + 1)
    body = ",\n".join([indent + member for member in members])
    return brackets[0] + "\n" + body + "\n" + "  " * level + brackets[1]


def json_item(item: Item) -> str:
    tags = [json_string(tag) for tag in sorted(item.tags)]
    places: list[str] = []
    for place in sorted(item.places):
        places.append(json_string(place) + ": " + str(item.places[place]))
    members = [
        '"name": ' + json_string(item.name),
        '"unit": ' + json_string(item.unit),
        '"min": ' + str(item.minimum),
        '"price": ' + json_string(money(item.price)),
        '"tags": ' + json_block("[]", tags, 3),
        '"places": ' + json_block("{}", places, 3),
    ]
    return json_block("{}", members, 2)


def json_book(book: Book) -> str:
    items: list[str] = []
    for item in book.sorted_items():
        items.append(json_string(item.sku) + ": " + json_item(item))
    members = [
        '"place": ' + json_string(book.place),
        '"next": ' + str(book.next_number),
        '"items": ' + json_block("{}", items, 1),
    ]
    return json_block("{}", members, 0) + "\n"


class StoreReader:
    """Reads the text of a store, whose form and order of keys are fixed."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.position = 0

    def peek(self) -> str:
        """The next character that is not white space; empty at the end."""
        while self.position < len(self.text) and self.text[self.position] in " \n":
            self.position += 1
        if self.position >= len(self.text):
            return ""
        return self.text[self.position]

    def accept(self, character: str) -> bool:
        """Read the character if it comes next."""
        if self.peek() != character:
            return False
        self.position += 1
        return True

    def expect(self, character: str) -> None:
        if not self.accept(character):
            raise StockError("the store is damaged")

    def read_string(self) -> str:
        self.expect('"')
        result = ""
        while self.position < len(self.text):
            character = self.text[self.position]
            self.position += 1
            if character == '"':
                return result
            if character == "\\" and self.position < len(self.text):
                character = self.text[self.position]
                self.position += 1
            result += character
        raise StockError("the store is damaged")

    def read_number(self) -> int:
        digits = ""
        while self.peek() != "" and self.peek() in DIGITS:
            digits += self.peek()
            self.position += 1
        if digits == "":
            raise StockError("the store is damaged")
        return int(digits)

    def expect_key(self, name: str) -> None:
        if self.read_string() != name:
            raise StockError("the store is damaged")
        self.expect(":")

    def read_tags(self) -> list[str]:
        tags: list[str] = []
        self.expect("[")
        if self.accept("]"):
            return tags
        tags.append(self.read_string())
        while self.accept(","):
            tags.append(self.read_string())
        self.expect("]")
        return tags

    def read_places(self, places: dict[str, int]) -> None:
        self.expect("{")
        if self.accept("}"):
            return
        while True:
            place = self.read_string()
            self.expect(":")
            places[place] = self.read_number()
            if not self.accept(","):
                break
        self.expect("}")

    def read_item(self) -> Item:
        sku = self.read_string()
        self.expect(":")
        self.expect("{")
        self.expect_key("name")
        item = Item(sku, self.read_string())
        self.expect(",")
        self.expect_key("unit")
        item.unit = self.read_string()
        self.expect(",")
        self.expect_key("min")
        item.minimum = self.read_number()
        self.expect(",")
        self.expect_key("price")
        item.price = price_in_cents(self.read_string())
        self.expect(",")
        self.expect_key("tags")
        item.tags = self.read_tags()
        self.expect(",")
        self.expect_key("places")
        self.read_places(item.places)
        self.expect("}")
        return item

    def read_book(self) -> Book:
        self.expect("{")
        self.expect_key("place")
        book = Book(self.read_string())
        self.expect(",")
        self.expect_key("next")
        book.next_number = self.read_number()
        self.expect(",")
        self.expect_key("items")
        self.expect("{")
        if not self.accept("}"):
            while True:
                item = self.read_item()
                book.items[item.sku] = item
                if not self.accept(","):
                    break
            self.expect("}")
        self.expect("}")
        return book


# ---------------------------------------------------------------- command line


class Arguments:
    """The arguments and options after a command."""

    def __init__(self) -> None:
        self.words: list[str] = []
        self.flags: set[str] = set()
        self.values: dict[str, list[str]] = {}

    def has(self, option: str) -> bool:
        """Tell whether an option, with or without a value, is given."""
        return option in self.flags or option in self.values

    def all(self, option: str) -> list[str]:
        if option in self.values:
            return self.values[option]
        return []

    def last(self, option: str, default: str) -> str:
        if option in self.values:
            return self.values[option][-1]
        return default


def option_value(args: list[str], position: int) -> str:
    """The value of the option at position."""
    if position + 1 >= len(args) or args[position + 1].startswith("-"):
        raise UsageError("missing value for " + args[position])
    return args[position + 1]


def is_value_for(option: str, value: str) -> bool:
    if option in ["--place", "--unit", "--tag", "--at"]:
        return is_word(value)
    if option in ["--min", "--last"]:
        return is_whole(value)
    if option == "--price":
        return is_price(value)
    if option == "--note":
        return is_plain_text(value)
    if option == "--sku":
        return is_sku(value)
    if option == "--kind":
        return value in KINDS
    if option == "--sort":
        return value in SORT_KEYS
    if option == "--format":
        return value in FORMATS
    return True


def parse_arguments(args: list[str], flags: list[str], options: list[str]) -> Arguments:
    """Parse what follows a command; options are those with a value."""
    result = Arguments()
    words_end = -1  # position behind the last argument seen
    position = 0
    while position < len(args):
        word = args[position]
        if word == STDIN or not word.startswith("-"):
            if words_end >= 0 and words_end != position:
                raise UsageError("superfluous argument " + word)
            result.words.append(word)
            position += 1
            words_end = position
        elif word in flags:
            result.flags.add(word)
            position += 1
        elif word in options:
            value = option_value(args, position)
            if not is_value_for(word, value):
                raise UsageError("wrong value for " + word + ": " + value)
            if word not in result.values:
                result.values[word] = []
            result.values[word].append(value)
            position += 2
        else:
            raise UsageError("unknown option " + word)
    return result


def check_word_count(arguments: Arguments, count: int) -> None:
    if len(arguments.words) < count:
        raise UsageError("missing argument")
    if len(arguments.words) > count:
        raise UsageError("superfluous argument " + arguments.words[count])


def check_sku(text: str) -> None:
    if not is_sku(text):
        raise UsageError("not a SKU: " + text)


# ---------------------------------------------------------------- commands


class Program:
    """Carries out the commands on one store and log."""

    def __init__(self, store_path: str, log_path: str) -> None:
        self.store_path = store_path
        self.log_path = log_path

    def load(self) -> Book:
        if not os.path.isfile(self.store_path):
            raise StockError("no store " + self.store_path)
        return StoreReader(read_text(self.store_path)).read_book()

    def save(self, book: Book) -> None:
        if len(book.new_log_lines) > 0:
            append_text(self.log_path, joined_lines(book.new_log_lines))
        write_text(self.store_path, json_book(book))

    def init(self, args: list[str]) -> None:
        arguments = parse_arguments(args, ["--force"], ["--place"])
        check_word_count(arguments, 0)
        if os.path.exists(self.store_path) and not arguments.has("--force"):
            raise StockError("the store exists: " + self.store_path)
        write_text(self.store_path, json_book(Book(arguments.last("--place", DEFAULT_PLACE))))
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        print("created " + self.store_path)

    def add(self, args: list[str]) -> None:
        arguments = parse_arguments(args, ["--update"], ["--unit", "--min", "--price", "--tag"])
        check_word_count(arguments, 2)
        sku = arguments.words[0]
        name = arguments.words[1]
        check_sku(sku)
        if not is_plain_text(name):
            raise UsageError("NAME has a tab or a line break")
        book = self.load()
        update = arguments.has("--update")
        if update:
            book.item(sku).name = name
        elif sku in book.items:
            raise StockError("the item exists: " + sku)
        else:
            book.items[sku] = Item(sku, name)
        item = book.items[sku]
        item.unit = arguments.last("--unit", item.unit)
        if arguments.has("--min"):
            item.minimum = int(arguments.last("--min", ""))
        if arguments.has("--price"):
            item.price = price_in_cents(arguments.last("--price", ""))
        if arguments.has("--tag"):
            item.tags = sorted(set(arguments.all("--tag")))
        self.save(book)
        print(("updated " if update else "added ") + sku)

    def remove(self, args: list[str]) -> None:
        arguments = parse_arguments(args, ["--force"], [])
        check_word_count(arguments, 1)
        sku = arguments.words[0]
        check_sku(sku)
        book = self.load()
        item = book.item(sku)
        if len(item.places) > 0 and not arguments.has("--force"):
            raise StockError("there is stock of " + sku)
        for place in sorted(item.places):
            book.set_quantity(item, place, 0, "remove", "")
        del book.items[sku]
        self.save(book)
        print("removed " + sku)

    def move_stock(self, kind: str, args: list[str]) -> None:
        """The commands receive, issue, count and move."""
        is_move = kind == "move"
        arguments = parse_arguments(args, [], ["--note"] if is_move else ["--note", "--at"])
        check_word_count(arguments, 4 if is_move else 2)
        words = arguments.words
        check_sku(words[0])
        if not is_quantity(kind, words[1]):
            raise UsageError("not a quantity: " + words[1])
        for place in words[2:]:
            if not is_word(place):
                raise UsageError("not a place: " + place)
        from_place = words[2] if is_move else arguments.last("--at", "")
        to_place = words[3] if is_move else ""
        movement = Movement(kind, words[0], int(words[1]), from_place, to_place)
        movement.note = arguments.last("--note", "")

        book = self.load()
        item = book.item(movement.sku)
        was_low = item.is_low()
        output = book.carry_out(movement)
        if item.is_low() and not was_low:
            output.append(item.low_line())
        self.save(book)
        for line in output:
            print(line)

    def apply(self, args: list[str]) -> None:
        arguments = parse_arguments(args, ["--keep-going"], ["--rejects"])
        if len(arguments.words) == 0:
            raise UsageError("no FILE")
        if arguments.words.count(STDIN) > 1:
            raise UsageError("stdin is given twice")
        keep_going = arguments.has("--keep-going")
        if arguments.has("--rejects") and not keep_going:
            raise UsageError("--rejects needs --keep-going")

        book = self.load()
        low_before: set[str] = set()
        for item in book.sorted_items():
            if item.is_low():
                low_before.add(item.sku)
        texts: list[str] = []
        for path in arguments.words:
            texts.append(read_stdin() if path == STDIN else read_text(path))
        applied = 0
        rejects: list[str] = []
        for index, path in enumerate(arguments.words):
            for number, raw in enumerate(split_lines(texts[index])):
                line = raw.strip(" ")
                if line == "" or line.startswith("#"):
                    continue
                try:
                    book.carry_out(parse_movement(line))
                    applied += 1
                except StockError as error:
                    place = path + ":" + str(number + 1) + ": "
                    if not keep_going:
                        raise StockError(place + str(error))
                    rejects.append(place + line)

        if arguments.has("--rejects"):
            write_text(arguments.last("--rejects", ""), joined_lines(rejects))
        self.save(book)
        print(f"applied {applied}, rejected {len(rejects)}")
        for item in book.sorted_items():
            if item.is_low() and item.sku not in low_before:
                print(item.low_line())

    def list_items(self, args: list[str]) -> None:
        options = ["--tag", "--at", "--sort", "--format"]
        arguments = parse_arguments(args, ["--low", "--reverse"], options)
        check_word_count(arguments, 0)
        book = self.load()
        place = arguments.last("--at", "")
        listing: list[ListEntry] = []
        for item in book.sorted_items():
            if arguments.has("--low") and not item.is_low():
                continue
            if place != "" and place not in item.places:
                continue
            if has_all_tags(item, arguments.all("--tag")):
                quantity = item.quantity() if place == "" else item.quantity_at(place)
                listing.append(ListEntry(item, quantity))
        listing = sorted_listing(listing, arguments.last("--sort", "sku"))
        if arguments.has("--reverse"):
            listing.reverse()
        if arguments.last("--format", "text") == "json":
            print(json_block("[]", [json_entry(entry) for entry in listing], 0))
        else:
            print_listing(listing)

    def show_log(self, args: list[str]) -> None:
        arguments = parse_arguments(args, [], ["--sku", "--kind", "--last"])
        check_word_count(arguments, 0)
        self.load()
        if not os.path.exists(self.log_path):
            return
        sku = arguments.last("--sku", "")
        kinds = arguments.all("--kind")
        chosen: list[str] = []
        for line in split_lines(read_text(self.log_path)):
            fields = line.split("\t")
            if (sku == "" or fields[2] == sku) and (len(kinds) == 0 or fields[1] in kinds):
                chosen.append(line)
        if arguments.has("--last"):
            first = len(chosen) - int(arguments.last("--last", ""))
            if first > 0:
                chosen = chosen[first:]
        for line in chosen:
            print(line)

    def export(self, args: list[str]) -> None:
        arguments = parse_arguments(args, [], [])
        check_word_count(arguments, 1)
        folder = arguments.words[0]
        if folder == "" or folder == "-":
            raise UsageError("not a folder: " + folder)
        book = self.load()
        if os.path.isfile(folder):
            raise StockError("is a file: " + folder)
        files = export_files(book)
        old_names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        output: list[str] = []
        for name in old_names:
            path = folder + "/" + name
            is_export = name.endswith(".csv") or name == ORDERS_FILE
            if is_export and name not in files and os.path.isfile(path):
                os.remove(path)
                output.append("deleted " + path)
        for name in sorted(files):
            write_text(folder + "/" + name, joined_lines(files[name]))
            output.append("wrote " + folder + "/" + name)
        for line in output:
            print(line)

    def execute(self, command: str, args: list[str]) -> None:
        if command == "init":
            self.init(args)
        elif command == "add":
            self.add(args)
        elif command == "remove":
            self.remove(args)
        elif command in ["receive", "issue", "count", "move"]:
            self.move_stock(command, args)
        elif command == "apply":
            self.apply(args)
        elif command == "list":
            self.list_items(args)
        elif command == "log":
            self.show_log(args)
        elif command == "export":
            self.export(args)
        else:
            raise UsageError("unknown command " + command)


# ---------------------------------------------------------------- helpers of apply


def read_stdin() -> str:
    try:
        return sys.stdin.read()
    except (OSError, ValueError):
        raise StockError("cannot read stdin")


def parse_movement(line: str) -> Movement:
    """Parse a line of an apply file; a place that is "-" becomes empty."""
    words = [word for word in line.split(" ") if word != ""]
    kind = words[0]
    if kind not in ["receive", "issue", "count", "move"]:
        raise StockError("unknown movement " + kind)
    note_start = 5 if kind == "move" else 4
    if len(words) < note_start:
        raise StockError("missing word")
    if not is_sku(words[1]):
        raise StockError("not a SKU: " + words[1])
    if not is_quantity(kind, words[2]):
        raise StockError("not a quantity: " + words[2])
    places: list[str] = []
    for word in words[3:note_start]:
        if word != "-" and not is_word(word):
            raise StockError("not a place: " + word)
        places.append("" if word == "-" else word)
    movement = Movement(kind, words[1], int(words[2]), places[0], places[-1])
    movement.note = " ".join(words[note_start:])
    if not is_plain_text(movement.note):
        raise StockError("the note has a tab")
    return movement


# ---------------------------------------------------------------- helpers of list


class ListEntry:
    """An item as shown by list, with the quantity that counts there."""

    def __init__(self, item: Item, quantity: int) -> None:
        self.sku = item.sku
        self.name = item.name
        self.quantity = quantity
        self.unit = item.unit
        self.value = quantity * item.price  # in cents


def has_all_tags(item: Item, tags: list[str]) -> bool:
    for tag in tags:
        if tag not in item.tags:
            return False
    return True


def sorted_listing(listing: list[ListEntry], key: str) -> list[ListEntry]:
    """Sort entries that are in the order of their SKU."""
    if key == "name":
        return sorted(listing, key=lambda entry: entry.name)
    if key == "quantity":
        return sorted(listing, key=lambda entry: entry.quantity)
    if key == "value":
        return sorted(listing, key=lambda entry: entry.value)
    return listing


def json_entry(entry: ListEntry) -> str:
    members = [
        '"sku": ' + json_string(entry.sku),
        '"name": ' + json_string(entry.name),
        '"quantity": ' + str(entry.quantity),
        '"unit": ' + json_string(entry.unit),
        '"value": ' + json_string(money(entry.value)),
    ]
    return json_block("{}", members, 1)


def print_listing(listing: list[ListEntry]) -> None:
    total = 0
    for entry in listing:
        total += entry.value
        value = money(entry.value)
        print(f"{entry.sku}  {entry.name}  {entry.quantity} {entry.unit}  {value}")
    print(f"items {len(listing)}, value {money(total)}")


# ---------------------------------------------------------------- helpers of export


def csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def export_files(book: Book) -> dict[str, list[str]]:
    """The lines of the files to export, by file name."""
    files: dict[str, list[str]] = {}
    orders: list[str] = []
    for item in book.sorted_items():
        for place in sorted(item.places):
            name = place + ".csv"
            if name not in files:
                files[name] = ["sku,name,quantity,unit"]
            quantity = item.places[place]
            files[name].append(f"{item.sku},{csv_field(item.name)},{quantity},{item.unit}")
        if item.is_low():
            orders.append(f"{item.sku} {item.minimum - item.quantity()} {item.unit}")
    if len(orders) > 0:
        files[ORDERS_FILE] = orders
    return files


# ---------------------------------------------------------------- main


def run(args: list[str]) -> None:
    store_path = DEFAULT_STORE
    log_path = DEFAULT_LOG
    position = 0
    while position < len(args) and args[position].startswith("-"):
        if args[position] == "--store":
            store_path = option_value(args, position)
        elif args[position] == "--log":
            log_path = option_value(args, position)
        else:
            raise UsageError("unknown option " + args[position])
        position += 2
    if position >= len(args):
        raise UsageError("no command")
    Program(store_path, log_path).execute(args[position], args[position + 1 :])


def main(args: list[str]) -> int:
    try:
        run(args)
        return 0
    except UsageError as error:
        print("stock: " + str(error), file=sys.stderr)
        return 2
    except (StockError, OSError) as error:
        print("stock: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
