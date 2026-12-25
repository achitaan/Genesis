"""Reads the script of a run."""
from circuit import Circuit
from errors import FormError, ScriptError
from lexer import TokenReader, tokenize
from model import INPUT

SET = "set"
STEP = "step"
EXPECT = "expect"
MAX_STEPS = 1000000


class Action:
    """One `set` or `expect` of one signal, or one `step`."""

    def __init__(self, kind: str, line: int, signal: str, cell: int, number: int) -> None:
        self.kind = kind
        self.line = line
        self.signal = signal
        self.cell = cell
        self.number = number  # the value, or the number of cycles


class Script:
    def __init__(self) -> None:
        self.watched: list[str] = []
        self.actions: list[Action] = []


def parse_path(reader: TokenReader, circuit: Circuit) -> str:
    """A signal of the chosen module or inside its parts."""
    path = reader.name()
    while reader.accept("."):
        path += "." + reader.name()
    if path not in circuit.cells:
        raise FormError()
    return path


def parse_assignments(kind: str, line: int, reader: TokenReader, circuit: Circuit,
                      script: Script) -> None:
    """The SIGNAL=N ... of `set` and `expect`."""
    inputs = [signal.name for signal in circuit.top.of_kind(INPUT)]
    if reader.at_end():
        raise FormError()
    while not reader.at_end():
        signal = parse_path(reader, circuit)
        if kind == SET and signal not in inputs:
            raise FormError()
        cell = circuit.cells[signal]
        reader.expect("=")
        value = reader.number()
        if value >= 1 << circuit.widths[cell]:
            raise FormError()
        script.actions.append(Action(kind, line, signal, cell, value))


def parse_statement(line: int, reader: TokenReader, circuit: Circuit, script: Script) -> None:
    keyword = reader.name()
    if keyword == "watch":
        if len(script.actions) > 0 or reader.at_end():
            raise FormError()
        while not reader.at_end():
            signal = parse_path(reader, circuit)
            if signal in script.watched:
                raise FormError()
            script.watched.append(signal)
    elif keyword == SET or keyword == EXPECT:
        parse_assignments(keyword, line, reader, circuit, script)
    elif keyword == STEP:
        count = 1
        if not reader.at_end():
            count = reader.number()
        reader.expect_end()
        if count < 1 or count > MAX_STEPS:
            raise FormError()
        script.actions.append(Action(STEP, line, "", 0, count))
    else:
        raise FormError()


def parse_script(text: str, circuit: Circuit) -> Script:
    script = Script()
    line = 0
    for source in text.split("\n"):
        line += 1
        tokens = tokenize(source)
        if len(tokens) == 0:
            continue
        try:
            parse_statement(line, TokenReader(tokens), circuit, script)
        except FormError:
            raise ScriptError(line)
    return script
