"""Reads a test script and checks it against the circuit."""

from errors import ScriptError, SyntaxFault
from lexer import Cursor, tokenize
from netlist import Netlist

MAX_STEPS = 1000000


class Setting:
    """A signal and the number written after its "="."""

    def __init__(self, text: str, index: int, value: int):
        self.text = text
        self.index = index
        self.value = value


class Command:
    def __init__(self, kind: str, line: int):
        self.kind = kind
        self.line = line
        self.settings: list[Setting] = []
        self.cycles = 1


class Script:
    def __init__(self):
        self.commands: list[Command] = []
        self.watched: list[Setting] = []


def parse_signal(cursor: Cursor, net: Netlist) -> Setting:
    path = [cursor.name()]
    while cursor.accept("."):
        path.append(cursor.name())
    index = net.find(path)
    if index < 0:
        raise SyntaxFault()
    return Setting(".".join(path), index, 0)


def parse_value(cursor: Cursor, setting: Setting, net: Netlist) -> None:
    cursor.expect("=")
    setting.value = cursor.number()
    if setting.value >= (1 << net.widths[setting.index]):
        raise SyntaxFault()


def parse_watch(cursor: Cursor, net: Netlist, script: Script, seen: set[int]) -> None:
    while True:
        setting = parse_signal(cursor, net)
        if setting.index in seen:
            raise SyntaxFault()
        seen.add(setting.index)
        script.watched.append(setting)
        if cursor.done():
            return


def parse_command(cursor: Cursor, net: Netlist, inputs: set[str],
                  command: Command) -> None:
    if command.kind == "step":
        if not cursor.done():
            command.cycles = cursor.number()
        if command.cycles < 1 or command.cycles > MAX_STEPS:
            raise SyntaxFault()
    elif command.kind == "set" or command.kind == "expect":
        while True:
            setting = parse_signal(cursor, net)
            if command.kind == "set" and setting.text not in inputs:
                raise SyntaxFault()
            parse_value(cursor, setting, net)
            command.settings.append(setting)
            if cursor.done():
                break
    else:
        raise SyntaxFault()


def parse_script(text: str, net: Netlist) -> Script:
    script = Script()
    inputs = set([s.name for s in net.instances[0].module.of_kind("input")])
    seen: set[int] = set()
    lines = text.split("\n")
    for index in range(len(lines)):
        try:
            tokens = tokenize(lines[index])
            if len(tokens) == 0:
                continue
            cursor = Cursor(tokens)
            keyword = cursor.name()
            if keyword == "watch":
                if len(script.commands) > 0:
                    raise SyntaxFault()
                parse_watch(cursor, net, script, seen)
            else:
                command = Command(keyword, index + 1)
                parse_command(cursor, net, inputs, command)
                script.commands.append(command)
            cursor.finish()
        except SyntaxFault:
            raise ScriptError(index + 1)
    if len(script.watched) == 0:
        top = net.instances[0]
        for signal in top.module.of_kind("input") + top.module.of_kind("output"):
            script.watched.append(Setting(signal.name, top.signals[signal.name], 0))
    return script
