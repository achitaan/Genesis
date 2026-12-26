#!/usr/bin/env python3
"""stock: a small stock book kept in a JSON file, with a log of all changes."""
import json
import os
import re
import sys

SKU_RE = re.compile(r"[A-Z0-9][A-Z0-9-]*")
WORD_RE = re.compile(r"[a-z][a-z0-9_-]*")
NUMBER_RE = re.compile(r"[0-9]+")
PRICE_RE = re.compile(r"([0-9]+)(\.[0-9][0-9]?)?")

KINDS = ["receive", "issue", "move", "count", "remove"]
SORT_KEYS = ["sku", "name", "quantity", "value"]
MOVEMENTS = ["receive", "issue", "count", "move"]


class UsageError(Exception):
    pass


class StockError(Exception):
    pass


# ---- value checks -----------------------------------------------------------

def check_sku(text):
    if SKU_RE.fullmatch(text) is None:
        raise UsageError("bad SKU: " + text)
    return text


def check_word(text):
    """PLACE, UNIT and TAG share one form."""
    if WORD_RE.fullmatch(text) is None:
        raise UsageError("bad word: " + text)
    return text


def check_number(text):
    if NUMBER_RE.fullmatch(text) is None:
        raise UsageError("bad number: " + text)
    return int(text)


def check_quantity(kind, text):
    quantity = check_number(text)
    if quantity == 0 and kind != "count":
        raise UsageError("the quantity must not be 0")
    return quantity


def check_text(text):
    if "\t" in text or "\n" in text or "\r" in text:
        raise UsageError("tabs and line breaks are not allowed")
    return text


def parse_price(text):
    """A price in cents."""
    match = PRICE_RE.fullmatch(text)
    if match is None:
        raise UsageError("bad price: " + text)
    fraction = (match.group(2) or ".")[1:]
    return int(match.group(1)) * 100 + int((fraction + "00")[:2])


def money(cents):
    return "%d.%02d" % (cents // 100, cents % 100)


# ---- command line -----------------------------------------------------------

class Spec:
    def __init__(self, flags, options, fewest, most):
        self.flags = flags
        self.options = options
        self.fewest = fewest
        self.most = most


SPECS = {
    "init": Spec(["--force"], ["--place"], 0, 0),
    "add": Spec(["--update"], ["--unit", "--min", "--price", "--tag"], 2, 2),
    "remove": Spec(["--force"], [], 1, 1),
    "receive": Spec([], ["--at", "--note"], 2, 2),
    "issue": Spec([], ["--at", "--note"], 2, 2),
    "count": Spec([], ["--at", "--note"], 2, 2),
    "move": Spec([], ["--note"], 4, 4),
    "apply": Spec(["--keep-going"], ["--rejects"], 1, 1000000),
    "list": Spec(["--low", "--reverse"], ["--tag", "--at", "--sort", "--format"], 0, 0),
    "log": Spec([], ["--sku", "--kind", "--last"], 0, 0),
    "export": Spec([], [], 1, 1),
}


class Command:
    def __init__(self, name):
        self.name = name
        self.store_path = "stock.json"
        self.log_path = "stock.log"
        self.flags = set()
        self.options = {}
        self.args = []

    def last(self, option, default):
        if option in self.options:
            return self.options[option][-1]
        return default

    def all(self, option):
        if option in self.options:
            return self.options[option]
        return []


def option_value(argv, i):
    if i >= len(argv) or argv[i].startswith("-"):
        raise UsageError("missing value for " + argv[i - 1])
    return argv[i]


def parse_command(argv):
    store_path = "stock.json"
    log_path = "stock.log"
    i = 0
    while i < len(argv) and argv[i] in ("--store", "--log"):
        value = option_value(argv, i + 1)
        if argv[i] == "--store":
            store_path = value
        else:
            log_path = value
        i += 2
    if i >= len(argv) or argv[i] not in SPECS:
        raise UsageError("missing or unknown command")
    command = Command(argv[i])
    command.store_path = store_path
    command.log_path = log_path
    spec = SPECS[command.name]
    positions = []
    i += 1
    while i < len(argv):
        arg = argv[i]
        if arg in spec.flags:
            command.flags.add(arg)
        elif arg in spec.options:
            value = option_value(argv, i + 1)
            if arg not in command.options:
                command.options[arg] = []
            command.options[arg].append(value)
            i += 1
        elif arg.startswith("-") and not (arg == "-" and command.name == "apply"):
            raise UsageError("unknown option: " + arg)
        else:
            positions.append(i)
            command.args.append(arg)
        i += 1
    if not spec.fewest <= len(command.args) <= spec.most:
        raise UsageError("wrong number of arguments")
    if positions and positions[-1] - positions[0] != len(positions) - 1:
        raise UsageError("the arguments must stand together")
    return command


# ---- files ------------------------------------------------------------------

def read_text(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        raise StockError("cannot read " + path)
    return data.decode("utf-8", "surrogateescape")


def check_writable(path):
    """Fail early, before anything is changed, if path cannot be a file."""
    if os.path.isdir(path):
        raise StockError("is a folder: " + path)
    parent = os.path.dirname(path)
    while parent and not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if parent and not os.path.isdir(parent):
        raise StockError("not a folder: " + parent)


def make_parent(path):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def write_text(path, text):
    make_parent(path)
    with open(path, "wb") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def append_text(path, text):
    make_parent(path)
    with open(path, "ab") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


# ---- the store --------------------------------------------------------------

class Item:
    def __init__(self, name, unit, minimum, price, tags, places):
        self.name = name
        self.unit = unit
        self.minimum = minimum
        self.price = price
        self.tags = tags
        self.places = places

    def quantity(self):
        return sum(self.places.values())

    def is_low(self):
        return self.quantity() < self.minimum


class Store:
    def __init__(self, place, next_number):
        self.place = place
        self.next_number = next_number
        self.items = {}
        self.new_log_lines = []

    def item(self, sku):
        if sku not in self.items:
            raise StockError("no such SKU: " + sku)
        return self.items[sku]

    def log(self, kind, sku, place, difference, quantity, note):
        self.new_log_lines.append("%d\t%s\t%s\t%s\t%+d\t%d\t%s\n" % (
            self.next_number, kind, sku, place, difference, quantity, note))
        self.next_number += 1

    def set_quantity(self, kind, sku, place, quantity, note):
        """Change one quantity, log it and return the line to print."""
        item = self.items[sku]
        before = item.places.get(place, 0)
        if quantity > 0:
            item.places[place] = quantity
        elif place in item.places:
            del item.places[place]
        self.log(kind, sku, place, quantity - before, quantity, note)
        return "%s %s: %d -> %d" % (sku, place, before, quantity)


def load_store(path):
    if not os.path.isfile(path):
        raise StockError("the store is missing: " + path)
    data = json.loads(read_text(path))
    store = Store(str(data["place"]), int(data["next"]))
    for sku, entry in data["items"].items():
        tags = [str(tag) for tag in entry["tags"]]
        places = {}
        for place, quantity in entry["places"].items():
            places[str(place)] = int(quantity)
        store.items[str(sku)] = Item(str(entry["name"]), str(entry["unit"]), int(entry["min"]),
                                     parse_price(str(entry["price"])), tags, places)
    return store


def store_text(store):
    items = {}
    for sku in sorted(store.items):
        item = store.items[sku]
        places = {}
        for place in sorted(item.places):
            places[place] = item.places[place]
        items[sku] = {
            "name": item.name,
            "unit": item.unit,
            "min": item.minimum,
            "price": money(item.price),
            "tags": sorted(item.tags),
            "places": places,
        }
    data = {"place": store.place, "next": store.next_number, "items": items}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def save(store, command):
    """Write the store and add the new lines to the log."""
    check_writable(command.store_path)
    if store.new_log_lines:
        check_writable(command.log_path)
    write_text(command.store_path, store_text(store))
    if store.new_log_lines:
        append_text(command.log_path, "".join(store.new_log_lines))


def low_line(sku, item):
    return "low %s: %d of %d" % (sku, item.quantity(), item.minimum)


# ---- movements --------------------------------------------------------------

class Movement:
    def __init__(self, kind, sku, quantity, source, target, note):
        self.kind = kind
        self.sku = sku
        self.quantity = quantity
        self.source = source
        self.target = target
        self.note = note


def perform(store, movement):
    """Carry out one movement. Raises before changing anything if it cannot."""
    sku = movement.sku
    item = store.item(sku)
    place = movement.source
    have = item.places.get(place, 0)
    kind = movement.kind
    if kind == "receive":
        return [store.set_quantity(kind, sku, place, have + movement.quantity, movement.note)]
    if kind == "count":
        return [store.set_quantity(kind, sku, place, movement.quantity, movement.note)]
    if kind == "move" and place == movement.target:
        raise StockError("FROM and TO are the same")
    if movement.quantity > have:
        raise StockError("not enough of " + sku + " in " + place)
    lines = [store.set_quantity(kind, sku, place, have - movement.quantity, movement.note)]
    if kind == "move":
        there = item.places.get(movement.target, 0)
        lines.append(store.set_quantity(kind, sku, movement.target,
                                        there + movement.quantity, movement.note))
    return lines


# ---- commands ---------------------------------------------------------------

def run_init(command):
    place = check_word(command.last("--place", "main"))
    path = command.store_path
    if os.path.exists(path) and "--force" not in command.flags:
        raise StockError("the store exists: " + path)
    check_writable(path)
    if os.path.isdir(command.log_path):
        raise StockError("is a folder: " + command.log_path)
    write_text(path, store_text(Store(place, 1)))
    if os.path.isfile(command.log_path):
        os.remove(command.log_path)
    print("created " + path)


def run_add(command):
    sku = check_sku(command.args[0])
    name = check_text(command.args[1])
    unit = check_word(command.last("--unit", "pcs"))
    for value in command.all("--unit"):
        check_word(value)
    minimum = 0
    for value in command.all("--min"):
        minimum = check_number(value)
    price = 0
    for value in command.all("--price"):
        price = parse_price(value)
    tags = sorted(set([check_word(tag) for tag in command.all("--tag")]))

    store = load_store(command.store_path)
    if "--update" in command.flags:
        item = store.item(sku)
        item.name = name
        if "--unit" in command.options:
            item.unit = unit
        if "--min" in command.options:
            item.minimum = minimum
        if "--price" in command.options:
            item.price = price
        if "--tag" in command.options:
            item.tags = tags
        done = "updated "
    else:
        if sku in store.items:
            raise StockError("the SKU exists: " + sku)
        store.items[sku] = Item(name, unit, minimum, price, tags, {})
        done = "added "
    save(store, command)
    print(done + sku)


def run_remove(command):
    sku = check_sku(command.args[0])
    store = load_store(command.store_path)
    item = store.item(sku)
    if item.places and "--force" not in command.flags:
        raise StockError("there is still stock of " + sku)
    for place in sorted(item.places):
        store.set_quantity("remove", sku, place, 0, "")
    del store.items[sku]
    save(store, command)
    print("removed " + sku)


def run_movement(command):
    kind = command.name
    sku = check_sku(command.args[0])
    quantity = check_quantity(kind, command.args[1])
    for value in command.all("--at"):
        check_word(value)
    for value in command.all("--note"):
        check_text(value)
    note = command.last("--note", "")
    source = ""
    target = ""
    if kind == "move":
        source = check_word(command.args[2])
        target = check_word(command.args[3])

    store = load_store(command.store_path)
    if kind != "move":
        source = command.last("--at", store.place)
    item = store.item(sku)
    was_low = item.is_low()
    lines = perform(store, Movement(kind, sku, quantity, source, target, note))
    save(store, command)
    for line in lines:
        print(line)
    if item.is_low() and not was_low:
        print(low_line(sku, item))


def parse_movement(words, default_place):
    """The movement described by the words of a line of an apply file."""
    kind = words[0]
    if kind not in MOVEMENTS:
        raise UsageError("unknown movement: " + kind)
    fixed = 5 if kind == "move" else 4
    if len(words) < fixed:
        raise UsageError("too few words")
    sku = check_sku(words[1])
    quantity = check_quantity(kind, words[2])
    places = []
    for word in words[3:fixed]:
        places.append(default_place if word == "-" else check_word(word))
    note = check_text(" ".join(words[fixed:]))
    target = places[1] if kind == "move" else ""
    return Movement(kind, sku, quantity, places[0], target, note)


def run_apply(command):
    keep_going = "--keep-going" in command.flags
    rejects_path = command.last("--rejects", "")
    if "--rejects" in command.options and not keep_going:
        raise UsageError("--rejects needs --keep-going")
    if command.args.count("-") > 1:
        raise UsageError("stdin can be read only once")

    store = load_store(command.store_path)
    texts = []
    for path in command.args:
        if path == "-":
            texts.append(sys.stdin.read())
        else:
            texts.append(read_text(path))

    low_before = set()
    for sku, item in store.items.items():
        if item.is_low():
            low_before.add(sku)

    applied = 0
    rejects = []
    for path, text in zip(command.args, texts):
        for number, raw in enumerate(split_lines(text), 1):
            line = raw.strip(" ")
            if not line or line.startswith("#"):
                continue
            words = [word for word in line.split(" ") if word]
            try:
                perform(store, parse_movement(words, store.place))
                applied += 1
            except (UsageError, StockError) as error:
                where = "%s:%d: " % (path, number)
                if not keep_going:
                    raise StockError(where + str(error))
                rejects.append(where + line + "\n")

    if rejects_path:
        check_writable(rejects_path)
    save(store, command)
    if rejects_path:
        write_text(rejects_path, "".join(rejects))
    print("applied %d, rejected %d" % (applied, len(rejects)))
    for sku in sorted(store.items):
        if store.items[sku].is_low() and sku not in low_before:
            print(low_line(sku, store.items[sku]))


class Row:
    def __init__(self, sku, name, quantity, unit, value):
        self.sku = sku
        self.name = name
        self.quantity = quantity
        self.unit = unit
        self.value = value


def sort_rows(rows, key):
    """rows are already in SKU order, and sorting keeps the order of equals."""
    if key == "name":
        rows.sort(key=lambda row: row.name)
    elif key == "quantity":
        rows.sort(key=lambda row: row.quantity)
    elif key == "value":
        rows.sort(key=lambda row: row.value)


def run_list(command):
    tags = [check_word(tag) for tag in command.all("--tag")]
    for value in command.all("--at"):
        check_word(value)
    for value in command.all("--sort"):
        if value not in SORT_KEYS:
            raise UsageError("bad sort key: " + value)
    for value in command.all("--format"):
        if value not in ("text", "json"):
            raise UsageError("bad format: " + value)
    place = command.last("--at", "")

    store = load_store(command.store_path)
    rows = []
    for sku in sorted(store.items):
        item = store.items[sku]
        if any([tag not in item.tags for tag in tags]):
            continue
        if "--low" in command.flags and not item.is_low():
            continue
        if place and place not in item.places:
            continue
        quantity = item.places[place] if place else item.quantity()
        rows.append(Row(sku, item.name, quantity, item.unit, quantity * item.price))
    sort_rows(rows, command.last("--sort", "sku"))
    if "--reverse" in command.flags:
        rows.reverse()

    if command.last("--format", "text") == "json":
        objects = []
        for row in rows:
            objects.append({"sku": row.sku, "name": row.name, "quantity": row.quantity,
                            "unit": row.unit, "value": money(row.value)})
        print(json.dumps(objects, indent=2, ensure_ascii=False))
    else:
        total = 0
        for row in rows:
            total += row.value
            print("%s  %s  %d %s  %s" % (row.sku, row.name, row.quantity, row.unit, money(row.value)))
        print("items %d, value %s" % (len(rows), money(total)))


def run_log(command):
    skus = [check_sku(sku) for sku in command.all("--sku")]
    kinds = command.all("--kind")
    for kind in kinds:
        if kind not in KINDS:
            raise UsageError("bad kind: " + kind)
    last = -1
    for value in command.all("--last"):
        last = check_number(value)

    load_store(command.store_path)
    if not os.path.exists(command.log_path):
        return
    chosen = []
    for line in split_lines(read_text(command.log_path)):
        fields = line.split("\t")
        if skus and fields[2] != skus[-1]:
            continue
        if kinds and fields[1] not in kinds:
            continue
        chosen.append(line)
    if last >= 0:
        chosen = chosen[max(0, len(chosen) - last):]
    for line in chosen:
        print(line)


def csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def export_files(store):
    """The files of an export: name to text."""
    files = {}
    orders = []
    for sku in sorted(store.items):
        item = store.items[sku]
        for place, quantity in item.places.items():
            name = place + ".csv"
            if name not in files:
                files[name] = "sku,name,quantity,unit\n"
            files[name] += "%s,%s,%d,%s\n" % (sku, csv_field(item.name), quantity, item.unit)
        if item.is_low():
            orders.append("%s %d %s\n" % (sku, item.minimum - item.quantity(), item.unit))
    if orders:
        files["orders.txt"] = "".join(orders)
    return files


def run_export(command):
    folder = command.args[0]
    store = load_store(command.store_path)
    files = export_files(store)
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise StockError("not a folder: " + folder)
    for name in files:
        check_writable(os.path.join(folder, name))
    os.makedirs(folder, exist_ok=True)

    deleted = []
    for name in sorted(os.listdir(folder)):
        stale = (name.endswith(".csv") or name == "orders.txt") and name not in files
        if stale and os.path.isfile(os.path.join(folder, name)):
            deleted.append(name)
    for name in deleted:
        os.remove(os.path.join(folder, name))
    for name in sorted(files):
        write_text(os.path.join(folder, name), files[name])
    for name in deleted:
        print("deleted " + os.path.join(folder, name))
    for name in sorted(files):
        print("wrote " + os.path.join(folder, name))


def run(command):
    name = command.name
    if name == "init":
        run_init(command)
    elif name == "add":
        run_add(command)
    elif name == "remove":
        run_remove(command)
    elif name == "apply":
        run_apply(command)
    elif name == "list":
        run_list(command)
    elif name == "log":
        run_log(command)
    elif name == "export":
        run_export(command)
    else:
        run_movement(command)


def main():
    try:
        run(parse_command(sys.argv[1:]))
    except UsageError as error:
        print("stock: " + str(error), file=sys.stderr)
        return 2
    except (StockError, OSError) as error:
        print("stock: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
