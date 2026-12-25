"""Test scripts of the `run` command: reading and carrying them out."""
from errors import ScriptError
from lexer import BadLine, Stream, lines, tokenize

MAX_STEP = 1000000


def require(condition):
    if not condition:
        raise BadLine


class Script:
    def __init__(self):
        self.watched = []   # signal paths
        self.actions = []   # ("set", [(position, value)]), ("step", n) or
        #                     ("expect", line, [(path, value)])


def _path(stream, circuit):
    path = stream.name()
    while stream.accept("."):
        path += "." + stream.name()
    require(path in circuit.paths)
    return path


def _assignment(stream, circuit):
    path = _path(stream, circuit)
    stream.expect("=")
    value = stream.number()
    require(not value >> circuit.widths[circuit.paths[path]])
    return path, value


def parse(text, circuit):
    script = Script()
    positions = {name: i for i, (name, _) in enumerate(circuit.inputs)}
    for number, content in lines(text):
        try:
            stream = Stream(tokenize(content))
            keyword = stream.name()
            if keyword == "watch":
                require(not script.actions)
                while True:
                    path = _path(stream, circuit)
                    require(path not in script.watched)
                    script.watched.append(path)
                    if stream.at_end():
                        break
            elif keyword == "step":
                count = 1 if stream.at_end() else stream.number()
                require(1 <= count <= MAX_STEP)
                stream.end()
                script.actions.append(("step", count))
            elif keyword in ("set", "expect"):
                pairs = []
                while True:
                    pairs.append(_assignment(stream, circuit))
                    if stream.at_end():
                        break
                if keyword == "set":
                    require(all(path in positions for path, _ in pairs))
                    script.actions.append(
                        ("set", [(positions[p], v) for p, v in pairs]))
                else:
                    script.actions.append(("expect", number, pairs))
            else:
                raise BadLine
        except BadLine:
            raise ScriptError(number)
    return script


class Result:
    def __init__(self, signals):
        self.signals = signals   # [(path, width)] of the watched signals
        self.rows = []           # one tuple of values per cycle
        self.checks = 0
        self.failures = []

    def summary(self):
        lines = self.failures + [
            "cycles %d, checks %d, failed %d"
            % (len(self.rows), self.checks, len(self.failures))]
        return "".join(line + "\n" for line in lines)


def execute(script, circuit):
    watched = script.watched or [
        name for name, _ in circuit.inputs + circuit.outputs]
    numbers = [circuit.paths[path] for path in watched]
    result = Result([(path, circuit.widths[n])
                     for path, n in zip(watched, numbers)])
    inputs = [0] * len(circuit.inputs)
    registers = [register[1] for register in circuit.registers]
    clock = circuit.clock(numbers)
    for action in script.actions:
        if action[0] == "set":
            for position, value in action[1]:
                inputs[position] = value
        elif action[0] == "step":
            clock(inputs, registers, action[1], result.rows)
        else:
            _, line, pairs = action
            values = circuit.values(inputs, registers)
            for path, expected in pairs:
                result.checks += 1
                actual = values[circuit.paths[path]]
                if actual != expected:
                    result.failures.append(
                        "line %d cycle %d: %s is %d, expected %d"
                        % (line, len(result.rows), path, actual, expected))
    return result
