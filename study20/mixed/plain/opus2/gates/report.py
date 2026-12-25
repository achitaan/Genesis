"""The forms in which results are printed. Every function returns a list of lines."""

from analysis import count


def check_report(module):
    counts = count(module)
    lines = ["module " + module.name]
    for word, signals in (("inputs", module.inputs), ("outputs", module.outputs)):
        lines.append("%s %d, bits %d"
                     % (word, len(signals), sum(signal.width for signal in signals)))
    lines.append("registers %d, bits %d" % (counts.registers, counts.register_bits))
    lines.append("instances %d" % sum(counts.uses.values()))
    return lines + ["uses %s %d" % item for item in sorted(counts.uses.items())]


def table(form, headings, rows):
    """A table of numbers in format text or csv."""
    if form == "csv":
        cells = ",".join(["%d"] * len(headings))
        return [",".join(headings)] + [cells % row for row in rows]
    widths = [max(len(heading), len(str(max(column, default=0))))
              for heading, column in zip(headings, zip(*rows) if rows else [()] * len(headings))]
    cells = " ".join("%%%dd" % width for width in widths)
    first = " ".join(heading.rjust(width) for heading, width in zip(headings, widths))
    return [first] + [cells % row for row in rows]


def record(form, module, run):
    """The record of a run in format text, csv or vcd."""
    if form == "vcd":
        return vcd(module, run)
    return table(form, ["cycle"] + run.names,
                 [(cycle,) + row for cycle, row in enumerate(run.rows)])


def vcd(module, run):
    lines = ["$timescale 1 ns $end", "$scope module %s $end" % module.name]
    for column, (name, width) in enumerate(zip(run.names, run.widths)):
        lines.append("$var wire %d s%d %s $end" % (width, column, name))
    lines += ["$upscope $end", "$enddefinitions $end"]
    forms = ["{:d}s%d" % column if width == 1 else "b{:b} s%d" % column
             for column, width in enumerate(run.widths)]
    before = (None,) * len(run.names)
    for cycle, row in enumerate(run.rows):
        if row != before:
            lines.append("#%d" % cycle)
            lines += [form.format(value) for form, value, old in zip(forms, row, before)
                      if value != old]
            before = row
    lines.append("#%d" % len(run.rows))
    return lines


def summary(run):
    lines = ["line %d cycle %d: %s is %d, expected %d"
             % (failure.line, failure.cycle, failure.signal, failure.value, failure.expected)
             for failure in run.failures]
    return lines + ["cycles %d, checks %d, failed %d"
                    % (len(run.rows), run.checks, len(run.failures))]
