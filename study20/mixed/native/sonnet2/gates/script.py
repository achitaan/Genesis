"""Reading a test script. The whole script is checked before it runs."""
from errors import script_error
from lexer import Bad, Cursor, tokenize


class Target:
    def __init__(self, name, index, value):
        self.name = name
        self.index = index
        self.value = value


class Command:
    def __init__(self, kind, line):
        self.kind = kind  # "set", "step" or "expect"
        self.line = line
        self.count = 1
        self.targets = []


class Script:
    def __init__(self):
        self.watched = []
        self.commands = []


def parse_signal(cursor, circuit):
    path = [cursor.name()]
    while cursor.accept("."):
        path.append(cursor.name())
    index = circuit.find(path)
    if index < 0:
        raise Bad()
    return Target(".".join(path), index, 0)


def parse_assignment(cursor, circuit):
    target = parse_signal(cursor, circuit)
    cursor.expect("=")
    target.value = cursor.number()
    if target.value >= 1 << circuit.widths[target.index]:
        raise Bad()
    return target


def parse_line(cursor, circuit, script, line):
    keyword = cursor.name()
    if keyword == "watch":
        if len(script.commands) > 0:
            raise Bad()
        names = set([target.name for target in script.watched])
        while True:
            target = parse_signal(cursor, circuit)
            if target.name in names:
                raise Bad()
            names.add(target.name)
            script.watched.append(target)
            if cursor.done():
                return
    command = Command(keyword, line)
    if keyword == "step":
        if not cursor.done():
            command.count = cursor.number()
            if command.count < 1 or command.count > 1000000:
                raise Bad()
        cursor.finish()
    elif keyword == "set":
        inputs = set([signal.name for signal in circuit.top.module.inputs()])
        while True:
            token = cursor.peek()
            if token.text not in inputs:
                raise Bad()
            command.targets.append(parse_assignment(cursor, circuit))
            if cursor.done():
                break
    elif keyword == "expect":
        while True:
            command.targets.append(parse_assignment(cursor, circuit))
            if cursor.done():
                break
    else:
        raise Bad()
    script.commands.append(command)


def parse_script(text, circuit):
    script = Script()
    line = 0
    for source in text.split("\n"):
        line += 1
        try:
            tokens = tokenize(source)
            if len(tokens) > 0:
                parse_line(Cursor(tokens), circuit, script, line)
        except Bad:
            script_error(line)
    if len(script.watched) == 0:
        module = circuit.top.module
        for signal in module.inputs() + module.outputs():
            index = circuit.top.index_of[signal.name]
            script.watched.append(Target(signal.name, index, 0))
    return script
