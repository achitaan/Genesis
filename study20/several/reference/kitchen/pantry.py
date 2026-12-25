"""What is in the house: amounts by (item, kind), kept in a text file."""

from amounts import SMALL_UNIT, BadAmount, entry_order, parse_entry
from errors import broken
from textfiles import read_lines, write_text


class Pantry:
    def __init__(self, path):
        self.path = path
        self.amounts = {}
        for number, line in read_lines(path, optional=True):
            try:
                self.add(*parse_entry(line))
            except BadAmount:
                raise broken(path, number)

    def add(self, key, amount):
        self.amounts[key] = self.amounts.get(key, 0) + amount

    def shortage(self, needed):
        """The part of `needed` that is not in the pantry."""
        short = {key: amount - self.amounts.get(key, 0) for key, amount in needed.items()}
        return {key: amount for key, amount in short.items() if amount > 0}

    def take(self, needed):
        for key, amount in needed.items():
            self.amounts[key] -= amount

    def entries(self):
        """(item, kind, amount) of everything in the house, sorted."""
        keys = sorted((key for key in self.amounts if self.amounts[key]), key=entry_order)
        return [(item, kind, self.amounts[item, kind]) for item, kind in keys]

    def save(self):
        lines = []
        for item, kind, amount in self.entries():
            words = [str(amount), SMALL_UNIT[kind], item]
            lines.append(" ".join(word for word in words if word) + "\n")
        write_text(self.path, "".join(lines))
