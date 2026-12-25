"""What a command found: the text form, the other forms and the status."""

from formats import Field


class Report:
    def __init__(self, keys: list[str]):
        self.keys = keys
        self.text: list[str] = []
        self.rows: list[list[Field]] = []
        self.status = 0
