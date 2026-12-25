"""The size of a circuit."""


def summary_lines(circuit):
    def size(title, slots):
        return f"{title} {len(slots)}, bits {sum(circuit.widths[s] for s in slots)}"
    return [
        f"module {circuit.module.name}",
        size("inputs", circuit.inputs),
        size("outputs", circuit.outputs),
        size("registers", circuit.registers),
        f"instances {sum(circuit.used.values())}",
        *(f"uses {name} {count}" for name, count in sorted(circuit.used.items())),
    ]
