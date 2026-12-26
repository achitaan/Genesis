"""Running a script against a circuit."""


class Trace:
    def __init__(self):
        self.rows = []      # the watched values, one list for each cycle
        self.failures = []  # lines of text
        self.checks = 0
        self.cycles = 0


def run_script(circuit, script):
    trace = Trace()
    values = circuit.reset()
    circuit.settle(values)
    watched = [target.index for target in script.watched]
    for command in script.commands:
        if command.kind == "set":
            for target in command.targets:
                values[target.index] = target.value
            circuit.settle(values)
        elif command.kind == "step":
            for unused in range(command.count):
                trace.rows.append([values[index] for index in watched])
                circuit.clock(values)
                circuit.settle(values)
            trace.cycles += command.count
        else:
            for target in command.targets:
                trace.checks += 1
                actual = values[target.index]
                if actual != target.value:
                    trace.failures.append(
                        "line " + str(command.line) + " cycle " + str(trace.cycles)
                        + ": " + target.name + " is " + str(actual)
                        + ", expected " + str(target.value))
    return trace
