"""Columns of values and the formats text, csv and vcd."""


class Column:
    def __init__(self, heading: str, width: int) -> None:
        self.heading = heading
        self.width = width
        self.values: list[int] = []


def format_text(columns: list[Column]) -> list[str]:
    """Every cell is right-aligned to the widest one of its column."""
    cells = [[column.heading] + [str(value) for value in column.values] for column in columns]
    widths = [max([len(cell) for cell in one]) for one in cells]
    lines: list[str] = []
    for row in range(len(cells[0])):
        lines.append(" ".join([cells[i][row].rjust(widths[i]) for i in range(len(cells))]))
    return lines


def format_csv(columns: list[Column]) -> list[str]:
    lines = [",".join([column.heading for column in columns])]
    for row in range(len(columns[0].values)):
        lines.append(",".join([str(column.values[row]) for column in columns]))
    return lines


def format_table(columns: list[Column], form: str) -> list[str]:
    if form == "csv":
        return format_csv(columns)
    return format_text(columns)


def format_vcd(module: str, columns: list[Column], cycles: int) -> list[str]:
    lines = ["$timescale 1 ns $end", f"$scope module {module} $end"]
    for i in range(len(columns)):
        lines.append(f"$var wire {columns[i].width} s{i} {columns[i].heading} $end")
    lines.append("$upscope $end")
    lines.append("$enddefinitions $end")
    for cycle in range(cycles):
        changes: list[str] = []
        for i in range(len(columns)):
            value = columns[i].values[cycle]
            if cycle > 0 and columns[i].values[cycle - 1] == value:
                continue
            if columns[i].width == 1:
                changes.append(f"{value}s{i}")
            else:
                changes.append(f"b{value:b} s{i}")
        if len(changes) > 0:
            lines.append(f"#{cycle}")
            lines += changes
    lines.append(f"#{cycles}")
    return lines
