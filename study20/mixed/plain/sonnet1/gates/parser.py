"""Stage 1: turn the text of a design into modules, checking the form."""

from errors import DesignError
from lexer import Cursor, SyntaxFault, split_lines, tokenize
from model import Module, Part, Signal

COMPARISONS = ("==", "!=", "<=", ">=", "<", ">")
# Two-sided operators below comparisons, the loosest first.
LOOSE_LEVELS = ("|", "^", "&")


def parse_width(cursor):
    width = cursor.number()
    if not 1 <= width <= 64:
        raise SyntaxFault
    return width


def parse_expr(cursor, code):
    parse_level(cursor, code, 0)
    if cursor.accept("?"):
        parse_expr(cursor, code)
        cursor.expect(":")
        parse_expr(cursor, code)
        code.append(("cond",))


def parse_level(cursor, code, level):
    if level == len(LOOSE_LEVELS):
        parse_comparison(cursor, code)
        return
    symbol = LOOSE_LEVELS[level]
    parse_level(cursor, code, level + 1)
    while cursor.accept(symbol):
        parse_level(cursor, code, level + 1)
        code.append(("bin", symbol))


def parse_comparison(cursor, code):
    parse_sum(cursor, code)
    for symbol in COMPARISONS:
        if cursor.accept(symbol):
            parse_sum(cursor, code)
            code.append(("bin", symbol))
            return


def parse_sum(cursor, code):
    parse_unary(cursor, code)
    while True:
        for symbol in ("+", "-"):
            if cursor.accept(symbol):
                parse_unary(cursor, code)
                code.append(("bin", symbol))
                break
        else:
            return


def parse_unary(cursor, code):
    inversions = 0
    while cursor.accept("~"):
        inversions += 1
    parse_primary(cursor, code)
    code.extend([("not",)] * inversions)


def parse_primary(cursor, code):
    kind = cursor.peek()[0]
    if kind == "name":
        name = cursor.name()
        if cursor.accept("."):
            code.append(("part", name, cursor.name()))
        else:
            code.append(("ref", name))
        if cursor.accept("["):
            high = low = cursor.number()
            if cursor.accept(":"):
                low = cursor.number()
            cursor.expect("]")
            code.append(("slice", high, low))
    elif kind == "number":
        value = cursor.number()
        width = parse_width(cursor) if cursor.accept("'") else 1
        if value >> width:
            raise SyntaxFault
        code.append(("const", value, width))
    elif cursor.accept("{"):
        count = 0
        while True:
            parse_expr(cursor, code)
            count += 1
            if not cursor.accept(","):
                break
        cursor.expect("}")
        code.append(("cat", count))
    else:
        cursor.expect("(")
        parse_expr(cursor, code)
        cursor.expect(")")


def parse_whole_expr(cursor):
    code = []
    parse_expr(cursor, code)
    return code


def parse_declared(cursor):
    name = cursor.name()
    width = parse_width(cursor) if cursor.accept(":") else 1
    return name, width


def parse_statement(keyword, cursor, line):
    """Return the items declared by a statement inside a module."""
    if keyword == "input":
        items = []
        while True:
            name, width = parse_declared(cursor)
            items.append(Signal("input", name, width, line))
            if cursor.at_end():
                return items
    if keyword in ("output", "wire", "reg"):
        name, width = parse_declared(cursor)
        start = 0
        if keyword == "reg" and cursor.accept("@"):
            start = cursor.number()
            if start >> width:
                raise SyntaxFault
        cursor.expect("=")
        expr = parse_whole_expr(cursor)
        return [Signal(keyword, name, width, line, expr, start)]
    if keyword == "use":
        label = cursor.name()
        cursor.expect("=")
        module_name = cursor.name()
        cursor.expect("(")
        arguments = []
        if not cursor.accept(")"):
            while True:
                input_name = cursor.name()
                cursor.expect("=")
                arguments.append((input_name, parse_whole_expr(cursor)))
                if not cursor.accept(","):
                    break
            cursor.expect(")")
        return [Part(label, module_name, arguments, line)]
    raise SyntaxFault


def parse_design(text):
    modules = []
    current = None
    for line, content in enumerate(split_lines(text), 1):
        try:
            tokens = tokenize(content)
            if not tokens:
                continue
            cursor = Cursor(tokens)
            keyword = cursor.name()
            if keyword == "module" and current is None:
                current = Module(cursor.name(), line)
            elif keyword == "end" and current is not None:
                cursor.finish()
                modules.append(current)
                current = None
            elif current is not None:
                current.items.extend(parse_statement(keyword, cursor, line))
            else:
                raise SyntaxFault
            cursor.finish()
        except (SyntaxFault, RecursionError):
            raise DesignError(line)
    if current is not None:
        raise DesignError(current.line)
    if not modules:
        raise DesignError(1)
    return modules
