"""Stage 1 of the design errors: the form of each line."""
import expressions
from errors import DesignError
from lexer import BadLine, Stream, lines, tokenize
from model import Module, Part, Signal


def _width(stream):
    if not stream.accept(":"):
        return 1
    width = stream.number()
    if not 1 <= width <= 64:
        raise BadLine
    return width


def _inputs(stream, line):
    signals = []
    while True:
        name = stream.name()
        signals.append(Signal("input", name, _width(stream), line))
        if stream.at_end():
            return signals


def _definition(kind, stream, line):
    name = stream.name()
    signal = Signal(kind, name, _width(stream), line)
    if kind == "reg" and stream.accept("@"):
        signal.start = stream.number()
        if signal.start >> signal.width:
            raise BadLine
    stream.expect("=")
    signal.expr = expressions.parse(stream)
    return [signal]


def _use(stream, line):
    label = stream.name()
    stream.expect("=")
    module_name = stream.name()
    stream.expect("(")
    arguments = []
    if not stream.accept(")"):
        while True:
            name = stream.name()
            stream.expect("=")
            arguments.append((name, expressions.parse(stream)))
            if not stream.accept(","):
                break
        stream.expect(")")
    return [Part(label, module_name, arguments, line)]


def _statement(stream, line):
    keyword = stream.name()
    if keyword == "input":
        return _inputs(stream, line)
    if keyword in ("output", "wire", "reg"):
        return _definition(keyword, stream, line)
    if keyword == "use":
        return _use(stream, line)
    raise BadLine


def parse_design(text):
    modules = []
    current = None
    for number, content in lines(text):
        try:
            stream = Stream(tokenize(content))
            first = stream.tokens[0] if stream.tokens else None
            if current is None:
                if first != ("name", "module"):
                    raise BadLine
                stream.name()
                current = Module(stream.name(), number)
            elif first == ("name", "end"):
                stream.name()
                current.end_line = number
                modules.append(current)
                current = None
            else:
                current.items.extend(_statement(stream, number))
            stream.end()
        except BadLine:
            raise DesignError(number)
    if current is not None:
        raise DesignError(current.line)
    if not modules:
        raise DesignError(1)
    return modules
