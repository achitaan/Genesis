"""Defaults that name module constants, used by objects made inside functions."""
from dataclasses import dataclass, field

WIDTH = 60
NAMES = ("a", "b")


@dataclass
class Page:
    width: int = WIDTH
    names: tuple = NAMES
    blocks: list = field(default_factory=list)


class Tools:
    def __init__(self):
        self.page = Page()

    @staticmethod
    def check(value, line):
        if type(value) is not bool:
            raise ValueError(f"line {line}")
        return value


def main():
    print(Tools().page, Tools.check(True, 1))
    values = [True, 3]
    for v in values:
        try:
            print(Tools.check(v, 2))
        except ValueError as e:
            print(e)


main()
