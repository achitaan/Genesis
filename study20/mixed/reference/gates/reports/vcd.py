"""Value change dumps, the format of waveform viewers."""


def change(value, width, column):
    return f"{value}s{column}" if width == 1 else f"b{value:b} s{column}"


def vcd_lines(module_name, paths, widths, rows):
    lines = ["$timescale 1 ns $end", f"$scope module {module_name} $end"]
    for column, (path, width) in enumerate(zip(paths, widths)):
        lines.append(f"$var wire {width} s{column} {path} $end")
    lines += ["$upscope $end", "$enddefinitions $end"]
    before = [None] * len(paths)
    for cycle, row in enumerate(rows):
        if row != before:
            lines.append(f"#{cycle}")
            lines += [change(value, widths[column], column)
                      for column, value in enumerate(row) if value != before[column]]
        before = row
    return lines + [f"#{len(rows)}"]
