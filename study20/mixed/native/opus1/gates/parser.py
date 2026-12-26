"""Stage 1 of a design: from text to modules, looking only at the form of each line."""
from design import (CHOOSE, CONST, INPUT, JOIN, NOT, OUTPUT, REG, SIGNAL, SLICE, WIRE,
                    Connection, Module, Op, Part, Signal, plain_op)
from errors import DesignError, FormError
from lexer import MAX_WIDTH, NUMBER, SYMBOL, TokenReader, fits, tokenize

COMPARE_LEVEL = 4
LEVELS = {
    "|": 1, "^": 2, "&": 3,
    "==": COMPARE_LEVEL, "!=": COMPARE_LEVEL, "<": COMPARE_LEVEL,
    "<=": COMPARE_LEVEL, ">": COMPARE_LEVEL, ">=": COMPARE_LEVEL,
    "+": 5, "-": 5,
}


def read_width(reader: TokenReader) -> int:
    width = reader.number()
    if width < 1 or width > MAX_WIDTH:
        raise FormError()
    return width


def read_optional_width(reader: TokenReader) -> int:
    if reader.accept(":"):
        return read_width(reader)
    return 1


def read_expr(reader: TokenReader, out: list[Op]) -> None:
    """EXPR with its lowest level, C ? A : B; adds the operations to out."""
    choices = 0
    read_binary(reader, out, 1)
    while reader.accept("?"):
        read_expr(reader, out)
        reader.expect(":")
        choices += 1
        read_binary(reader, out, 1)
    for _ in range(choices):
        out.append(plain_op(CHOOSE))


def operator_level(reader: TokenReader) -> int:
    """The level of the two-sided operator that comes next, 0 if there is none."""
    token = reader.peek()
    if token.kind == SYMBOL and token.text in LEVELS:
        return LEVELS[token.text]
    return 0


def read_binary(reader: TokenReader, out: list[Op], lowest: int) -> None:
    """Operands joined by operators that bind at least as strongly as the level lowest."""
    read_operand(reader, out)
    before = 0
    level = operator_level(reader)
    while level >= lowest:
        if level == COMPARE_LEVEL and before == COMPARE_LEVEL:
            raise FormError()
        symbol = reader.peek().text
        reader.expect(symbol)
        read_binary(reader, out, level + 1)
        out.append(plain_op(symbol))
        before = level
        level = operator_level(reader)


def read_operand(reader: TokenReader, out: list[Op]) -> None:
    inversions = 0
    while reader.accept("~"):
        inversions += 1
    if reader.accept("("):
        read_expr(reader, out)
        reader.expect(")")
    elif reader.accept("{"):
        read_expr(reader, out)
        while reader.accept(","):
            read_expr(reader, out)
            out.append(plain_op(JOIN))
        reader.expect("}")
    elif reader.peek().kind == NUMBER:
        read_constant(reader, out)
    else:
        read_signal(reader, out)
    for _ in range(inversions):
        out.append(plain_op(NOT))


def read_constant(reader: TokenReader, out: list[Op]) -> None:
    value = reader.number()
    width = 1
    if reader.accept("'"):
        width = read_width(reader)
    if not fits(value, width):
        raise FormError()
    out.append(Op(CONST, value, width, "", ""))


def read_signal(reader: TokenReader, out: list[Op]) -> None:
    label = ""
    name = reader.name()
    if reader.accept("."):
        label = name
        name = reader.name()
    out.append(Op(SIGNAL, 0, 0, label, name))
    if reader.accept("["):
        high = reader.number()
        low = high
        if reader.accept(":"):
            low = reader.number()
        reader.expect("]")
        out.append(Op(SLICE, high, low, "", ""))


def read_value(reader: TokenReader) -> list[Op]:
    """= EXPR"""
    reader.expect("=")
    expr: list[Op] = []
    read_expr(reader, expr)
    return expr


def read_inputs(reader: TokenReader, module: Module, line: int) -> None:
    more = True
    while more:
        name = reader.name()
        width = read_optional_width(reader)
        module.add_signal(Signal(INPUT, name, width, 0, [], line))
        more = not reader.at_end()


def read_driven(reader: TokenReader, module: Module, kind: str, line: int) -> None:
    """The rest of an output, wire or reg."""
    name = reader.name()
    width = read_optional_width(reader)
    start = 0
    if kind == REG and reader.accept("@"):
        start = reader.number()
        if not fits(start, width):
            raise FormError()
    module.add_signal(Signal(kind, name, width, start, read_value(reader), line))


def read_part(reader: TokenReader, module: Module, line: int) -> None:
    label = reader.name()
    reader.expect("=")
    module_name = reader.name()
    reader.expect("(")
    connections: list[Connection] = []
    if not reader.sees(")"):
        more = True
        while more:
            name = reader.name()
            connections.append(Connection(name, read_value(reader)))
            more = reader.accept(",")
    reader.expect(")")
    module.add_part(Part(label, module_name, connections, line))


class DesignParser:
    def __init__(self) -> None:
        self.modules: list[Module] = []
        self.inside = False

    def statement(self, reader: TokenReader, line: int) -> None:
        keyword = reader.name()
        if keyword == "module":
            if self.inside:
                raise FormError()
            self.modules.append(Module(reader.name(), line))
            self.inside = True
        elif not self.inside:
            raise FormError()
        else:
            module = self.modules[len(self.modules) - 1]
            if keyword == "input":
                read_inputs(reader, module, line)
            elif keyword == "output":
                read_driven(reader, module, OUTPUT, line)
            elif keyword == "wire":
                read_driven(reader, module, WIRE, line)
            elif keyword == "reg":
                read_driven(reader, module, REG, line)
            elif keyword == "use":
                read_part(reader, module, line)
            elif keyword == "end":
                self.inside = False
            else:
                raise FormError()
        reader.finish()


def parse_design(text: str) -> list[Module]:
    parser = DesignParser()
    for index, content in enumerate(text.split("\n")):
        line = index + 1
        try:
            tokens = tokenize(content)
            if len(tokens) > 0:
                parser.statement(TokenReader(tokens), line)
        except FormError:
            raise DesignError("in line " + str(line))
    if parser.inside:
        last = parser.modules[len(parser.modules) - 1]
        raise DesignError("in line " + str(last.line))
    if len(parser.modules) == 0:
        raise DesignError("in line 1")
    return parser.modules
