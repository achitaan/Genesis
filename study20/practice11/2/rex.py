"""A small regular expression engine that matches by backtracking.

Every syntax node has a match() generator yielding each state it can reach, in
order of preference; asking a generator for its next state is backtracking.

Input is a script of commands, one per line:

    pattern /REGEX/FLAGS      set the current pattern (flags: i, s, m)
    search TEXT | full TEXT   first match anywhere / match of the whole text
    findall TEXT              every non-overlapping match
    limit N                   cap on matching steps per command

In TEXT the sequences \\n and \\t stand for a newline and a tab.
"""

import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

MAX_REPEAT = 200
UNBOUNDED = sys.maxsize


class RegexError(Exception):
    """The pattern or command is malformed."""


class StepLimitExceeded(Exception):
    """The matcher gave up because of runaway backtracking."""


class State(NamedTuple):
    pos: int
    groups: tuple[tuple[int, int] | None, ...]


@dataclass
class Context:
    """What stays fixed during one matching attempt, plus the step budget."""
    text: str
    flags: str
    budget: int

    def step(self) -> None:
        self.budget -= 1
        if self.budget < 0:
            raise StepLimitExceeded("too much backtracking")

    def fold(self, text: str) -> str:
        return text.lower() if "i" in self.flags else text


# --- Syntax nodes ----------------------------------------------------------

@dataclass
class CharSet:
    ranges: list[tuple[str, str]]
    negated: bool = False

    def contains(self, ch: str) -> bool:
        return any(lo <= ch <= hi for lo, hi in self.ranges)

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        ctx.step()
        if state.pos < len(ctx.text):
            ch = ctx.text[state.pos]
            variants = {ch, ch.lower(), ch.upper()} if "i" in ctx.flags else {ch}
            if any(map(self.contains, variants)) != self.negated:
                yield state._replace(pos=state.pos + 1)


@dataclass
class Anchor:
    kind: str  # one of ^ $ b B

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        text, pos = ctx.text, state.pos
        before, after = text[:pos][-1:], text[pos:pos + 1]
        if self.kind == "^":
            holds = not before or ("m" in ctx.flags and before == "\n")
        elif self.kind == "$":
            holds = not after or ("m" in ctx.flags and after == "\n")
        else:
            at_boundary = bool(before and WORD.contains(before)) != bool(after and WORD.contains(after))
            holds = at_boundary == (self.kind == "b")
        if holds:
            yield state


@dataclass
class BackRef:
    index: int

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        if span := state.groups[self.index]:
            wanted = ctx.text[slice(*span)]
            end = state.pos + len(wanted)
            if ctx.fold(ctx.text[state.pos:end]) == ctx.fold(wanted):
                yield state._replace(pos=end)


@dataclass
class Sequence:
    items: list["Node"]

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        if not self.items:
            yield state
            return
        # pending[i] produces the states reachable after items[:i + 1].
        pending = [self.items[0].match(ctx, state)]
        while pending:
            if (reached := next(pending[-1], None)) is None:
                pending.pop()
            elif len(pending) == len(self.items):
                yield reached
            else:
                pending.append(self.items[len(pending)].match(ctx, reached))


@dataclass
class Alternation:
    options: list["Node"]

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        for option in self.options:
            yield from option.match(ctx, state)


@dataclass
class Group:
    body: "Node"
    index: int

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        for pos, groups in self.body.match(ctx, state):
            span = (state.pos, pos)
            yield State(pos, groups[:self.index] + (span,) + groups[self.index + 1:])


@dataclass
class Repeat:
    body: "Node"
    low: int
    high: int
    greedy: bool = True

    def match(self, ctx: Context, state: State) -> Iterator[State]:
        """Explore iterations depth first; the stack depth is the count so far.

        Lazy repeats offer a state before trying to extend it, greedy ones after.
        """
        stack = []

        def enter(reached: State) -> Iterator[State]:
            more = len(stack) < self.high
            stack.append((reached, self.body.match(ctx, reached) if more else iter(())))
            if not self.greedy and len(stack) > self.low:
                yield reached

        yield from enter(state)
        while stack:
            ctx.step()
            current, attempts = stack[-1]
            reached = next(attempts, None)
            if reached is None:
                stack.pop()
                if self.greedy and len(stack) >= self.low:
                    yield current
            elif reached.pos > current.pos or len(stack) <= self.low:
                yield from enter(reached)  # optional empty iterations are dropped


Node = CharSet | Anchor | BackRef | Sequence | Alternation | Group | Repeat

WORD = CharSet([("0", "9"), ("A", "Z"), ("_", "_"), ("a", "z")])
CLASS_ESCAPES = {"d": [("0", "9")], "w": WORD.ranges, "s": [("\t", "\r"), (" ", " ")]}
CONTROL_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}
QUANTIFIERS = {"*": (0, UNBOUNDED), "+": (1, UNBOUNDED), "?": (0, 1)}


class Parser:
    """Recursive descent parser from pattern text to syntax nodes."""

    def __init__(self, source: str, dot_all: bool = False):
        self.source = source
        self.dot_all = dot_all
        self.pos = 0
        self.group_count = 0

    def parse(self) -> Node:
        tree = self._alternation()
        if self.pos < len(self.source):
            raise self._error("unbalanced ')'")
        return tree

    def _error(self, message: str, position: int | None = None) -> RegexError:
        return RegexError(f"{message} at position {self.pos if position is None else position}")

    def _peek(self) -> str:
        return self.source[self.pos:self.pos + 1]

    def _accept(self, token: str) -> bool:
        found = self.source.startswith(token, self.pos)
        self.pos += len(token) * found
        return found

    def _next(self, context: str) -> str:
        if not (ch := self._peek()):
            raise self._error(f"unterminated {context}")
        self.pos += 1
        return ch

    def _alternation(self) -> Node:
        options = [self._sequence()]
        while self._accept("|"):
            options.append(self._sequence())
        return options[0] if len(options) == 1 else Alternation(options)

    def _sequence(self) -> Node:
        items = []
        while self._peek() not in ("", "|", ")"):
            items.append(self._quantified())
        return Sequence(items)

    def _quantified(self) -> Node:
        start = self.pos
        atom = self._atom()
        if (symbol := self._peek()) not in ("*", "+", "?", "{"):
            return atom
        if isinstance(atom, Anchor):
            raise self._error("cannot repeat an anchor", start)
        self.pos += 1
        low, high = self._counts() if symbol == "{" else QUANTIFIERS[symbol]
        return Repeat(atom, low, high, greedy=not self._accept("?"))

    def _counts(self) -> tuple[int, int]:
        start = self.pos
        content, closed, _ = self.source[start:].partition("}")
        if not closed:
            raise self._error("unterminated repeat count")
        self.pos += len(content) + 1
        low_text, comma, high_text = content.partition(",")
        try:
            low = int(low_text or 0)
            high = int(high_text) if high_text else UNBOUNDED if comma else low
        except ValueError:
            raise self._error("bad repeat count", start) from None
        if low > MAX_REPEAT or not low <= high:
            raise self._error("repeat count too large or reversed", start)
        return low, high

    def _atom(self) -> Node:
        start = self.pos
        match self._next("pattern"):
            case "(":
                return self._group(start)
            case "[":
                return self._char_set()
            case ".":
                return CharSet([] if self.dot_all else [("\n", "\n")], negated=True)
            case "^" | "$" as kind:
                return Anchor(kind)
            case "\\":
                return self._escape(start)
            case "*" | "+" | "?" | "{":
                raise self._error("nothing to repeat", start)
            case ch:
                return CharSet([(ch, ch)])

    def _group(self, start: int) -> Node:
        index = None
        if not self._accept("?:"):
            if self._peek() == "?":
                raise self._error("unknown group extension", start)
            self.group_count += 1
            index = self.group_count
        body = self._alternation()
        if not self._accept(")"):
            raise self._error("missing ')' for group", start)
        return Group(body, index) if index else body

    def _escape(self, start: int) -> Node:
        ch = self._next("escape")
        if ch.lower() in CLASS_ESCAPES:
            return CharSet(CLASS_ESCAPES[ch.lower()], negated=ch.isupper())
        if ch in "bB":
            return Anchor(ch)
        if ch in "123456789" and int(ch) <= self.group_count:
            return BackRef(int(ch))
        if ch.isalnum() and ch not in CONTROL_ESCAPES:
            raise self._error(f"unknown escape or group \\{ch}", start)
        ch = CONTROL_ESCAPES.get(ch, ch)
        return CharSet([(ch, ch)])

    def _char_set(self) -> Node:
        negated = self._accept("^")
        ranges: list[tuple[str, str]] = []
        while (low := self._next("character set")) != "]" or not ranges:
            if low == "\\":
                low = self._next("character set")
                if low in CLASS_ESCAPES:
                    ranges += CLASS_ESCAPES[low]
                    continue
                low = CONTROL_ESCAPES.get(low, low)
            high = low
            if self._peek() == "-" and self.source[self.pos + 1:self.pos + 2] != "]":
                self.pos += 1
                high = self._next("character set")
                if high < low:
                    raise self._error(f"bad range {low}-{high}")
            ranges.append((low, high))
        return CharSet(ranges, negated)


# --- Public interface ------------------------------------------------------

class Match(NamedTuple):
    text: str
    spans: tuple[tuple[int, int] | None, ...]

    def group(self, index: int = 0) -> str | None:
        return self.text[slice(*span)] if (span := self.spans[index]) else None


class Regex:
    def __init__(self, pattern: str, flags: str = ""):
        if flags.strip("ism"):
            raise RegexError(f"unknown flag in {flags!r}")
        parser = Parser(pattern, dot_all="s" in flags)
        self.tree = parser.parse()
        self.flags = flags
        self.empty = (None,) * (parser.group_count + 1)

    def match_at(self, ctx: Context, start: int, to_end: bool = False) -> Match | None:
        for end, groups in self.tree.match(ctx, State(start, self.empty)):
            if not to_end or end == len(ctx.text):
                return Match(ctx.text, ((start, end), *groups[1:]))
        return None

    def finditer(self, ctx: Context) -> Iterator[Match]:
        pos = 0
        while pos <= len(ctx.text):
            if found := self.match_at(ctx, pos):
                yield found
                pos = max(found.spans[0][1], pos + 1)
            else:
                pos += 1


# --- Command script --------------------------------------------------------

class Session:
    def __init__(self) -> None:
        self.regex: Regex | None = None
        self.limit = 50_000

    def execute(self, name: str, rest: str) -> None:
        match name:
            case "pattern":
                self.regex = None
                body, slash, flags = rest.removeprefix("/").rpartition("/")
                if not slash or not rest.startswith("/"):
                    raise RegexError("expected /REGEX/FLAGS")
                self.regex = Regex(body, flags.strip())
                print(f"  ok, {len(self.regex.empty) - 1} group(s)")
            case "limit":
                if not rest.isdecimal():
                    raise RegexError("limit needs a number")
                self.limit = int(rest)
            case "search" | "full" | "findall":
                if self.regex is None:
                    raise RegexError("no pattern set")
                self._apply(self.regex, name, rest)
            case _:
                raise RegexError(f"unknown command {name!r}")

    def _apply(self, regex: Regex, name: str, rest: str) -> None:
        text = rest.replace("\\n", "\n").replace("\\t", "\t")
        ctx = Context(text, regex.flags, self.limit)
        if name == "full":
            self._report(regex.match_at(ctx, 0, to_end=True))
        elif name == "search":
            self._report(next(regex.finditer(ctx), None))
        else:
            found = [match.group() for match in regex.finditer(ctx)]
            print(f"  {len(found)} match(es): {found}")

    @staticmethod
    def _report(match: Match | None) -> None:
        if match is None:
            print("  no match")
            return
        print(f"  match {match.spans[0]} {match.group()!r}")
        for index in range(1, len(match.spans)):
            print(f"    group {index}: {match.group(index)!r}")


def main() -> None:
    session = Session()
    for line in sys.stdin.read().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        print(f"> {line}")
        name, _, rest = line.partition(" ")
        try:
            session.execute(name, rest)
        except RegexError as error:
            print(f"  error: {error}")
        except StepLimitExceeded as error:
            print(f"  aborted: {error}")
        except RecursionError:
            print("  aborted: groups are nested too deeply")


if __name__ == "__main__":
    main()
