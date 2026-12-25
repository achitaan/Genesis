"""The pantry: what is in the house."""
from kitchenlib import amounts
from kitchenlib.errors import file_error
from kitchenlib.errors import impossible
from kitchenlib.source import exists
from kitchenlib.source import read_lines


def load_pantry(path):
    """A dict from entry key to exact quantity."""
    stock = {}
    if not exists(path):
        return stock
    for number, line in read_lines(path):
        found = amounts.parse_amount_item(line.split(" "))
        if found is None:
            raise file_error(path, number)
        amount, item = found
        add_to(stock, (item.lower(), amount.kind), amount.value)
    return stock


def add_to(stock, key, value):
    if key in stock:
        stock[key] = stock[key] + value
    else:
        stock[key] = value


def save_pantry(path, stock):
    lines = []
    for key in sorted(stock.keys()):
        if stock[key] > 0:
            lines.append(amounts.exact_line(key, stock[key]) + "\n")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join(lines))
    except OSError:
        raise impossible("cannot write " + path)


def missing_from(stock, needed):
    """The part of `needed` that the stock does not cover."""
    missing = {}
    for key in needed:
        have = stock.get(key, 0)
        if needed[key] > have:
            missing[key] = needed[key] - have
    return missing
