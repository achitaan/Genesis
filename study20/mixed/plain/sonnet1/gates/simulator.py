"""Running a parsed script on a circuit."""


def run_script(circuit, watched, statements):
    """Return (rows, failure lines, cycles run, comparisons made)."""
    values = list(circuit.start)
    inputs = {name: slot for name, slot, _ in circuit.inputs}
    step = circuit.make_stepper(
        [circuit.lookup(s.labels, s.name)[0] for s in watched])
    rows, failures = [], []
    cycles = checks = 0
    for kind, line, argument in statements:
        if kind == "set":
            for name, value in argument:
                values[inputs[name]] = value
        elif kind == "step":
            step(values, argument, rows.append)
            cycles += argument
        else:
            circuit.settle(values)
            for signal, expected in argument:
                actual = values[circuit.lookup(signal.labels, signal.name)[0]]
                checks += 1
                if actual != expected:
                    failures.append(
                        "line %d cycle %d: %s is %d, expected %d"
                        % (line, cycles, signal.text, actual, expected))
    return rows, failures, cycles, checks


def truth_table(circuit):
    """All rows of inputs and outputs, the first input most significant."""
    values = list(circuit.start)
    outputs = [circuit.lookup((), s.name)[0]
               for s in circuit.module.signals("output")]
    total = sum(width for _, _, width in circuit.inputs)
    for count in range(1 << total):
        shift = total
        for _, slot, width in circuit.inputs:
            shift -= width
            values[slot] = (count >> shift) & ((1 << width) - 1)
        circuit.settle(values)
        yield ([values[slot] for _, slot, _ in circuit.inputs]
               + [values[slot] for slot in outputs])
