"""Turns records and tables into lines of text, csv or vcd."""
from simulate import Record


def csv_lines(names: list[str], rows: list[list[int]]) -> list[str]:
    lines = [",".join(names)]
    for row in rows:
        lines.append(",".join([str(value) for value in row]))
    return lines


def text_lines(names: list[str], rows: list[list[int]]) -> list[str]:
    largest = [0 for _ in names]
    for row in rows:
        for index, value in enumerate(row):
            if value > largest[index]:
                largest[index] = value
    widths = [len(name) for name in names]
    if len(rows) > 0:
        for index, value in enumerate(largest):
            widths[index] = max(widths[index], len(str(value)))
    lines = [" ".join([name.rjust(widths[i]) for i, name in enumerate(names)])]
    for row in rows:
        lines.append(" ".join([str(value).rjust(widths[i]) for i, value in enumerate(row)]))
    return lines


def table_lines(names: list[str], rows: list[list[int]], style: str) -> list[str]:
    if style == "csv":
        return csv_lines(names, rows)
    return text_lines(names, rows)


def binary(value: int) -> str:
    if value == 0:
        return "0"
    digits: list[str] = []
    while value > 0:
        digits.append("1" if value & 1 == 1 else "0")
        value = value >> 1
    digits.reverse()
    return "".join(digits)


def vcd_lines(record: Record, module_name: str) -> list[str]:
    lines = ["$timescale 1 ns $end", "$scope module " + module_name + " $end"]
    for index, name in enumerate(record.names):
        lines.append("$var wire " + str(record.widths[index]) + " s" + str(index) + " " + name
                     + " $end")
    lines.append("$upscope $end")
    lines.append("$enddefinitions $end")
    for cycle, row in enumerate(record.rows):
        changes: list[str] = []
        for index, value in enumerate(row):
            if cycle > 0 and record.rows[cycle - 1][index] == value:
                continue
            if record.widths[index] == 1:
                changes.append(str(value) + "s" + str(index))
            else:
                changes.append("b" + binary(value) + " s" + str(index))
        if len(changes) > 0:
            lines.append("#" + str(cycle))
            lines.extend(changes)
    lines.append("#" + str(len(record.rows)))
    return lines


def record_lines(record: Record, style: str, module_name: str) -> list[str]:
    if style == "vcd":
        return vcd_lines(record, module_name)
    rows: list[list[int]] = []
    for cycle, row in enumerate(record.rows):
        rows.append([cycle] + row)
    return table_lines(["cycle"] + record.names, rows, style)
