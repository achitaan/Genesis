"""The pantry file."""
import os
from fractions import Fraction

from data.amounts import exact_text, read_amount
from data.entries import add_to, entry_key, item_of, kind_of
from data.files import FileProblem, read_lines
from data.words import is_name


def load_pantry(path: str) -> dict[str, Fraction]:
    stock: dict[str, Fraction] = {}
    if not os.path.exists(path):
        return stock
    for line in read_lines(path):
        words = line.text.split(" ")
        amount = read_amount(words)
        item = " ".join(words[amount.used:])
        if amount.used == 0 or not is_name(item):
            raise FileProblem(path, line.number)
        add_to(stock, entry_key(item, amount.kind), amount.value)
    return stock


def save_pantry(path: str, stock: dict[str, Fraction]) -> None:
    text = ""
    for key in sorted(stock.keys()):
        if stock[key] > 0:
            text += exact_text(stock[key], kind_of(key)) + " " + item_of(key) + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
