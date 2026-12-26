"""Parses a design file (stage 1, form)."""
from errors import DesignError, FormError
from expressions import parse_expr, parse_width
from lexer import NAME, Token, TokenReader, tokenize
from model import INPUT, OUTPUT, REG, WIRE, Connection, Design, Module, Part, Signal


def parse_optional_width(reader: TokenReader) -> int:
    if reader.accept(":"):
        return parse_width(reader)
    return 1


def parse_inputs(reader: TokenReader, module: Module, line: int) -> None:
    name = reader.name()
    module.signals.append(Signal(INPUT, name, parse_optional_width(reader), line))
    while not reader.at_end():
        name = reader.name()
        module.signals.append(Signal(INPUT, name, parse_optional_width(reader), line))


def parse_value_signal(kind: str, reader: TokenReader, module: Module, line: int) -> None:
    """An output, a wire or a register."""
    name = reader.name()
    signal = Signal(kind, name, parse_optional_width(reader), line)
    if kind == REG and reader.accept("@"):
        signal.start = reader.number()
        if signal.start >= 1 << signal.width:
            raise FormError()
    reader.expect("=")
    signal.expr = parse_expr(reader)
    module.signals.append(signal)


def parse_connection(reader: TokenReader) -> Connection:
    name = reader.name()
    reader.expect("=")
    return Connection(name, parse_expr(reader))


def parse_part(reader: TokenReader, module: Module, line: int) -> None:
    label = reader.name()
    reader.expect("=")
    used = reader.name()
    reader.expect("(")
    connections: list[Connection] = []
    if not reader.at_symbol(")"):
        connections.append(parse_connection(reader))
        while reader.accept(","):
            connections.append(parse_connection(reader))
    reader.expect(")")
    module.parts.append(Part(label, used, connections, line))


def parse_inner(tokens: list[Token], module: Module, line: int) -> None:
    """A statement inside a module, other than `end`."""
    reader = TokenReader(tokens)
    keyword = reader.name()
    if keyword == "input":
        parse_inputs(reader, module, line)
    elif keyword == "output":
        parse_value_signal(OUTPUT, reader, module, line)
    elif keyword == "wire":
        parse_value_signal(WIRE, reader, module, line)
    elif keyword == "reg":
        parse_value_signal(REG, reader, module, line)
    elif keyword == "use":
        parse_part(reader, module, line)
    else:
        raise FormError()
    reader.expect_end()


def parse_design(text: str) -> Design:
    """The design, or a DesignError for the first line without the right form."""
    design = Design()
    module = Module("", 0)
    inside = False
    faulty = 0  # the first faulty line so far
    line = 0
    for source in text.split("\n"):
        line += 1
        tokens = tokenize(source)
        if len(tokens) == 0:
            continue
        good = True
        keyword = tokens[0].text if tokens[0].kind == NAME else ""
        if inside and keyword == "end":
            good = len(tokens) == 1
            inside = False
            design.add(module)
        elif inside:
            try:
                parse_inner(tokens, module, line)
            except FormError:
                good = False
        elif keyword == "module":
            good = len(tokens) == 2 and tokens[1].kind == NAME
            module = Module(tokens[1].text if good else "", line)
            inside = True
        else:
            good = False
        if not good and faulty == 0:
            faulty = line
    if inside and (faulty == 0 or module.line < faulty):
        faulty = module.line
    if module.line == 0:
        faulty = 1
    if faulty > 0:
        raise DesignError(faulty)
    return design
