"""Reads test scripts and checks them against the chosen module."""

from dataclasses import dataclass

from design import INPUT, Part
from errors import ScriptError
from lexer import LineError, TokenReader, tokenize

MAX_STEPS = 1000000


@dataclass
class Set:
    values: dict  # input name -> new value


@dataclass
class Step:
    cycles: int


@dataclass
class Expect:
    line: int
    comparisons: list  # pairs (path, value)


@dataclass
class Script:
    watched: list   # paths, tuples of labels and a name
    actions: list   # Set, Step and Expect


def parse_script(lines, top):
    """Return the Script; raise ScriptError for the first faulty line."""
    script = Script([], [])
    for number, line in enumerate(lines, 1):
        try:
            tokens = tokenize(line)
            if tokens:
                parse_statement(script, number, TokenReader(tokens), top)
        except LineError:
            raise ScriptError(number) from None
    return script


def parse_statement(script, line, reader, top):
    word = reader.name()
    if word == "watch":
        parse_watch(script, reader, top)
    elif word == "set":
        values = parse_pairs(reader, top)
        if any(len(path) > 1 or signal.kind != INPUT for path, signal, _ in values):
            raise LineError
        script.actions.append(Set({path[0]: value for path, _, value in values}))
    elif word == "step":
        cycles = 1 if reader.at_end() else reader.number()
        reader.finish()
        if not 1 <= cycles <= MAX_STEPS:
            raise LineError
        script.actions.append(Step(cycles))
    elif word == "expect":
        pairs = parse_pairs(reader, top)
        script.actions.append(Expect(line, [(path, value) for path, _, value in pairs]))
    else:
        raise LineError


def parse_watch(script, reader, top):
    if script.actions:
        raise LineError
    while True:
        path, _ = parse_signal(reader, top)
        if path in script.watched:
            raise LineError
        script.watched.append(path)
        if reader.at_end():
            break


def parse_pairs(reader, top):
    """Read SIGNAL=N ... to the end of the line, as triples (path, Signal, value)."""
    pairs = []
    while True:
        path, signal = parse_signal(reader, top)
        reader.expect("=")
        value = reader.number()
        if value >> signal.width:
            raise LineError
        pairs.append((path, signal, value))
        if reader.at_end():
            return pairs


def parse_signal(reader, top):
    path = [reader.name()]
    while reader.accept("."):
        path.append(reader.name())
    module = top
    for label in path[:-1]:
        part = module.names.get(label)
        if not isinstance(part, Part):
            raise LineError
        module = part.module
    signal = module.names.get(path[-1])
    if signal is None or isinstance(signal, Part):
        raise LineError
    return tuple(path), signal
