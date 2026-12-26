"""The forms of output. Every function returns a list of lines."""


def statistics(module, counts):
    def total(signals):
        return f"{len(signals)}, bits {sum(s.width for s in signals)}"

    return [f"module {module.name}",
            f"inputs {total(module.inputs)}",
            f"outputs {total(module.outputs)}",
            f"registers {counts.registers}, bits {counts.register_bits}",
            f"instances {counts.instances}",
            *(f"uses {name} {n}" for name, n in sorted(counts.uses.items()))]


def text(headings, rows):
    widths = [max(len(heading), len(str(max(column, default=0))))
              for heading, column in zip(headings, columns(headings, rows))]
    form = " ".join(f"%{width}s" for width in widths)
    return [form % tuple(headings), *(form % row for row in rows)]


def columns(headings, rows):
    for index in range(len(headings)):
        yield [row[index] for row in rows]


def csv(headings, rows):
    return [",".join(headings), *(",".join(map(str, row)) for row in rows)]


RECORD_FORMATS = {"text": text, "csv": csv}


def vcd(module_name, headings, widths, rows):
    lines = ["$timescale 1 ns $end", f"$scope module {module_name} $end"]
    for column, (heading, width) in enumerate(zip(headings, widths)):
        lines.append(f"$var wire {width} s{column} {heading} $end")
    lines += ["$upscope $end", "$enddefinitions $end"]
    before = [None] * len(headings)
    for cycle, row in enumerate(rows):
        if row != before:
            lines.append(f"#{cycle}")
            for column, (old, new) in enumerate(zip(before, row)):
                if old != new:
                    lines.append(f"{new}s{column}" if widths[column] == 1
                                 else f"b{new:b} s{column}")
        before = row
    lines.append(f"#{len(rows)}")
    return lines


def comparisons(result):
    """The failed comparisons of a run and its last line."""
    lines = [f"line {f.line} cycle {f.cycle}: {f.signal} is {f.value},"
             f" expected {f.expected}" for f in result.failures]
    lines.append(f"cycles {len(result.rows)}, checks {result.checks},"
                 f" failed {len(result.failures)}")
    return lines
