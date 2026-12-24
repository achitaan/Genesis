"""A dialogue engine for interactive fiction.

The input has a script and, after a line ``@play``, the player's moves.

Script:
    @var NAME VALUE              declare a variable (number, yes/no or "text")
    == NODE                      start a node; the first one is the entry
    Speaker: text {expr}         a line of speech, with interpolation
    any other text               narration
    ~ NAME = EXPR                assignment (also += and -=)
    ? EXPR | text                a line shown only when EXPR holds
    -> NODE [if EXPR]            jump
    <> NODE                      visit a node as a subroutine, then return
    * [EXPR] label -> NODE       choice offered once
    + [EXPR] label -> NODE       choice offered every time

Moves: a choice number, ``look``, ``undo``, ``restart`` and ``quit``.
Expressions know ``and or not``, comparisons, arithmetic and
``visits(NODE)``.
"""

from __future__ import annotations

import copy
import operator
import re
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

type Value = int | bool | str
type Evaluator = Callable[["GameState"], Value]

JUMP_LIMIT = 100
END = "END"


class ScriptError(Exception):
    """The script is malformed."""


class PlayError(Exception):
    """Something went wrong while playing."""


@dataclass
class GameState:
    variables: dict[str, Value]
    node: str
    visits: Counter[str] = field(default_factory=Counter)
    used: set[int] = field(default_factory=set)
    choices: list[Choice] = field(default_factory=list)


# --------------------------------------------------------------------------
# Expressions: compiled once into closures over the game state


def number_operator(function: Callable[[int, int], Value]) -> Callable[[Value, Value], Value]:
    def checked(left: Value, right: Value) -> Value:
        if not (type(left) is int and type(right) is int):
            raise PlayError("arithmetic and ordering need numbers")
        try:
            return function(left, right)
        except ZeroDivisionError:
            raise PlayError("division by zero") from None
    return checked


BINARY: list[dict[str, Callable[[Value, Value], Value]]] = [
    {"==": operator.eq, "!=": operator.ne,
     **{symbol: number_operator(function) for symbol, function in {
         "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}.items()}},
    {"+": number_operator(operator.add), "-": number_operator(operator.sub)},
    {"*": number_operator(operator.mul), "/": number_operator(operator.floordiv),
     "%": number_operator(operator.mod)},
]


class ExpressionCompiler:
    """Recursive descent parser whose result is a callable."""

    TOKEN = re.compile(r'\s*(?:(\d+)|("[^"]*")|([A-Za-z_]\w*)|([=!<>]=|[-+*/%<>()]))')

    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens = self._tokenize(source.strip())
        self.position = 0

    @classmethod
    def compile(cls, source: str) -> Evaluator:
        parser = cls(source)
        result = parser._logic("or")
        if parser._peek():
            raise parser._error(f"unexpected '{parser._peek()}'")
        return result

    def _error(self, message: str) -> ScriptError:
        return ScriptError(f"{message} in expression '{self.source.strip()}'")

    def _tokenize(self, text: str) -> list[str]:
        tokens, position = [], 0
        while position < len(text):
            match = self.TOKEN.match(text, position)
            if match is None:
                raise self._error(f"bad character '{text[position:].strip()[0]}'")
            tokens.append(match[0].strip())
            position = match.end()
        return tokens

    def _peek(self) -> str:
        return self.tokens[self.position] if self.position < len(self.tokens) else ""

    def _next(self) -> str:
        token = self._peek()
        self.position += 1
        return token

    def _expect(self, token: str) -> None:
        if self._peek() != token:
            raise self._error(f"expected '{token}'")
        self.position += 1

    def _logic(self, word: str) -> Evaluator:
        """``or`` binds weaker than ``and``; both short-circuit."""
        operand = (lambda: self._logic("and")) if word == "or" else self._negation
        terms = [operand()]
        while self._peek() == word:
            self._next()
            terms.append(operand())
        if len(terms) == 1:
            return terms[0]
        combine = any if word == "or" else all
        return lambda state: combine(term(state) for term in terms)

    def _negation(self) -> Evaluator:
        if self._peek() == "not":
            self._next()
            inner = self._negation()
            return lambda state: not inner(state)
        return self._binary(0)

    def _binary(self, level: int) -> Evaluator:
        if level == len(BINARY):
            return self._atom()
        left = self._binary(level + 1)
        while function := BINARY[level].get(self._peek()):
            self._next()
            left = self._apply(function, left, self._binary(level + 1))
        return left

    @staticmethod
    def _apply(function: Callable, left: Evaluator, right: Evaluator) -> Evaluator:
        return lambda state: function(left(state), right(state))

    def _atom(self) -> Evaluator:
        token = self._next()
        if token.isdecimal():
            number = int(token)
            return lambda state: number
        if token.startswith('"'):
            return lambda state: token[1:-1]
        if token == "(":
            inner = self._logic("or")
            self._expect(")")
            return inner
        if token in ("yes", "no"):
            return lambda state: token == "yes"
        if token == "visits":
            self._expect("(")
            name = self._next()
            self._expect(")")
            return lambda state: state.visits[name]
        if not re.match(r"[A-Za-z_]", token):
            raise self._error(f"unexpected '{token or 'end'}'")
        return lambda state: lookup(state, token)


def lookup(state: GameState, name: str) -> Value:
    try:
        return state.variables[name]
    except KeyError:
        raise PlayError(f"unknown variable {name}") from None


def display(value: Value) -> str:
    return {True: "yes", False: "no"}[value] if isinstance(value, bool) else str(value)


# --------------------------------------------------------------------------
# Script model


class Text:
    """Text with ``{expression}`` holes."""

    def __init__(self, source: str) -> None:
        pieces = re.split(r"\{([^}]*)\}", source)
        self.parts: list[str | Evaluator] = [
            ExpressionCompiler.compile(piece) if index % 2 else piece
            for index, piece in enumerate(pieces)]

    def render(self, state: GameState) -> str:
        return "".join(part if isinstance(part, str) else display(part(state))
                       for part in self.parts)


@dataclass
class Say:
    speaker: str
    text: Text
    condition: Evaluator | None = None


@dataclass
class Assign:
    name: str
    value: Evaluator


@dataclass
class Jump:
    target: str
    line: int
    condition: Evaluator | None = None
    returns: bool = False


@dataclass
class Choice:
    label: Text
    target: str
    line: int
    once: bool
    condition: Evaluator | None

    def available(self, state: GameState) -> bool:
        return self.line not in state.used and (
            self.condition is None or bool(self.condition(state)))


type Step = Say | Assign | Jump | Choice


@dataclass
class Script:
    variables: dict[str, Value]
    nodes: dict[str, list[Step]]

    @property
    def entry(self) -> str:
        return next(iter(self.nodes))

    def missing_nodes(self) -> Iterator[str]:
        for steps in self.nodes.values():
            for step in steps:
                if (isinstance(step, (Jump, Choice))
                        and step.target != END and step.target not in self.nodes):
                    yield f"line {step.line}: no node named {step.target}"


class ScriptParser:
    """Turns script lines into nodes, collecting every error it meets."""

    def __init__(self) -> None:
        self.script = Script({}, {})
        self.steps: list[Step] | None = None
        self.errors: list[str] = []

    def parse(self, lines: list[str]) -> Script:
        for number, line in enumerate(lines, start=1):
            if (text := line.strip()) and not text.startswith("//"):
                try:
                    self._line(text, number)
                except ScriptError as error:
                    self.errors.append(f"line {number}: {error}")
        return self.script

    def _line(self, text: str, line: int) -> None:
        if match := re.fullmatch(r"@var (\w+) (.+)", text):
            value = ExpressionCompiler.compile(match[2])
            self.script.variables[match[1]] = value(GameState({}, ""))
        elif match := re.fullmatch(r"==\s*(\w+)\s*=*", text):
            if match[1] in self.script.nodes:
                raise ScriptError(f"node {match[1]} defined twice")
            self.steps = self.script.nodes[match[1]] = []
        elif self.steps is None:
            raise ScriptError("text before the first node")
        else:
            self.steps.append(self._step(text, line))

    def _step(self, text: str, line: int) -> Step:
        compile_ = ExpressionCompiler.compile
        if text[0] in "*+":
            match = re.fullmatch(r"([*+])\s*(?:\[(.+?)\])?\s*(.+?)\s*->\s*(\w+)", text)
            if match is None:
                raise ScriptError("a choice needs a label and '-> NODE'")
            condition = compile_(match[2]) if match[2] else None
            return Choice(Text(match[3]), match[4], line, match[1] == "*", condition)
        if match := re.fullmatch(r"(->|<>)\s*(\w+)(?:\s+if\s+(.+))?", text):
            condition = compile_(match[3]) if match[3] else None
            return Jump(match[2], line, condition, returns=match[1] == "<>")
        if text[0] == "~":
            match = re.fullmatch(r"~\s*(\w+)\s*([-+]?)=\s*(.+)", text)
            if match is None or match[1] not in self.script.variables:
                raise ScriptError("assignment needs a declared variable")
            source = f"{match[1]} {match[2]} ({match[3]})" if match[2] else match[3]
            return Assign(match[1], compile_(source))
        condition = None
        if text[0] == "?":
            guard, separator, text = text[1:].partition("|")
            if not separator:
                raise ScriptError("a conditional line needs '|'")
            condition = compile_(guard)
        match = re.fullmatch(r"(?:([A-Z][\w ]{0,20}):\s+)?(.*)", text.strip())
        return Say(match[1] or "", Text(match[2]), condition)


# --------------------------------------------------------------------------
# Player


class Player:
    def __init__(self, script: Script) -> None:
        self.script = script
        self.history: list[GameState] = []
        self.state = GameState(dict(script.variables), script.entry)

    def enter(self, name: str) -> Iterator[str]:
        """Play nodes until there are choices to make or the story ends."""
        state = self.state
        state.choices = []
        stack = [(name, 0)]
        jumps = 0
        while stack:
            name, position = stack.pop()
            if name == END:
                break
            state.node = name
            if position == 0:
                state.visits[name] += 1
                if (jumps := jumps + 1) > JUMP_LIMIT:
                    raise PlayError(f"endless jumps through {name}")
            steps = self.script.nodes[name]
            for index in range(position, len(steps)):
                match steps[index]:
                    case Say(speaker, text, condition):
                        if condition is None or condition(state):
                            yield from self._speech(speaker, text.render(state))
                    case Assign(variable, value):
                        state.variables[variable] = value(state)
                    case Choice() as choice:
                        if choice.available(state):
                            state.choices.append(choice)
                    case Jump(target, _, condition, returns):
                        if condition is None or condition(state):
                            if returns:
                                stack.append((name, index + 1))
                            stack.append((target, 0))
                            break
        yield from self.menu()

    @staticmethod
    def _speech(speaker: str, text: str) -> list[str]:
        lead = f"{speaker}: " if speaker else ""
        return textwrap.wrap(lead + text, 68, subsequent_indent=" " * len(lead))

    def menu(self) -> Iterator[str]:
        if not self.state.choices:
            yield "*** The story ends here. ***"
        for number, choice in enumerate(self.state.choices, start=1):
            yield f"  {number}) {choice.label.render(self.state)}"

    def command(self, text: str) -> Iterator[str]:
        match text.split():
            case ["look"]:
                yield from self.menu()
            case ["undo"]:
                if not self.history:
                    raise PlayError("nothing to undo")
                self.state = self.history.pop()
                yield f"back at {self.state.node}"
                yield from self.menu()
            case ["restart"]:
                self.history.clear()
                self.state = GameState(dict(self.script.variables), self.script.entry)
                yield from self.enter(self.script.entry)
            case _:
                yield from self._choose(text)

    def _choose(self, text: str) -> Iterator[str]:
        choice = self._find_choice(text)
        self.history.append(copy.deepcopy(self.state))
        if choice.once:
            self.state.used.add(choice.line)
        try:
            yield from self.enter(choice.target)
        except PlayError:
            self.state = self.history.pop()
            raise

    def _find_choice(self, text: str) -> Choice:
        choices = self.state.choices
        if not choices:
            raise PlayError("the story is over; try undo or restart")
        if not text.isdecimal() or not 1 <= int(text) <= len(choices):
            raise PlayError(f"choose a number from 1 to {len(choices)}")
        return choices[int(text) - 1]


def play(script: Script, moves: list[str]) -> None:
    player = Player(script)
    for move in ["restart", *moves]:
        if move == "quit":
            print("\n> quit\nGoodbye.")
            return
        if move != "restart" or player.history:
            print(f"\n> {move}")
        try:
            for line in player.command(move):
                print(line)
        except PlayError as error:
            print(f"[{error}]")
    print("\n[end of input]")


def main() -> None:
    lines = sys.stdin.read().splitlines()
    split = lines.index("@play") if "@play" in lines else len(lines)
    parser = ScriptParser()
    script = parser.parse(lines[:split])
    if not script.nodes:
        print("script has no nodes")
        return
    missing = list(script.missing_nodes())
    for problem in parser.errors + missing:
        print(f"script problem: {problem}")
    if missing:
        print("cannot play a script with missing nodes")
        return
    play(script, [move.strip() for move in lines[split + 1:] if move.strip()])


if __name__ == "__main__":
    main()
