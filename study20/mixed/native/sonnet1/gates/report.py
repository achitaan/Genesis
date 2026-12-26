"""The text of tables, records and waveforms."""


def table_lines(header: list[str], rows: list[list[str]], style: str) -> list[str]:
    if style == "csv":
        return [",".join(row) for row in [header] + rows]
    widths = [len(cell) for cell in header]
    for row in rows:
        for i in range(len(row)):
            widths[i] = max(widths[i], len(row[i]))
    lines: list[str] = []
    for row in [header] + rows:
        lines.append(" ".join([row[i].rjust(widths[i]) for i in range(len(row))]))
    return lines


def record_lines(names: list[str], record: list[list[int]], style: str) -> list[str]:
    rows: list[list[str]] = []
    for cycle in range(len(record)):
        row = [str(cycle)]
        for value in record[cycle]:
            row.append(str(value))
        rows.append(row)
    return table_lines(["cycle"] + names, rows, style)


def binary(value: int) -> str:
    digits = ""
    while value > 1:
        digits = ("1" if value % 2 == 1 else "0") + digits
        value //= 2
    return str(value) + digits


def change_line(value: int, width: int, column: int) -> str:
    if width == 1:
        return str(value) + "s" + str(column)
    return "b" + binary(value) + " s" + str(column)


def vcd_lines(module: str, names: list[str], widths: list[int],
              record: list[list[int]]) -> list[str]:
    lines = ["$timescale 1 ns $end", "$scope module " + module + " $end"]
    for i in range(len(names)):
        lines.append("$var wire " + str(widths[i]) + " s" + str(i) + " " + names[i] + " $end")
    lines.append("$upscope $end")
    lines.append("$enddefinitions $end")
    for cycle in range(len(record)):
        changes: list[str] = []
        for i in range(len(names)):
            if cycle == 0 or record[cycle][i] != record[cycle - 1][i]:
                changes.append(change_line(record[cycle][i], widths[i], i))
        if cycle == 0 or len(changes) > 0:
            lines.append("#" + str(cycle))
            lines.extend(changes)
    lines.append("#" + str(len(record)))
    return lines
