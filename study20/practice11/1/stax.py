"""stax: a small stack-based language.

Source is a stream of whitespace separated words.  Numbers and "strings" push
themselves, [ ... ] pushes a quotation, and `: name ... ;` defines a word.
Each top level line is a separate transaction: when a line fails, the stack
is restored to what it was before the line and execution carries on.

Words:
  dup drop swap over rot depth clear     stack shuffling
  + - * / mod neg max min                arithmetic (integers only)
  = < > and or not                       comparison and logic
  if ifelse times while call             control flow over quotations
  each map fold range len nth            lists
  concat str upper                       strings
  set get                                variables (name given as a string)
  . .s emit                              output
Comments start with # and run to the end of the line.
"""

import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

MAX_STEPS = 20_000
MAX_CALL_DEPTH = 60
MAX_BITS = 256

TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<comment>\#.*)
  | (?P<string>"(?:\\.|[^"\\])*")
  | (?P<number>-?\d{1,80}(?![^\s\]]))
  | (?P<open>\[)
  | (?P<close>\])
  | (?P<word>[^\s\[\]"]+)
  | (?P<bad>.)
    """,
    re.VERBOSE,
)
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


class StaxError(Exception):
    """Any failure attributable to the program being interpreted."""

    word: "Word | None" = None  # innermost word that was executing


@dataclass(frozen=True, slots=True)
class Word:
    name: str
    column: int


@dataclass(frozen=True, slots=True)
class Quote:
    body: tuple

    def __str__(self) -> str:
        return "[ " + "".join(show(item) + " " for item in self.body) + "]"


type Value = int | bool | str | list | Quote


def show(value) -> str:
    """Render a value the way it would be written in source."""
    match value:
        case bool():
            return "true" if value else "false"
        case str():
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            return '"' + escaped.replace("\n", "\\n").replace("\t", "\\t") + '"'
        case list():
            return "(" + " ".join(map(show, value)) + ")"
        case Word(name=name):
            return name
        case _:
            return str(value)


def kind(value) -> str:
    names = {bool: "bool", int: "int", str: "string", list: "list", Quote: "quotation"}
    return names[type(value)]


def unescape(literal: str) -> str:
    def replace(match: re.Match) -> str:
        char = match[1]
        if char not in ESCAPES:
            raise StaxError(f"unknown escape \\{char}")
        return ESCAPES[char]

    return re.sub(r"\\(.)", replace, literal[1:-1])


def parse(line: str) -> tuple:
    """Turn a source line into a tuple of literals, words and quotations."""
    frames: list[list] = [[]]
    opened_at: list[int] = []
    for match in TOKEN.finditer(line):
        column = match.start() + 1
        text = match.group()
        match match.lastgroup:
            case "space" | "comment":
                continue
            case "string":
                frames[-1].append(unescape(text))
            case "number":
                frames[-1].append(int(text))
            case "open":
                frames.append([])
                opened_at.append(column)
            case "close":
                if not opened_at:
                    raise StaxError(f"unexpected ] at column {column}")
                opened_at.pop()
                body = tuple(frames.pop())
                frames[-1].append(Quote(body))
            case "word":
                frames[-1].append(Word(text, column))
            case _:
                raise StaxError(f"unterminated string at column {column}")
    if opened_at:
        raise StaxError(f"[ at column {opened_at[-1]} is never closed")
    return tuple(frames[0])


BUILTINS: dict[str, Callable[["Machine"], None]] = {}


def builtin(name: str):
    def register(func):
        BUILTINS[name] = func
        return func

    return register


@dataclass
class Machine:
    stack: list[Value] = field(default_factory=list)
    words: dict[str, Quote] = field(default_factory=dict)
    variables: dict[str, Value] = field(default_factory=dict)
    output: list[str] = field(default_factory=list)
    steps: int = 0
    depth: int = 0

    def pop(self, *expected: type):
        if not self.stack:
            raise StaxError("stack underflow")
        value = self.stack.pop()
        # bool is a subclass of int, so compare exact types.
        if expected and type(value) not in expected:
            wanted = " or ".join(kind(t()) if t is not Quote else "quotation" for t in expected)
            raise StaxError(f"expected {wanted}, got {kind(value)} {show(value)}")
        return value

    def push(self, *values: Value) -> None:
        self.stack.extend(values)

    def tick(self) -> None:
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise StaxError(f"step limit of {MAX_STEPS} exceeded")

    def run(self, body: tuple) -> None:
        self.depth += 1
        if self.depth > MAX_CALL_DEPTH:
            raise StaxError("call depth exceeded")
        try:
            for item in body:
                self.tick()
                if isinstance(item, Word):
                    self.execute(item)
                else:
                    self.push(item)
        finally:
            self.depth -= 1

    def execute(self, word: Word) -> None:
        if (user := self.words.get(word.name)) is not None:
            self.run(user.body)
        elif (primitive := BUILTINS.get(word.name)) is not None:
            try:
                primitive(self)
            except StaxError as err:
                err.word = err.word or word
                raise
        else:
            err = StaxError("unknown word")
            err.word = word
            raise err

    def define(self, program: tuple) -> None:
        match program:
            case (Word(name=":"), Word(name=name), *body, Word(name=";")) if name != ";":
                if name in BUILTINS:
                    raise StaxError(f"cannot redefine builtin {name}")
                verb = "redefined" if name in self.words else "defined"
                self.words[name] = Quote(tuple(body))
                self.output.append(f"{verb} {name}")
            case _:
                raise StaxError("malformed definition, want : name ... ;")

    def run_line(self, line: str) -> list[str]:
        """Execute one line atomically and return the lines it printed."""
        saved_stack, saved_vars = list(self.stack), dict(self.variables)
        self.output, self.steps = [], 0
        try:
            program = parse(line)
            if program and isinstance(program[0], Word) and program[0].name == ":":
                self.define(program)
            else:
                self.run(program)
        except StaxError as err:
            self.stack, self.variables = saved_stack, saved_vars
            where = f" in {err.word.name} (column {err.word.column})" if err.word else ""
            self.output.append(f"error{where}: {err}")
        return self.output


# Simple stack effects: name -> (types popped, bottom first; function of them
# returning the tuple of values to push).
EFFECTS = {
    "+": ((int, int), lambda a, b: (a + b,)),
    "-": ((int, int), lambda a, b: (a - b,)),
    "*": ((int, int), lambda a, b: (a * b,)),
    "/": ((int, int), lambda a, b: (a // b,)),
    "mod": ((int, int), lambda a, b: (a % b,)),
    "min": ((int, int), lambda a, b: (min(a, b),)),
    "max": ((int, int), lambda a, b: (max(a, b),)),
    "<": ((int, int), lambda a, b: (a < b,)),
    ">": ((int, int), lambda a, b: (a > b,)),
    "=": ((None, None), lambda a, b: (type(a) is type(b) and a == b,)),
    "dup": ((None,), lambda a: (a, a)),
    "drop": ((None,), lambda a: ()),
    "swap": ((None, None), lambda a, b: (b, a)),
    "over": ((None, None), lambda a, b: (a, b, a)),
    "rot": ((None, None, None), lambda a, b, c: (b, c, a)),
    "neg": ((int,), lambda a: (-a,)),
    "not": ((bool,), lambda a: (not a,)),
    "and": ((bool, bool), lambda a, b: (a and b,)),
    "or": ((bool, bool), lambda a, b: (a or b,)),
    "true": ((), lambda: (True,)),
    "false": ((), lambda: (False,)),
    "concat": ((str, str), lambda a, b: (a + b,)),
    "upper": ((str,), lambda a: (a.upper(),)),
    "str": ((None,), lambda a: (a if isinstance(a, str) else show(a),)),
}


def effect(types: tuple, func: Callable) -> Callable[[Machine], None]:
    def run(m: Machine) -> None:
        args = [m.pop(t) if t else m.pop() for t in reversed(types)]
        try:
            results = func(*reversed(args))
        except ZeroDivisionError:
            raise StaxError("division by zero") from None
        if any(isinstance(r, int) and r.bit_length() > MAX_BITS for r in results):
            raise StaxError("integer too large")
        m.push(*results)

    return run


BUILTINS.update((name, effect(*spec)) for name, spec in EFFECTS.items())
BUILTINS["depth"] = lambda m: m.push(len(m.stack))
BUILTINS["clear"] = lambda m: m.stack.clear()
BUILTINS["call"] = lambda m: m.run(m.pop(Quote).body)
BUILTINS["len"] = lambda m: m.push(len(m.pop(list, str)))
BUILTINS["."] = lambda m: m.output.append(show(m.pop()))
BUILTINS["emit"] = lambda m: m.output.extend(m.pop(str).split("\n"))
BUILTINS[".s"] = lambda m: m.output.append(f"<{len(m.stack)}> " + " ".join(map(show, m.stack)))


@builtin("if")
def _if(m: Machine) -> None:
    body, condition = m.pop(Quote), m.pop(bool)
    if condition:
        m.run(body.body)


@builtin("ifelse")
def _ifelse(m: Machine) -> None:
    otherwise, then, condition = m.pop(Quote), m.pop(Quote), m.pop(bool)
    m.run((then if condition else otherwise).body)


@builtin("times")
def _times(m: Machine) -> None:
    body, count = m.pop(Quote), m.pop(int)
    for _ in range(count):
        m.tick()
        m.run(body.body)


@builtin("while")
def _while(m: Machine) -> None:
    body, condition = m.pop(Quote), m.pop(Quote)
    while m.run(condition.body) or m.pop(bool):
        m.tick()
        m.run(body.body)


@builtin("range")
def _range(m: Machine) -> None:
    stop, start = m.pop(int), m.pop(int)
    if stop - start > 1000:
        raise StaxError("range too long")
    m.push(list(range(start, stop)))


@builtin("nth")
def _nth(m: Machine) -> None:
    index, items = m.pop(int), m.pop(list)
    if not 0 <= index < len(items):
        raise StaxError(f"index {index} outside list of {len(items)}")
    m.push(items[index])


def run_each(m: Machine) -> Iterator[None]:
    """Run a quotation for every list item, yielding after each run."""
    body, items = m.pop(Quote), m.pop(list)
    for item in items:
        m.push(item)
        m.run(body.body)
        yield


@builtin("each")
def _each(m: Machine) -> None:
    for _ in run_each(m):
        pass


@builtin("map")
def _map(m: Machine) -> None:
    m.push([m.pop() for _ in run_each(m)])


@builtin("fold")
def _fold(m: Machine) -> None:
    body, initial, items = m.pop(Quote), m.pop(), m.pop(list)
    m.push(initial)
    for item in items:
        m.push(item)
        m.run(body.body)


@builtin("set")
def _set(m: Machine) -> None:
    name = m.pop(str)
    m.variables[name] = m.pop()


@builtin("get")
def _get(m: Machine) -> None:
    name = m.pop(str)
    if name not in m.variables:
        raise StaxError(f"variable {name} is not set")
    m.push(m.variables[name])


def main() -> int:
    machine = Machine()
    failures = 0
    for number, line in enumerate(sys.stdin, start=1):
        lines = machine.run_line(line.rstrip("\n"))
        failures += bool(lines) and lines[-1].startswith("error")
        for text in lines:
            print(f"{number:>3}| {text}")
    print(f"-- {len(machine.words)} words defined, {failures} failed lines")
    print(f"-- final stack: {' '.join(map(show, machine.stack)) or 'empty'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
