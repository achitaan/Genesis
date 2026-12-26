"""Stage 1 of checking a design: the form of every line."""

from errors import DesignError, SyntaxFault
from expression import ExpressionParser
from lexer import Cursor, tokenize
from model import Argument, Module, Part, Signal


def parse_width(cursor: Cursor) -> int:
    width = 1
    if cursor.accept(":"):
        width = cursor.number()
        if width < 1 or width > 64:
            raise SyntaxFault()
    return width


def parse_inputs(cursor: Cursor, module: Module, line: int) -> None:
    while True:
        name = cursor.name()
        module.signals.append(Signal("input", name, parse_width(cursor), line))
        if cursor.done():
            return


def parse_definition(cursor: Cursor, kind: str, module: Module, line: int) -> None:
    name = cursor.name()
    signal = Signal(kind, name, parse_width(cursor), line)
    if kind == "reg" and cursor.accept("@"):
        signal.start = cursor.number()
        if signal.start >= (1 << signal.width):
            raise SyntaxFault()
    cursor.expect("=")
    signal.code = ExpressionParser(cursor).parse()
    module.signals.append(signal)


def parse_use(cursor: Cursor, module: Module, line: int) -> None:
    label = cursor.name()
    cursor.expect("=")
    part = Part(label, cursor.name(), line)
    cursor.expect("(")
    if not cursor.accept(")"):
        while True:
            name = cursor.name()
            cursor.expect("=")
            part.arguments.append(Argument(name, ExpressionParser(cursor).parse()))
            if not cursor.accept(","):
                break
        cursor.expect(")")
    module.parts.append(part)


def parse_statement(cursor: Cursor, module: Module, line: int) -> None:
    """A statement that may only stand inside a module."""
    keyword = cursor.name()
    if keyword == "input":
        parse_inputs(cursor, module, line)
    elif keyword == "output" or keyword == "wire" or keyword == "reg":
        parse_definition(cursor, keyword, module, line)
    elif keyword == "use":
        parse_use(cursor, module, line)
    else:
        raise SyntaxFault()


def parse_design(text: str) -> list[Module]:
    modules: list[Module] = []
    open_module = Module("", 0)
    inside = False
    lines = text.split("\n")
    for index in range(len(lines)):
        number = index + 1
        try:
            tokens = tokenize(lines[index])
            if len(tokens) == 0:
                continue
            cursor = Cursor(tokens)
            keyword = tokens[0].text
            if not inside:
                if keyword != "module":
                    raise SyntaxFault()
                cursor.name()
                open_module = Module(cursor.name(), number)
                inside = True
            elif keyword == "end":
                cursor.name()
                modules.append(open_module)
                inside = False
            else:
                parse_statement(cursor, open_module, number)
            cursor.finish()
        except SyntaxFault:
            raise DesignError(number)
    if inside:
        raise DesignError(open_module.line)
    if len(modules) == 0:
        raise DesignError(1)
    return modules
