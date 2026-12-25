"""Reads and runs test scripts."""
from dataclasses import dataclass, field

from errors import ScriptError
from lexer import FormError, statements

MAX_STEPS = 1_000_000


@dataclass
class Script:
    watched: list = field(default_factory=list)
    actions: list = field(default_factory=list)    # (line, keyword, argument)


@dataclass
class Failure:
    line: int
    cycle: int
    signal: str
    value: int
    expected: int


@dataclass
class Result:
    watched: list
    rows: list = field(default_factory=list)       # one for each cycle
    checks: int = 0
    failures: list = field(default_factory=list)


# ------------------------------------------------------------- reading

def parse_script(text, circuit):
    script = Script()
    for line, tokens in statements(text):
        try:
            if tokens is None:
                raise FormError
            parse_statement(line, tokens, script, circuit)
        except FormError:
            raise ScriptError(line) from None
    return script


def parse_statement(line, tokens, script, circuit):
    keyword = tokens.name()
    if keyword == "watch":
        if script.actions:
            raise FormError
        while True:
            signal = parse_signal(tokens, circuit)
            if signal in script.watched:
                raise FormError
            script.watched.append(signal)
            if tokens.at_end():
                return
    if keyword == "step":
        argument = 1 if tokens.at_end() else tokens.number()
        if not 1 <= argument <= MAX_STEPS:
            raise FormError
        tokens.expect_end()
    elif keyword in ("set", "expect"):
        argument = parse_values(tokens, circuit)
        if keyword == "set" and any(
                name not in circuit.input_names for name, _ in argument):
            raise FormError
    else:
        raise FormError
    script.actions.append((line, keyword, argument))


def parse_signal(tokens, circuit):
    names = [tokens.name()]
    while tokens.accept("."):
        names.append(tokens.name())
    path = ".".join(names)
    if path not in circuit.signals:
        raise FormError
    return path


def parse_values(tokens, circuit):
    """SIGNAL=N ..."""
    pairs = []
    while True:
        signal = parse_signal(tokens, circuit)
        tokens.expect("=")
        value = tokens.number()
        if value >> circuit.signals[signal].width:
            raise FormError
        pairs.append((signal, value))
        if tokens.at_end():
            return pairs


# ------------------------------------------------------------- running

def run(script, circuit):
    result = Result(script.watched
                    or circuit.input_names + circuit.output_names)
    clock = circuit.clock(result.watched)
    inputs = dict.fromkeys(circuit.input_names, 0)
    registers = circuit.start_values()
    for line, keyword, argument in script.actions:
        if keyword == "set":
            inputs.update(argument)
        elif keyword == "step":
            registers = clock(argument, inputs.values(), registers,
                              result.rows.append)
        else:
            values = circuit.values(inputs.values(), registers)
            for signal, expected in argument:
                result.checks += 1
                if values[signal] != expected:
                    result.failures.append(Failure(
                        line, len(result.rows), signal, values[signal],
                        expected))
    return result
