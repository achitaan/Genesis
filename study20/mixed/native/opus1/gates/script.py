"""Reads a script and checks it against the circuit; nothing is run here."""
from circuit import Circuit
from errors import FormError, ScriptError
from lexer import TokenReader, fits, tokenize

SET = "set"
STEP = "step"
EXPECT = "expect"

MAX_CYCLES = 1000000


class Target:
    """A signal and a number: what to set, or what to expect."""

    def __init__(self, path: str, slot: int, value: int) -> None:
        self.path = path
        self.slot = slot
        self.value = value


class Command:
    def __init__(self, kind: str, line: int) -> None:
        self.kind = kind
        self.line = line
        self.cycles = 0
        self.targets: list[Target] = []


class Script:
    def __init__(self) -> None:
        self.watched: list[str] = []
        self.commands: list[Command] = []


class ScriptReader:
    def __init__(self, circuit: Circuit, inputs: list[str]) -> None:
        self.circuit = circuit
        self.inputs = inputs
        self.script = Script()

    def signal(self, reader: TokenReader) -> str:
        path = reader.name()
        while reader.accept("."):
            path += "." + reader.name()
        if path not in self.circuit.places:
            raise FormError()
        return path

    def watch(self, reader: TokenReader) -> None:
        if len(self.script.commands) > 0:
            raise FormError()
        more = True
        while more:
            path = self.signal(reader)
            if path in self.script.watched:
                raise FormError()
            self.script.watched.append(path)
            more = not reader.at_end()

    def targets(self, reader: TokenReader, command: Command) -> None:
        more = True
        while more:
            path = self.signal(reader)
            if command.kind == SET and path not in self.inputs:
                raise FormError()
            reader.expect("=")
            value = reader.number()
            place = self.circuit.places[path]
            if not fits(value, place.width):
                raise FormError()
            command.targets.append(Target(path, place.slot, value))
            more = not reader.at_end()

    def statement(self, reader: TokenReader, line: int) -> None:
        keyword = reader.name()
        if keyword == "watch":
            self.watch(reader)
            return
        command = Command(keyword, line)
        if keyword == STEP:
            command.cycles = 1
            if not reader.at_end():
                command.cycles = reader.number()
            if command.cycles < 1 or command.cycles > MAX_CYCLES:
                raise FormError()
            reader.finish()
        elif keyword == SET or keyword == EXPECT:
            self.targets(reader, command)
        else:
            raise FormError()
        self.script.commands.append(command)


def parse_script(text: str, circuit: Circuit, inputs: list[str]) -> Script:
    script_reader = ScriptReader(circuit, inputs)
    for index, content in enumerate(text.split("\n")):
        try:
            tokens = tokenize(content)
            if len(tokens) > 0:
                script_reader.statement(TokenReader(tokens), index + 1)
        except FormError:
            raise ScriptError(str(index + 1))
    return script_reader.script
