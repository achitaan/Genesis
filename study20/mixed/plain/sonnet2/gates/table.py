"""The `table` command: the truth table of a circuit without registers."""
import check
import output

MAX_INPUT_BITS = 12


def possible(top, by_name):
    bits = sum(s.width for s in top.signals("input"))
    return bits <= MAX_INPUT_BITS and check.totals(top, by_name)[0] == 0


def render(circuit, fmt):
    widths = [circuit.widths[number] for _, number in circuit.inputs]
    total = sum(widths)
    rows = []
    for count in range(1 << total):
        values, shift = [], total
        for width in widths:
            shift -= width
            values.append((count >> shift) & ((1 << width) - 1))
        signals = circuit.values(values, [])
        rows.append(values + [signals[n] for _, n in circuit.outputs])
    headings = [name for name, _ in circuit.inputs + circuit.outputs]
    return output.table(fmt, headings, rows)
