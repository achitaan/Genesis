"""stock: a small stock book in a JSON file, with a log of all changes."""
import argparse
import json
import os
import re
import sys

SKU = re.compile("[A-Z0-9][A-Z0-9-]*")
WORD = re.compile("[a-z][a-z0-9_-]*")
QUANTITY = re.compile("[0-9]+")
PRICE = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
KINDS = ("receive", "issue", "move", "count", "remove")
SORTS = ("sku", "name", "quantity", "value")


class Problem(Exception):
    """A request that cannot be carried out; the program ends with 1."""


def cents(price):
    whole, _, part = price.partition(".")
    return int(whole) * 100 + int(part.ljust(2, "0"))


def money(amount):
    return "%d.%02d" % divmod(amount, 100)


# ------------------------------------------------------------- the book

class Book:
    """The store, with the log lines that wait to be written."""

    def __init__(self, place):
        self.place = place
        self.next = 1
        self.items = {}
        self.pending = []

    @classmethod
    def load(cls, path):
        if not os.path.isfile(path):
            raise Problem("no store " + path)
        with open(path) as handle:
            data = json.load(handle)
        book = cls(data["place"])
        book.next = data["next"]
        book.items = data["items"]
        return book

    def save(self, store, log):
        items = {}
        for sku in sorted(self.items):
            item = dict(self.items[sku])
            item["tags"] = sorted(item["tags"])
            item["places"] = dict(sorted(item["places"].items()))
            items[sku] = item
        data = {"place": self.place, "next": self.next, "items": items}
        write_file(store, json.dumps(data, indent=2) + "\n")
        if self.pending:
            write_file(log, "".join(self.pending), "a")

    def item(self, sku):
        if sku not in self.items:
            raise Problem("no item " + sku)
        return self.items[sku]

    def total(self, sku):
        return sum(self.items[sku]["places"].values())

    def is_low(self, sku):
        return self.total(sku) < self.items[sku]["min"]

    def low_items(self):
        return {sku for sku in self.items if self.is_low(sku)}

    def change(self, kind, sku, place, difference, note):
        """Change one quantity; returns the line that reports it."""
        places = self.item(sku)["places"]
        before = places.get(place, 0)
        after = before + difference
        if after:
            places[place] = after
        else:
            places.pop(place, None)
        self.pending.append("%d\t%s\t%s\t%s\t%+d\t%d\t%s\n" % (
            self.next, kind, sku, place, difference, after, note))
        self.next += 1
        return "%s %s: %d -> %d" % (sku, place, before, after)

    def perform(self, movement):
        """Carry out a Movement; returns the lines that report it."""
        sku, quantity = movement.sku, movement.quantity
        place = movement.place or self.place
        have = self.item(sku)["places"].get(place, 0)
        if movement.kind in ("issue", "move") and have < quantity:
            raise Problem("only %d of %s in %s" % (have, sku, place))
        if movement.kind == "move" and place == movement.target:
            raise Problem("same place twice")
        difference = {"receive": quantity, "issue": -quantity,
                      "move": -quantity, "count": quantity - have
                      }[movement.kind]
        lines = [self.change(movement.kind, sku, place, difference,
                             movement.note)]
        if movement.kind == "move":
            lines.append(self.change("move", sku, movement.target, quantity,
                                     movement.note))
        return lines


class Movement:
    def __init__(self, kind, sku, quantity, place=None, target=None, note=""):
        self.kind = kind
        self.sku = sku
        self.quantity = quantity
        self.place = place
        self.target = target
        self.note = note


def write_file(path, text, mode="w"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, mode) as handle:
        handle.write(text)


def csv_line(fields):
    texts = []
    for field in map(str, fields):
        if "," in field or '"' in field:
            field = '"' + field.replace('"', '""') + '"'
        texts.append(field)
    return ",".join(texts) + "\n"


# ------------------------------------------------------- items commands

def init(args):
    if os.path.exists(args.store) and not args.force:
        raise Problem("there is a store already")
    Book(args.place).save(args.store, args.log)
    if os.path.exists(args.log):
        os.remove(args.log)
    print("created " + args.store)


def add(args):
    book = Book.load(args.store)
    if args.update:
        item = book.item(args.sku)
    elif args.sku in book.items:
        raise Problem("there is an item %s already" % args.sku)
    else:
        item = {"name": "", "unit": "pcs", "min": 0, "price": "0.00",
                "tags": [], "places": {}}
        book.items[args.sku] = item
    item["name"] = args.name
    if args.unit is not None:
        item["unit"] = args.unit
    if args.min is not None:
        item["min"] = args.min
    if args.price is not None:
        item["price"] = args.price
    if args.tag:
        item["tags"] = list(set(args.tag))
    book.save(args.store, args.log)
    print(("updated " if args.update else "added ") + args.sku)


def remove(args):
    book = Book.load(args.store)
    places = book.item(args.sku)["places"]
    if places and not args.force:
        raise Problem("%s is in stock" % args.sku)
    for place in sorted(places):
        book.change("remove", args.sku, place, -places[place], "")
    del book.items[args.sku]
    book.save(args.store, args.log)
    print("removed " + args.sku)


# ---------------------------------------------------- movement commands

def print_low(book, before):
    for sku in sorted(book.low_items() - before):
        print("low %s: %d of %d" % (sku, book.total(sku),
                                    book.items[sku]["min"]))


def single(args):
    """receive, issue, move and count"""
    book = Book.load(args.store)
    before = book.low_items()
    lines = book.perform(Movement(args.command, args.sku, args.quantity,
                                  args.at, args.to, args.note))
    book.save(args.store, args.log)
    for line in lines:
        print(line)
    print_low(book, before)


def parse_movement(line):
    """A Movement from a line of a movements file."""
    words = line.split()
    kind = words[0]
    fixed = 5 if kind == "move" else 4
    if kind not in ("receive", "issue", "move", "count") or len(words) < fixed:
        raise Problem("bad line")
    sku, quantity = words[1:3]
    places = [None if w == "-" else w for w in words[3:fixed]]
    if not SKU.fullmatch(sku) or not QUANTITY.fullmatch(quantity):
        raise Problem("bad line")
    if int(quantity) == 0 and kind != "count":
        raise Problem("bad quantity")
    if any(p is not None and not WORD.fullmatch(p) for p in places):
        raise Problem("bad place")
    return Movement(kind, sku, int(quantity), places[0],
                    places[1] if kind == "move" else None,
                    " ".join(words[fixed:]))


def read_lines(path):
    if path == "-":
        return sys.stdin.read().splitlines()
    try:
        with open(path) as handle:
            return handle.read().splitlines()
    except OSError:
        raise Problem("cannot read " + path)


def apply(args):
    book = Book.load(args.store)
    before = book.low_items()
    inputs = [(path, read_lines(path)) for path in args.file]
    applied = 0
    rejects = []
    for path, lines in inputs:
        for number, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                movement = parse_movement(line)
                if movement.kind == "move" and movement.target is None:
                    movement.target = book.place
                book.perform(movement)
                applied += 1
            except Problem as problem:
                where = "%s:%d: " % (path, number)
                if not args.keep_going:
                    raise Problem(where + str(problem))
                rejects.append(where + line + "\n")
    book.save(args.store, args.log)
    if args.rejects:
        write_file(args.rejects, "".join(rejects))
    print("applied %d, rejected %d" % (applied, len(rejects)))
    print_low(book, before)


# ------------------------------------------------------- report commands

def list_items(args):
    book = Book.load(args.store)
    rows = []
    for sku, item in sorted(book.items.items()):
        quantity = book.total(sku)
        if args.at is not None:
            quantity = item["places"].get(args.at, 0)
            if not quantity:
                continue
        if args.low and not book.is_low(sku):
            continue
        if not set(args.tag) <= set(item["tags"]):
            continue
        rows.append({"sku": sku, "name": item["name"], "quantity": quantity,
                     "unit": item["unit"],
                     "value": quantity * cents(item["price"])})
    rows.sort(key=lambda row: row[args.sort])
    if args.reverse:
        rows.reverse()
    total = sum(row["value"] for row in rows)
    for row in rows:
        row["value"] = money(row["value"])
    if args.format == "json":
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print("%(sku)s  %(name)s  %(quantity)d %(unit)s  %(value)s" % row)
        print("items %d, value %s" % (len(rows), money(total)))


def show_log(args):
    Book.load(args.store)
    lines = []
    if os.path.isfile(args.log):
        lines = read_lines(args.log)
    chosen = []
    for line in lines:
        kind, sku = line.split("\t")[1:3]
        if args.sku in (None, sku) and (not args.kind or kind in args.kind):
            chosen.append(line)
    if args.last is not None:
        chosen = chosen[max(0, len(chosen) - args.last):]
    for line in chosen:
        print(line)


def export(args):
    book = Book.load(args.store)
    if os.path.isfile(args.folder):
        raise Problem("not a folder: " + args.folder)
    texts = {}
    for sku, item in sorted(book.items.items()):
        for place, quantity in item["places"].items():
            name = place + ".csv"
            texts.setdefault(name, "sku,name,quantity,unit\n")
            texts[name] += csv_line([sku, item["name"], quantity,
                                     item["unit"]])
    orders = ["%s %d %s\n" % (sku, item["min"] - book.total(sku),
                              item["unit"])
              for sku, item in sorted(book.items.items()) if book.is_low(sku)]
    if orders:
        texts["orders.txt"] = "".join(orders)
    if os.path.isdir(args.folder):
        for name in sorted(os.listdir(args.folder)):
            path = args.folder + "/" + name
            old = name.endswith(".csv") or name == "orders.txt"
            if old and name not in texts and os.path.isfile(path):
                os.remove(path)
                print("deleted " + path)
    for name in sorted(texts):
        write_file(args.folder + "/" + name, texts[name])
        print("wrote %s/%s" % (args.folder, name))


# --------------------------------------------------------- command line

def matching(pattern, convert=str, least=None):
    def check(text):
        if not pattern.fullmatch(text):
            raise argparse.ArgumentTypeError("bad value " + text)
        value = convert(text)
        if least is not None and value < least:
            raise argparse.ArgumentTypeError("too small: " + text)
        return value
    return check


def parse(argv):
    sku = matching(SKU)
    word = matching(WORD)
    whole = matching(QUANTITY, int)
    parser = argparse.ArgumentParser(prog="stock", allow_abbrev=False)
    parser.add_argument("--store", default="stock.json")
    parser.add_argument("--log", default="stock.log")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, action):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.set_defaults(action=action)
        return sub

    sub = command("init", init)
    sub.add_argument("--place", type=word, default="main")
    sub.add_argument("--force", action="store_true")
    sub = command("add", add)
    sub.add_argument("sku", type=sku)
    sub.add_argument("name")
    sub.add_argument("--unit", type=word)
    sub.add_argument("--min", type=whole)
    sub.add_argument("--price",
                     type=matching(PRICE, lambda text: money(cents(text))))
    sub.add_argument("--tag", type=word, action="append", default=[])
    sub.add_argument("--update", action="store_true")
    sub = command("remove", remove)
    sub.add_argument("sku", type=sku)
    sub.add_argument("--force", action="store_true")
    for name in ("receive", "issue", "count", "move"):
        sub = command(name, single)
        sub.add_argument("sku", type=sku)
        sub.add_argument("quantity", type=matching(
            QUANTITY, int, 0 if name == "count" else 1))
        if name == "move":
            sub.add_argument("at", type=word)
            sub.add_argument("to", type=word)
        else:
            sub.add_argument("--at", type=word)
            sub.set_defaults(to=None)
        sub.add_argument("--note", default="")
    sub = command("apply", apply)
    sub.add_argument("file", nargs="+")
    sub.add_argument("--keep-going", action="store_true")
    sub.add_argument("--rejects")
    sub = command("list", list_items)
    sub.add_argument("--tag", type=word, action="append", default=[])
    sub.add_argument("--at", type=word)
    sub.add_argument("--low", action="store_true")
    sub.add_argument("--sort", choices=SORTS, default="sku")
    sub.add_argument("--reverse", action="store_true")
    sub.add_argument("--format", choices=("text", "json"), default="text")
    sub = command("log", show_log)
    sub.add_argument("--sku", type=sku)
    sub.add_argument("--kind", choices=KINDS, action="append")
    sub.add_argument("--last", type=whole)
    sub = command("export", export)
    sub.add_argument("folder")
    args = parser.parse_args(argv)
    if args.command == "apply" and args.rejects and not args.keep_going:
        parser.error("--rejects needs --keep-going")
    return args


def main():
    args = parse(sys.argv[1:])
    try:
        args.action(args)
    except Problem as problem:
        print("stock: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
