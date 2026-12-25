"""The text of tables and records; every line ends with a newline."""


def table(headings, rows, style):
    rows = [list(headings)] + [[str(v) for v in row] for row in rows]
    if style == "csv":
        lines = [",".join(row) for row in rows]
    else:
        widths = [max(map(len, column)) for column in zip(*rows)]
        lines = [" ".join(c.rjust(w) for c, w in zip(row, widths))
                 for row in rows]
    return "".join(line + "\n" for line in lines)


def vcd(module_name, signals, rows):
    lines = ["$timescale 1 ns $end", "$scope module %s $end" % module_name]
    for column, signal in enumerate(signals):
        lines.append("$var wire %d s%d %s $end"
                     % (signal.width, column, signal.text))
    lines += ["$upscope $end", "$enddefinitions $end"]
    before = None
    for cycle, row in enumerate(rows):
        if row == before:
            continue
        lines.append("#%d" % cycle)
        for column, value in enumerate(row):
            if before is not None and before[column] == value:
                continue
            if signals[column].width == 1:
                lines.append("%ds%d" % (value, column))
            else:
                lines.append("b%s s%d" % (format(value, "b"), column))
        before = row
    lines.append("#%d" % len(rows))
    return "".join(line + "\n" for line in lines)


def record(style, module_name, signals, rows):
    if style == "vcd":
        return vcd(module_name, signals, rows)
    headings = ["cycle"] + [s.text for s in signals]
    return table(headings,
                 ((cycle,) + row for cycle, row in enumerate(rows)), style)
