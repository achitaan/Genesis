"""The text, csv and vcd forms of tables and records."""


def table(fmt, headings, rows):
    if fmt == "csv":
        lines = [",".join(headings)]
        lines += [",".join(map(str, row)) for row in rows]
    else:
        widths = [len(heading) for heading in headings]
        for i, column in enumerate(zip(*rows)):
            widths[i] = max(widths[i], len(str(max(column))))
        pattern = " ".join("%%%ds" % width for width in widths)
        lines = [pattern % tuple(headings)]
        lines += [pattern % tuple(row) for row in rows]
    return "".join(line + "\n" for line in lines)


def _change(value, width, column):
    if width == 1:
        return "%ds%d" % (value, column)
    return "b%s s%d" % (format(value, "b"), column)


def vcd(module_name, signals, rows):
    """signals: [(path, width)]; rows: one tuple of values per cycle."""
    lines = ["$timescale 1 ns $end", "$scope module %s $end" % module_name]
    lines += ["$var wire %d s%d %s $end" % (width, i, path)
              for i, (path, width) in enumerate(signals)]
    lines += ["$upscope $end", "$enddefinitions $end"]
    previous = None
    for cycle, row in enumerate(rows):
        if row == previous:
            continue
        lines.append("#%d" % cycle)
        lines += [_change(value, signals[i][1], i)
                  for i, value in enumerate(row)
                  if previous is None or previous[i] != value]
        previous = row
    lines.append("#%d" % len(rows))
    return "".join(line + "\n" for line in lines)


def record(fmt, module_name, result):
    if fmt == "vcd":
        return vcd(module_name, result.signals, result.rows)
    headings = ["cycle"] + [path for path, _ in result.signals]
    rows = [(cycle,) + row for cycle, row in enumerate(result.rows)]
    return table(fmt, headings, rows)
