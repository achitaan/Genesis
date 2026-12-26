"""Runs a script on the circuit."""

from netlist import Netlist
from script import Script


class Outcome:
    def __init__(self):
        # The values of the watched signals, one row for each cycle.
        self.record: list[list[int]] = []
        self.failures: list[str] = []
        self.checks = 0
        self.cycles = 0


def run_script(net: Netlist, script: Script) -> Outcome:
    outcome = Outcome()
    watched = [w.index for w in script.watched]
    settled = False
    for command in script.commands:
        if command.kind == "set":
            for setting in command.settings:
                net.values[setting.index] = setting.value
            settled = False
        elif command.kind == "step":
            for _ in range(command.cycles):
                if not settled:
                    net.settle()
                outcome.record.append([net.values[i] for i in watched])
                net.clock()
                settled = False
                outcome.cycles += 1
        else:
            if not settled:
                net.settle()
                settled = True
            for setting in command.settings:
                outcome.checks += 1
                value = net.values[setting.index]
                if value != setting.value:
                    outcome.failures.append(
                        "line " + str(command.line) + " cycle " + str(outcome.cycles)
                        + ": " + setting.text + " is " + str(value)
                        + ", expected " + str(setting.value))
    return outcome
