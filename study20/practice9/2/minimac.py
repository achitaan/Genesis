"""minimac: a line-oriented macro processor.

Lines beginning with "%" are directives; all other lines are copied to the
output after macro references of the form $name or $name(a, b) are expanded.
"""
import ast
import operator
import re
import string
import sys
from collections import ChainMap

MAX_DEPTH = 40
MAX_OUTPUT = 500
NAME_START = string.ascii_letters + "_"
NAME_CHARS = NAME_START + string.digits

BINARY_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
COMPARE_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


class MacroError(Exception):
    pass


class Macro:
    def __init__(self, name, params, body, variadic=False):
        self.name = name
        self.params = params
        self.body = body
        self.variadic = variadic

    def bind(self, args):
        fixed = len(self.params) - (1 if self.variadic else 0)
        if len(args) < fixed or (not self.variadic and len(args) > fixed):
            raise MacroError(f"{self.name} expects {fixed} argument(s), got {len(args)}")
        bound = dict(zip(self.params[:fixed], args))
        if self.variadic:
            bound[self.params[-1]] = ", ".join(args[fixed:])
        return bound


def calculate(text):
    """Evaluate integer arithmetic and comparisons without using eval."""
    def visit(node):
        match node:
            case ast.Constant(value=int() | str() as value):
                return value
            case ast.UnaryOp(op=ast.USub(), operand=inner):
                return -visit(inner)
            case ast.UnaryOp(op=ast.Not(), operand=inner):
                return int(not visit(inner))
            case ast.BinOp(left=left, op=op, right=right) if type(op) in BINARY_OPS:
                a, b = visit(left), visit(right)
                if not (isinstance(a, int) and isinstance(b, int)):
                    raise MacroError(f"arithmetic on text in {text!r}")
                return BINARY_OPS[type(op)](a, b)
            case ast.Compare(left=left, ops=[op], comparators=[right]) if type(op) in COMPARE_OPS:
                return int(COMPARE_OPS[type(op)](visit(left), visit(right)))
            case ast.BoolOp(op=ast.And(), values=values):
                return int(all(visit(v) for v in values))
            case ast.BoolOp(op=ast.Or(), values=values):
                return int(any(visit(v) for v in values))
        raise MacroError(f"unsupported expression {text!r}")

    try:
        return visit(ast.parse(text.strip(), mode="eval").body)
    except SyntaxError:
        raise MacroError(f"cannot parse expression {text!r}") from None
    except ZeroDivisionError:
        raise MacroError("division by zero") from None
    except TypeError:
        raise MacroError(f"type mismatch in {text!r}") from None


def read_name(text, start):
    end = start
    if end < len(text) and text[end] in NAME_START:
        while end < len(text) and text[end] in NAME_CHARS:
            end += 1
    return text[start:end], end


def read_arguments(text, start):
    """Split the parenthesised list opening at text[start] on top-level commas."""
    depth, quoted = 0, False
    args, current = [], []
    for i in range(start, len(text)):
        ch = text[i]
        if ch == '"':
            quoted = not quoted
        if not quoted:
            if ch == "(":
                depth += 1
                if depth == 1:
                    continue
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    args.append("".join(current).strip())
                    return ([] if args == [""] else args), i + 1
            elif ch == "," and depth == 1:
                args.append("".join(current).strip())
                current = []
                continue
        current.append(ch)
    raise MacroError("unbalanced parentheses in macro call")


class Processor:
    def __init__(self):
        self.macros = {}
        self.output = []
        self.errors = []
        self.variables = ChainMap({})
        self.builtins = {
            "upper": lambda s: s.upper(),
            "lower": lambda s: s.lower(),
            "len": lambda s: str(len(s)),
            "eval": lambda s: str(calculate(s)),
            "repeat": self.repeat,
            "quote": lambda s: f'"{s}"',
        }

    def repeat(self, text, count):
        times = calculate(count)
        if not isinstance(times, int) or not 0 <= times <= 200:
            raise MacroError(f"bad repeat count {count!r}")
        return text * times

    def expand(self, text, depth=0):
        if depth > MAX_DEPTH:
            raise MacroError("expansion too deep (recursive macro?)")
        pieces = []
        i = 0
        while (at := text.find("$", i)) >= 0:
            pieces.append(text[i:at])
            if text.startswith("$$", at):
                pieces.append("$")
                i = at + 2
                continue
            braced = text.startswith("${", at)
            name, i = read_name(text, at + (2 if braced else 1))
            if braced:
                if not name or not text.startswith("}", i):
                    raise MacroError("malformed ${...}")
                i += 1
            if not name:
                pieces.append("$")
                continue
            args = None
            if not braced and text.startswith("(", i):
                args, i = read_arguments(text, i)
                args = [self.expand(a, depth + 1) for a in args]
            pieces.append(self.invoke(name, args, depth))
        pieces.append(text[i:])
        return "".join(pieces)

    def invoke(self, name, args, depth):
        if args is None and name in self.variables:
            return self.variables[name]
        if name in self.macros:
            macro = self.macros[name]
            self.variables = self.variables.new_child(macro.bind(args or []))
            try:
                return "\n".join(self.expand(line, depth + 1) for line in macro.body)
            finally:
                self.variables = self.variables.parents
        if name in self.builtins:
            function = self.builtins[name]
            expected = function.__code__.co_argcount - (name == "repeat")
            if len(args or []) != expected:
                raise MacroError(f"{name} expects {expected} argument(s)")
            return function(*args)
        raise MacroError(f"undefined macro or variable ${name}")

    def emit(self, text):
        if len(self.output) >= MAX_OUTPUT:
            raise SystemExit("output limit exceeded")
        self.output.extend(text.split("\n"))

    def report(self, number, message):
        self.errors.append(f"line {number}: {message}")

    def block(self, lines, start, opener, closer):
        """Return the index of the closer matching the opener at lines[start]."""
        level = 0
        for i in range(start, len(lines)):
            word = lines[i][1].split(maxsplit=1)[:1]
            if word == [opener]:
                level += 1
            elif word == [closer]:
                level -= 1
                if level == 0:
                    return i
        raise MacroError(f"{opener} without {closer}")

    def run(self, lines):
        """Process a list of (line number, text) pairs."""
        i = 0
        while i < len(lines):
            number, line = lines[i]
            i += 1
            try:
                if line.startswith("%%"):
                    self.emit(line[1:])
                elif line.startswith("%"):
                    i = self.directive(lines, i - 1)
                else:
                    self.emit(self.expand(line))
            except MacroError as exc:
                self.report(number, exc)
            except RecursionError:
                self.report(number, "expansion too deep (recursive macro?)")

    def directive(self, lines, index):
        line = lines[index][1]
        word, _, rest = line.partition(" ")
        rest = rest.strip()
        handlers = {
            "%define": self.d_define,
            "%macro": self.d_macro,
            "%if": self.d_if,
            "%for": self.d_for,
        }
        if word in handlers:
            return handlers[word](lines, index, rest)
        if word == "%set":
            name, _, expr = rest.partition(" ")
            if not read_name(name, 0)[0] == name or not name:
                raise MacroError(f"bad variable name {name!r}")
            value = str(calculate(self.expand(expr)))
            # Update the innermost scope that already has the name.
            scope = next((m for m in self.variables.maps if name in m), self.variables.maps[-1])
            scope[name] = value
        elif word == "%undef":
            if self.macros.pop(rest, None) is None:
                raise MacroError(f"cannot undefine unknown macro {rest!r}")
        elif word == "%error":
            raise MacroError(self.expand(rest))
        elif word == "%list":
            names = sorted(self.macros)
            self.emit(f"macros: {', '.join(names) or 'none'}")
        elif word not in ("%#", "%rem"):
            raise MacroError(f"unexpected or unknown directive {word}")
        return index + 1

    def signature(self, text):
        name, end = read_name(text, 0)
        if not name:
            raise MacroError(f"bad macro name in {text!r}")
        params, variadic = [], False
        if text.startswith("(", end):
            params, end = read_arguments(text, end)
        if params and params[-1].endswith("..."):
            params[-1] = params[-1][:-3]
            variadic = True
        if any(not p or read_name(p, 0)[0] != p for p in params):
            raise MacroError(f"bad parameter list for {name}")
        if len(set(params)) != len(params):
            raise MacroError(f"duplicate parameter in {name}")
        return name, params, variadic, text[end:].strip()

    def d_define(self, lines, index, rest):
        name, params, variadic, body = self.signature(rest)
        self.macros[name] = Macro(name, params, [body], variadic)
        return index + 1

    def d_macro(self, lines, index, rest):
        end = self.block(lines, index, "%macro", "%end")
        try:
            name, params, variadic, extra = self.signature(rest)
            if extra:
                raise MacroError(f"unexpected text after signature: {extra!r}")
            body = [text for _, text in lines[index + 1:end]]
            self.macros[name] = Macro(name, params, body, variadic)
        except MacroError as exc:
            self.report(lines[index][0], exc)
        return end + 1

    def d_if(self, lines, index, rest):
        end = self.block(lines, index, "%if", "%endif")
        level, split = 0, None
        for i in range(index + 1, end):
            word = lines[i][1].strip()
            if word.startswith("%if "):
                level += 1
            elif word == "%endif":
                level -= 1
            elif word == "%else" and level == 0:
                split = i
        try:
            truth = calculate(self.expand(rest))
        except MacroError as exc:
            self.report(lines[index][0], exc)
            return end + 1
        if truth:
            self.run(lines[index + 1:split or end])
        elif split is not None:
            self.run(lines[split + 1:end])
        return end + 1

    def d_for(self, lines, index, rest):
        end = self.block(lines, index, "%for", "%next")
        match = re.fullmatch(r"(\w+)\s+in\s+(.+)", rest)
        if not match:
            self.report(lines[index][0], "expected '%for NAME in ITEMS'")
            return end + 1
        name, items = match[1], self.expand(match[2])
        if span := re.fullmatch(r"(-?\d+)\.\.(-?\d+)", items):
            low, high = int(span[1]), int(span[2])
            if high - low >= 100:
                raise MacroError("range too large")
            values = [str(n) for n in range(low, high + 1)]
        else:
            values = [v.strip() for v in items.split(",") if v.strip()]
        for value in values:
            self.variables = self.variables.new_child({name: value})
            try:
                self.run(lines[index + 1:end])
            finally:
                self.variables = self.variables.parents
        return end + 1


def main():
    processor = Processor()
    numbered = list(enumerate(sys.stdin.read().splitlines(), 1))
    processor.run(numbered)
    for line in processor.output:
        print(line.rstrip())
    if processor.errors:
        print(f"=== {len(processor.errors)} error(s)")
        for message in processor.errors:
            print(message)


if __name__ == "__main__":
    main()
