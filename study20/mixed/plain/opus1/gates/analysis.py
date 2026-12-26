"""Facts about a module with all its parts: loops and counts.

Both are worked out once for each module, not for each part."""
from collections import Counter
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

from design import INPUT, REG, references
from errors import LoopError


def check_loops(module):
    """The third stage of checking."""
    find_dependencies(module, {})


def find_dependencies(module, known):
    """Return for each output the set of inputs that it depends on; `known`
    has the modules done before. Raise LoopError if there is a loop."""
    if module.name in known:
        return known[module.name]
    needs = {}
    for signal in module.signals:
        needs[signal.name] = (set() if signal.kind in (INPUT, REG)
                              else references(signal.value))
    for part in module.parts:
        for name, value in part.inputs:
            needs[f"{part.label}.{name}"] = references(value)
        for output, inputs in find_dependencies(part.module, known).items():
            needs[f"{part.label}.{output}"] = {f"{part.label}.{name}"
                                               for name in inputs}
    try:
        order = list(TopologicalSorter(needs).static_order())
    except CycleError:
        raise LoopError from None
    inputs = {signal.name for signal in module.inputs}
    reached = {}
    for name in order:
        reached[name] = {name} if name in inputs else set().union(
            *(reached[other] for other in needs[name]))
    known[module.name] = {s.name: reached[s.name] for s in module.outputs}
    return known[module.name]


@dataclass
class Counts:
    registers: int = 0
    register_bits: int = 0
    uses: Counter = field(default_factory=Counter)    # by name of module

    @property
    def instances(self):
        return self.uses.total()


def count(module, known=None):
    """Count the registers and parts at all levels."""
    known = {} if known is None else known
    if module.name not in known:
        registers = module.of_kind(REG)
        counts = Counts(len(registers), sum(s.width for s in registers))
        for part in module.parts:
            inner = count(part.module, known)
            counts.registers += inner.registers
            counts.register_bits += inner.register_bits
            counts.uses[part.module.name] += 1
            counts.uses.update(inner.uses)
        known[module.name] = counts
    return known[module.name]
