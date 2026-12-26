"""The lines of the outputs: summary, tables and waveforms."""


def check_lines(module, circuit):
    inputs = module.inputs()
    outputs = module.outputs()
    lines = [
        "module " + module.name,
        "inputs %d, bits %d" % (len(inputs), sum([s.width for s in inputs])),
        "outputs %d, bits %d" % (len(outputs), sum([s.width for s in outputs])),
        "registers %d, bits %d" % (len(circuit.registers), circuit.register_bits),
        "instances %d" % circuit.instances,
    ]
    for name in sorted(circuit.uses):
        lines.append("uses %s %d" % (name, circuit.uses[name]))
    return lines


def table_lines(header, rows, style):
    """header is a list of names, rows are lists of numbers."""
    cells = [header]
    for row in rows:
        cells.append([str(value) for value in row])
    if style == "csv":
        return [",".join(row) for row in cells]
    widths = [0] * len(header)
    for row in cells:
        for i in range(len(row)):
            widths[i] = max(widths[i], len(row[i]))
    lines = []
    for row in cells:
        padded = []
        for i in range(len(row)):
            padded.append(" " * (widths[i] - len(row[i])) + row[i])
        lines.append(" ".join(padded))
    return lines


def truth_table(module, circuit):
    """All combinations of the inputs with the outputs they give."""
    inputs = module.inputs()
    outputs = module.outputs()
    total = sum([signal.width for signal in inputs])
    values = circuit.reset()
    rows = []
    for count in range(1 << total):
        row = []
        rest = total
        for signal in inputs:
            rest -= signal.width
            value = (count >> rest) & ((1 << signal.width) - 1)
            values[circuit.top.index_of[signal.name]] = value
            row.append(value)
        circuit.settle(values)
        for signal in outputs:
            row.append(values[circuit.top.index_of[signal.name]])
        rows.append(row)
    header = [signal.name for signal in inputs + outputs]
    return header, rows


def record_table(script, trace, style):
    header = ["cycle"] + [target.name for target in script.watched]
    rows = []
    for cycle in range(len(trace.rows)):
        rows.append([cycle] + trace.rows[cycle])
    return table_lines(header, rows, style)


def binary_text(value):
    digits = []
    while value > 0:
        digits.append("1" if value & 1 else "0")
        value = value >> 1
    if len(digits) == 0:
        return "0"
    digits.reverse()
    return "".join(digits)


def vcd_lines(module, circuit, script, trace):
    watched = script.watched
    widths = [circuit.widths[target.index] for target in watched]
    lines = ["$timescale 1 ns $end", "$scope module " + module.name + " $end"]
    for k in range(len(watched)):
        lines.append("$var wire %d s%d %s $end" % (widths[k], k, watched[k].name))
    lines.append("$upscope $end")
    lines.append("$enddefinitions $end")
    previous = []
    for cycle in range(len(trace.rows)):
        row = trace.rows[cycle]
        if cycle > 0 and row == previous:
            continue
        lines.append("#" + str(cycle))
        for k in range(len(watched)):
            if cycle > 0 and row[k] == previous[k]:
                continue
            if widths[k] == 1:
                lines.append(str(row[k]) + "s" + str(k))
            else:
                lines.append("b" + binary_text(row[k]) + " s" + str(k))
        previous = row
    lines.append("#" + str(trace.cycles))
    return lines
