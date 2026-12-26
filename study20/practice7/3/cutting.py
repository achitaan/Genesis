#!/usr/bin/env python3
# Cutting plan for a joinery shop.
#
# Rectangular parts are cut from standard boards with a saw that can only make
# straight cuts right across a piece (guillotine cuts). Several rules of thumb
# are tried and the plan with the least waste is kept.
#
# Input records, fields separated by commas:
#   board, <name>, <length>, <width>, <price>, <how many, or *>
#   part, <name>, <length>, <width>, <count>[, grain]
#   kerf, <width of the saw cut>
#   trim, <margin cut off every edge of a board>
#   draw, <millimetres per character>
# "grain" means the part may not be turned.

import csv
import io
import itertools
import string
import sys
from collections import Counter, OrderedDict


class Shop:
    def __init__(self):
        self.boards = OrderedDict()
        self.parts = OrderedDict()
        self.kerf = 0
        self.trim = 0
        self.scale = None


class Piece:
    """One part to be cut; copies of a part share the name and letter."""

    def __init__(self, name, letter, length, width, may_turn):
        self.name = name
        self.letter = letter
        self.length = length
        self.width = width
        self.may_turn = may_turn

    def shapes(self):
        yield self.length, self.width
        if self.may_turn and self.length != self.width:
            yield self.width, self.length


class Sheet:
    """A board being cut: placed pieces and the free rectangles that are left."""

    def __init__(self, name, length, width, price, trim):
        self.name, self.length, self.width, self.price = name, length, width, price
        self.placed = []        # (piece, x, y, length, width)
        self.free = [(trim, trim, length - 2 * trim, width - 2 * trim)]

    def candidates(self, piece):
        for index, (x, y, free_l, free_w) in enumerate(self.free):
            for l, w in piece.shapes():
                if l <= free_l and w <= free_w:
                    yield index, l, w, free_l - l, free_w - w

    def place(self, piece, index, l, w, kerf, split):
        x, y, free_l, free_w = self.free.pop(index)
        self.placed.append((piece, x, y, l, w))
        right, above = free_l - l - kerf, free_w - w - kerf
        # The first cut goes either right along the board or right across it.
        if split(l, w, free_l, free_w):
            rests = [(x + l + kerf, y, right, w), (x, y + w + kerf, free_l, above)]
        else:
            rests = [(x + l + kerf, y, right, free_w), (x, y + w + kerf, l, above)]
        self.free += [r for r in rests if r[2] > 0 and r[3] > 0]

    @property
    def area(self):
        return self.length * self.width

    @property
    def used(self):
        return sum(l * w for _, _, _, l, w in self.placed)

    def biggest_offcut(self):
        return max(self.free, key=lambda f: (f[2] * f[3], f), default=None)


# Orders in which to take the pieces, ways to choose a free rectangle, and
# ways to split what remains.
ORDERS = {
    "area": lambda p: (-p.length * p.width, -max(p.length, p.width), p.name),
    "long side": lambda p: (-max(p.length, p.width), -min(p.length, p.width), p.name),
    "short side": lambda p: (-min(p.length, p.width), -max(p.length, p.width), p.name),
    "outline": lambda p: (-(p.length + p.width), -p.length, p.name),
}
FITS = {
    "tight side": lambda dl, dw, l, w: (min(dl, dw), max(dl, dw)),
    "tight length": lambda dl, dw, l, w: (dl, dw),
    "small rest": lambda dl, dw, l, w: ((l + dl) * (w + dw) - l * w, min(dl, dw)),
}
SPLITS = {
    "along": lambda l, w, fl, fw: True,
    "across": lambda l, w, fl, fw: False,
    "short rest": lambda l, w, fl, fw: fl - l < fw - w,
    "long rest": lambda l, w, fl, fw: fl - l >= fw - w,
}


def fill(shop, pieces, board_order, fit, split):
    """Return (sheets, pieces left over)."""
    stock = {name: board["count"] for name, board in shop.boards.items()}
    sheets, left = [], []
    for piece in pieces:
        best = None
        for number, sheet in enumerate(sheets):
            for index, l, w, dl, dw in sheet.candidates(piece):
                rank = fit(dl, dw, l, w), number, index
                if best is None or rank < best[0]:
                    best = rank, sheet, index, l, w
        if best is None:
            sheet = open_sheet(shop, stock, board_order, piece)
            if sheet is None:
                left.append(piece)
                continue
            sheets.append(sheet)
            options = [(fit(dl, dw, l, w), index, l, w)
                       for index, l, w, dl, dw in sheet.candidates(piece)]
            _, index, l, w = min(options)
        else:
            _, sheet, index, l, w = best
        sheet.place(piece, index, l, w, shop.kerf, split)
    return sheets, left


def open_sheet(shop, stock, board_order, piece):
    for name in board_order:
        board = shop.boards[name]
        if stock[name] == 0:
            continue
        sheet = Sheet(name, board["length"], board["width"], board["price"], shop.trim)
        if any(sheet.candidates(piece)):
            if stock[name] is not None:
                stock[name] -= 1
            return sheet
    return None


def shrink(shop, sheets):
    """Swap each sheet for the cheapest unused board type that holds its pieces."""
    in_use = Counter(sheet.name for sheet in sheets)
    for position, sheet in enumerate(sheets):
        reach_l = max(x + l for _, x, _, l, _ in sheet.placed) + shop.trim
        reach_w = max(y + w for _, _, y, _, w in sheet.placed) + shop.trim
        for name, board in sorted(shop.boards.items(), key=lambda kv: kv[1]["price"]):
            if board["price"] >= sheet.price:
                break
            spare = board["count"] is None or in_use[name] < board["count"]
            if spare and reach_l <= board["length"] and reach_w <= board["width"]:
                smaller = Sheet(name, board["length"], board["width"], board["price"],
                                shop.trim)
                smaller.placed = sheet.placed
                smaller.free = [clipped for clipped in
                                (clip(f, smaller, shop.trim) for f in sheet.free) if clipped]
                in_use[sheet.name] -= 1
                in_use[name] += 1
                sheets[position] = smaller
                break


def clip(rect, sheet, trim):
    x, y, l, w = rect
    l = min(l, sheet.length - trim - x)
    w = min(w, sheet.width - trim - y)
    return (x, y, l, w) if l > 0 and w > 0 else None


def best_plan(shop, pieces):
    def by_price(name):
        board = shop.boards[name]
        return board["price"] / (board["length"] * board["width"]), name

    def by_size(name):
        board = shop.boards[name]
        return -board["length"] * board["width"], name

    board_orders = [sorted(shop.boards, key=by_price), sorted(shop.boards, key=by_size)]
    best = None
    tried = 0
    for order, fit, split in itertools.product(ORDERS, FITS, SPLITS):
        queue = sorted(pieces, key=ORDERS[order])
        for boards in board_orders:
            tried += 1
            sheets, left = fill(shop, queue, boards, FITS[fit], SPLITS[split])
            shrink(shop, sheets)
            cost = sum(s.price for s in sheets)
            offcut = max((f[2] * f[3] for s in sheets for f in s.free), default=0)
            rank = sum(p.length * p.width for p in left), cost, len(sheets), -offcut
            if best is None or rank < best[0]:
                best = rank, sheets, left, f"{order} / {fit} / {split}"
    return best[1], best[2], best[3], tried


def draw(sheet, scale):
    columns, rows = -(-sheet.length // scale), -(-sheet.width // scale)
    canvas = [["."] * columns for _ in range(rows)]
    for piece, x, y, l, w in sheet.placed:
        for r in range(y // scale, max(y // scale + 1, (y + w) // scale)):
            for c in range(x // scale, max(x // scale + 1, (x + l) // scale)):
                canvas[r][c] = piece.letter
    for row in reversed(canvas):
        yield "".join(row)


# ---------------------------------------------------------------- input

def size(text):
    value = int(text)
    if value <= 0:
        raise ValueError(f"{value} is not a positive size")
    return value


def read_record(shop, kind, fields):
    if kind == "board":
        name, length, width, price, count = fields
        if name in shop.boards:
            raise ValueError(f"board {name} is listed twice")
        shop.boards[name] = {
            "length": size(length), "width": size(width),
            "price": round(float(price) * 100),
            "count": None if count == "*" else size(count),
        }
    elif kind == "part":
        name, length, width, count, *rest = fields
        if rest not in ([], ["grain"]):
            raise ValueError("only the word grain may follow the count")
        if name in shop.parts:
            raise ValueError(f"part {name} is listed twice")
        shop.parts[name] = size(length), size(width), size(count), not rest
    elif kind in ("kerf", "trim", "draw"):
        value, = map(int, fields)
        if value < 0 or (kind == "draw" and value == 0):
            raise ValueError(f"{kind} cannot be {value}")
        setattr(shop, "scale" if kind == "draw" else kind, value)
    else:
        raise ValueError(f"unknown record {kind!r}")


def read_shop(text):
    shop = Shop()
    reader = csv.reader(io.StringIO(text), skipinitialspace=True)
    for row in reader:
        row = [field.strip() for field in row]
        if not any(row) or row[0].startswith("#"):
            continue
        try:
            read_record(shop, row[0].lower(), row[1:])
        except ValueError as error:
            reason = str(error)
            if "unpack" in reason:
                reason = "wrong number of fields"
            elif "invalid literal" in reason or "convert" in reason:
                reason = "a number was expected"
            print(f"line {reader.line_num} skipped: {reason}")
    return shop


def make_pieces(shop):
    letters = itertools.cycle(string.ascii_uppercase + string.ascii_lowercase)
    for (name, (length, width, count, may_turn)), letter in zip(shop.parts.items(), letters):
        for _ in range(count):
            yield Piece(name, letter, length, width, may_turn)


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def report(shop, sheets, left, rule, tried):
    print(f"Best of {tried} plans: {rule}")
    for number, sheet in enumerate(sheets, 1):
        print(f"\nBoard {number}: {sheet.name} {sheet.length} x {sheet.width}, "
              f"{money(sheet.price)}, {100 * sheet.used / sheet.area:.1f}% used")
        for piece, x, y, l, w in sheet.placed:
            turned = " turned" if (l, w) != (piece.length, piece.width) else ""
            print(f"  {piece.letter} {piece.name:<10} {l:>5} x {w:<5} at {x},{y}{turned}")
        offcut = sheet.biggest_offcut()
        if offcut:
            print("  largest offcut {2} x {3} at {0},{1}".format(*offcut))
        if shop.scale:
            for line in draw(sheet, shop.scale):
                print("  |" + line + "|")
    print()
    used = sum(sheet.used for sheet in sheets)
    area = sum(sheet.area for sheet in sheets)
    names = Counter(sheet.name for sheet in sheets)
    print("Boards:", ", ".join(f"{n} {name}" for name, n in sorted(names.items())) or "none")
    if sheets:
        print(f"Cost: {money(sum(s.price for s in sheets))}, waste {1 - used / area:.1%}")
    for name, count in Counter(piece.name for piece in left).items():
        print(f"No room for {count} x {name}")


def main():
    shop = read_shop(sys.stdin.read())
    if not shop.boards or not shop.parts:
        sys.exit("nothing to do: boards and parts are both needed")
    report(shop, *best_plan(shop, list(make_pieces(shop))))


if __name__ == "__main__":
    main()
