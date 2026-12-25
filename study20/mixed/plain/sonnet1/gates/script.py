"""Reading a test script for a chosen module."""

from errors import ScriptError
from lexer import Cursor, SyntaxFault, split_lines, tokenize


class Signal:
    def __init__(self, labels, name, width):
        self.labels = labels
        self.name = name
        self.width = width
        self.text = ".".join(labels + (name,))


def read_signal(module, cursor):
    words = [cursor.name()]
    while cursor.accept("."):
        words.append(cursor.name())
    for label in words[:-1]:
        part = module.names.get(label)
        if part is None or part.kind != "part":
            raise SyntaxFault
        module = part.module
    signal = module.names.get(words[-1])
    if signal is None or signal.kind == "part":
        raise SyntaxFault
    return Signal(tuple(words[:-1]), signal.name, signal.width)


def read_value(cursor, width):
    cursor.expect("=")
    value = cursor.number()
    if value >> width:
        raise SyntaxFault
    return value


def parse_script(text, module):
    """Return (watched signals, list of statements)."""
    watched = []
    seen = set()
    statements = []
    for line, content in enumerate(split_lines(text), 1):
        try:
            tokens = tokenize(content)
            if not tokens:
                continue
            cursor = Cursor(tokens)
            keyword = cursor.name()
            if keyword == "watch" and not statements:
                while True:
                    signal = read_signal(module, cursor)
                    if signal.text in seen:
                        raise SyntaxFault
                    seen.add(signal.text)
                    watched.append(signal)
                    if cursor.at_end():
                        break
            elif keyword == "set":
                values = []
                while True:
                    name = cursor.name()
                    item = module.names.get(name)
                    if item is None or item.kind != "input":
                        raise SyntaxFault
                    values.append((name, read_value(cursor, item.width)))
                    if cursor.at_end():
                        break
                statements.append(("set", line, values))
            elif keyword == "step":
                count = 1 if cursor.at_end() else cursor.number()
                if not 1 <= count <= 1000000:
                    raise SyntaxFault
                statements.append(("step", line, count))
            elif keyword == "expect":
                values = []
                while True:
                    signal = read_signal(module, cursor)
                    values.append((signal, read_value(cursor, signal.width)))
                    if cursor.at_end():
                        break
                statements.append(("expect", line, values))
            else:
                raise SyntaxFault
            cursor.finish()
        except SyntaxFault:
            raise ScriptError(line)
    if not watched:
        for signal in module.signals("input") + module.signals("output"):
            watched.append(Signal((), signal.name, signal.width))
    return watched, statements
