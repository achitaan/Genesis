"""A macro processor in the spirit of m4.

Text is copied from input to output; names that are defined as macros are
replaced by their bodies, and the replacement is scanned again. `Quoted text'
loses one level of quotes and is not expanded. Errors go to the end of the
output with the line on which they were noticed.
"""

import re
import sys
from collections import deque

NAME = re.compile(r"[A-Za-z_]\w*")
PARAMETER = re.compile(r"\$(\d|[#*@])")
NUMBER = re.compile(r"\s*[-+]?\d+\s*\Z")
MAX_EXPANSIONS = 20_000


class MacroError(Exception):
    pass


class Input:
    """Characters still to be scanned, with expansions pushed back in front."""

    def __init__(self, text):
        self.stack = [[text, 0]]
        self.line = 1

    def push(self, text):
        if text:
            self.stack.append([text, 0])

    def peek(self):
        while self.stack:
            text, position = self.stack[-1]
            if position < len(text):
                return text[position]
            self.stack.pop()
        return ""

    def next(self):
        char = self.peek()
        if char:
            self.stack[-1][1] += 1
            if char == "\n" and len(self.stack) == 1:
                self.line += 1
        return char

    def name(self):
        """Read a whole name, or return '' if none starts here."""
        self.peek()
        if not self.stack:
            return ""
        text, position = self.stack[-1]
        match = NAME.match(text, position)
        if not match:
            return ""
        self.stack[-1][1] = match.end()
        return match[0]


class Arithmetic:
    """Integer expressions for eval, by precedence climbing."""

    TOKEN = re.compile(r"\s*(\d+|\*\*|[<>=!]=|&&|\|\||[-+*/%()<>!])")
    PRECEDENCE = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, "<=": 4, ">": 4, ">=": 4,
                  "+": 5, "-": 5, "*": 6, "/": 6, "%": 6, "**": 8}

    def __init__(self, text):
        self.source = text.strip()
        self.tokens = deque()
        position = 0
        while position < len(self.source):
            match = self.TOKEN.match(self.source, position)
            if not match:
                raise MacroError(f"eval: bad expression '{self.source}'")
            self.tokens.append(match[1])
            position = match.end()

    def value(self):
        result = self.expression(1)
        if self.tokens:
            raise MacroError(f"eval: unexpected '{self.tokens[0]}' in '{self.source}'")
        return result

    def expression(self, minimum):
        left = self.operand()
        while self.tokens and self.PRECEDENCE.get(self.tokens[0], 0) >= minimum:
            operator = self.tokens.popleft()
            level = self.PRECEDENCE[operator]
            right = self.expression(level if operator == "**" else level + 1)
            left = self.apply(operator, left, right)
        return left

    def operand(self):
        if not self.tokens:
            raise MacroError(f"eval: expression '{self.source}' is incomplete")
        token = self.tokens.popleft()
        if token.isdigit():
            return int(token)
        if token == "-":
            return -self.expression(7)
        if token == "!":
            return int(not self.expression(7))
        if token == "(":
            inner = self.expression(1)
            if not self.tokens or self.tokens.popleft() != ")":
                raise MacroError(f"eval: missing ')' in '{self.source}'")
            return inner
        raise MacroError(f"eval: unexpected '{token}' in '{self.source}'")

    @staticmethod
    def apply(operator, a, b):
        if operator in "/%":
            if b == 0:
                raise MacroError("eval: division by zero")
            quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            return quotient if operator == "/" else a - b * quotient
        if operator == "**":
            if not 0 <= b <= 64:
                raise MacroError(f"eval: exponent {b} out of range")
            return a ** b
        return int({
            "||": lambda: bool(a or b), "&&": lambda: bool(a and b),
            "==": lambda: a == b, "!=": lambda: a != b,
            "<": lambda: a < b, "<=": lambda: a <= b,
            ">": lambda: a > b, ">=": lambda: a >= b,
            "+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b,
        }[operator]())


class Processor:
    def __init__(self, text):
        self.input = Input(text)
        self.open, self.close = "`", "'"
        self.diversion = 0
        self.output = {0: []}
        self.errors = []
        self.expansions = 0
        # Each name maps to a stack of definitions, for pushdef and popdef.
        self.macros = {
            name.removeprefix("do_"): [getattr(self, name)]
            for name in dir(self) if name.startswith("do_")
        }

    def run(self):
        while self.input.peek():
            self.emit(self.expand_next())
        for number in sorted(n for n in self.output if n > 0):
            self.output[0] += self.output[number]
        return "".join(self.output[0])

    def emit(self, text):
        if self.diversion >= 0:
            self.output.setdefault(self.diversion, []).append(text)

    def error(self, message):
        self.errors.append(f"line {self.input.line}: {message}")

    def expand_next(self):
        """Consume one token; return the text it contributes, if any."""
        name = self.input.name()
        if name:
            return self.invoke(name) if name in self.macros else name
        char = self.input.next()
        if char == self.open:
            return self.quoted()
        if char == "#":
            comment = [char]
            while self.input.peek() not in ("", "\n"):
                comment.append(self.input.next())
            return "".join(comment)
        return char

    def quoted(self):
        started = self.input.line
        depth, text = 1, []
        while char := self.input.next():
            if char == self.close:
                depth -= 1
                if depth == 0:
                    return "".join(text)
            elif char == self.open:
                depth += 1
            text.append(char)
        self.error(f"quote opened on line {started} is never closed")
        return "".join(text)

    def arguments(self, name):
        """Collect the arguments of a call; the '(' is already consumed."""
        started = self.input.line
        arguments, current, depth = [], [], 0
        self.skip_blanks()
        while char := self.input.peek():
            if depth == 0 and char in ",)":
                self.input.next()
                arguments.append("".join(current))
                if char == ")":
                    return arguments
                current = []
                self.skip_blanks()
                continue
            depth += {"(": 1, ")": -1}.get(char, 0)
            current.append(self.expand_next())
        self.error(f"call of '{name}' on line {started} has no closing ')'")
        return arguments + ["".join(current)]

    def skip_blanks(self):
        while self.input.peek().isspace():
            self.input.next()

    def invoke(self, name):
        self.expansions += 1
        if self.expansions > MAX_EXPANSIONS:
            self.input.stack.clear()
            self.error(f"gave up after {MAX_EXPANSIONS} expansions, in '{name}'")
            return ""
        definition = self.macros[name][-1]
        called = self.input.peek() == "("
        if callable(definition) and not called and name not in ("dnl", "divert", "undivert"):
            return name
        arguments = []
        if called:
            self.input.next()
            arguments = self.arguments(name)
        if callable(definition):
            try:
                self.input.push(definition(*arguments))
            except MacroError as error:
                self.error(error)
            except TypeError:
                self.error(f"wrong number of arguments ({len(arguments)}) for '{name}'")
        else:
            self.input.push(self.substitute(name, definition, arguments))
        return ""

    def substitute(self, name, body, arguments):
        def replacement(match):
            key = match[1]
            if key == "#":
                return str(len(arguments))
            if key == "*":
                return ",".join(arguments)
            if key == "@":
                return ",".join(self.open + text + self.close for text in arguments)
            if key == "0":
                return name
            return arguments[int(key) - 1] if int(key) <= len(arguments) else ""
        return PARAMETER.sub(replacement, body)

    @staticmethod
    def integer(text, macro):
        if not NUMBER.match(text or "0"):
            raise MacroError(f"{macro}: '{text}' is not a number")
        return int(text or "0")

    # Built-in macros: each returns text to be scanned again, or None.

    def do_define(self, name, body=""):
        if not NAME.fullmatch(name):
            raise MacroError(f"define: '{name}' is not a valid name")
        self.macros[name] = self.macros.get(name, [])[:-1] + [body]

    def do_pushdef(self, name, body=""):
        if not NAME.fullmatch(name):
            raise MacroError(f"pushdef: '{name}' is not a valid name")
        self.macros.setdefault(name, []).append(body)

    def do_popdef(self, name):
        if name not in self.macros:
            raise MacroError(f"popdef: '{name}' is not defined")
        self.macros[name].pop()
        if not self.macros[name]:
            del self.macros[name]

    def do_undefine(self, *names):
        for name in names:
            if self.macros.pop(name, None) is None:
                raise MacroError(f"undefine: '{name}' is not defined")

    def do_ifdef(self, name, yes, no=""):
        return yes if name in self.macros else no

    def do_ifelse(self, *arguments):
        while len(arguments) >= 3:
            left, right, result, *arguments = arguments
            if left == right:
                return result
        return arguments[0] if arguments else ""

    def do_shift(self, _first="", *rest):
        return ",".join(self.open + text + self.close for text in rest)

    def do_eval(self, expression, radix="10", width="0"):
        value = Arithmetic(expression).value()
        base = self.integer(radix, "eval")
        if not 2 <= base <= 36:
            raise MacroError(f"eval: radix {base} out of range")
        digits, rest = "", abs(value)
        while rest or not digits:
            rest, digit = divmod(rest, base)
            digits = "0123456789abcdefghijklmnopqrstuvwxyz"[digit] + digits
        return "-" * (value < 0) + digits.zfill(self.integer(width, "eval"))

    def do_incr(self, number):
        return str(self.integer(number, "incr") + 1)

    def do_len(self, text):
        return str(len(text))

    def do_index(self, text, wanted):
        return str(text.find(wanted))

    def do_substr(self, text, start, length=None):
        begin = self.integer(start, "substr")
        if begin < 0:
            return ""
        end = None if length is None else begin + max(0, self.integer(length, "substr"))
        return text[begin:end]

    def do_translit(self, text, source, target=""):
        table = {}
        source, target = self.spread(source), self.spread(target)
        for i, char in enumerate(source):
            table.setdefault(ord(char), target[i] if i < len(target) else None)
        return text.translate(table)

    @staticmethod
    def spread(letters):
        def letter_range(match):
            return "".join(map(chr, range(ord(match[1]), ord(match[2]) + 1)))
        return re.sub(r"(.)-(.)", letter_range, letters)

    def do_changequote(self, opening="`", closing="'"):
        if len(opening) != 1 or len(closing) != 1 or opening == closing:
            raise MacroError("changequote: need two different single characters")
        self.open, self.close = opening, closing

    def do_divert(self, number="0"):
        self.diversion = self.integer(number, "divert")

    def do_undivert(self, *numbers):
        chosen = [self.integer(n, "undivert") for n in numbers] or sorted(self.output)
        for number in chosen:
            if number > 0 and number != self.diversion:
                self.emit("".join(self.output.pop(number, [])))

    def do_errprint(self, *messages):
        self.error(" ".join(messages))

    def do_dnl(self, *_ignored):
        while self.input.next() not in ("", "\n"):
            pass


def main():
    processor = Processor(sys.stdin.read())
    text = processor.run()
    sys.stdout.write(text)
    if text and not text.endswith("\n"):
        print()
    for message in processor.errors:
        print("error:", message)


if __name__ == "__main__":
    main()
