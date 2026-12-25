"""Carries out the commands."""

from cells.positions import COLUMNS, LAST_ROW, Position, format_cell
from cells.sheetfile import Sheet, read_sheet, write_sheet, write_text
from commandline import Request
from errors import UsageError
from formulas.calculator import calculate_sheet
from formulas.moving import move_content
from reports.tables import CellTexts, csv_report, grid_report, json_report, shown_value


class Result:
    """What goes to stdout, and the exit status."""

    def __init__(self, output: str, status: int) -> None:
        self.output = output
        self.status = status


def run(request: Request) -> Result:
    sheet = read_sheet(request.path)
    if request.command == "calc":
        return run_calc(sheet, request)
    if request.command == "get":
        return Result(describe_cells(sheet, request.cells), 0)
    if request.command == "set":
        return run_set(sheet, request)
    if request.command == "copy":
        return run_copy(sheet, request)
    return run_check(sheet)


def run_calc(sheet: Sheet, request: Request) -> Result:
    area = request.area
    if area is None:
        area = sheet.used_area()
    values = calculate_sheet(sheet)
    texts = CellTexts(sheet, values, request.formulas)
    if request.format == "json":
        report = json_report(sheet, values, area)
    elif request.format == "csv":
        report = csv_report(texts, area)
    else:
        report = grid_report(texts, area)
    if request.out == "":
        return Result(report, 0)
    write_text(request.out, report)
    return Result(f"wrote {request.out}\n", 0)


def describe_cells(sheet: Sheet, cells: list[Position]) -> str:
    values = calculate_sheet(sheet)
    lines: list[str] = []
    for cell in cells:
        if cell in sheet.contents:
            lines.append(f"{format_cell(cell)} = {shown_value(sheet, values, cell)}\n")
        else:
            lines.append(f"{format_cell(cell)} empty\n")
    return "".join(lines)


def run_set(sheet: Sheet, request: Request) -> Result:
    for setting in request.settings:
        sheet.put(setting.cell, setting.content)
    write_sheet(request.path, sheet)
    return Result(describe_cells(sheet, [setting.cell for setting in request.settings]), 0)


def run_copy(sheet: Sheet, request: Request) -> Result:
    area = request.area
    if area is None:
        raise UsageError("an area is missing")
    target_row, target_column = request.cells[0]
    rows = target_row - area.top
    columns = target_column - area.left
    if area.bottom + rows > LAST_ROW or area.right + columns >= len(COLUMNS):
        return Result("does not fit\n", 4)
    sources = area.positions()
    contents = [sheet.contents.get(source, "") for source in sources]
    for (row, column), content in zip(sources, contents):
        sheet.put((row + rows, column + columns), move_content(content, rows, columns))
    write_sheet(request.path, sheet)
    return Result(f"copied {area.size()} cells\n", 0)


def run_check(sheet: Sheet) -> Result:
    values = calculate_sheet(sheet)
    lines: list[str] = []
    for position in sorted(sheet.contents.keys()):
        value = values.get(position)
        if value.is_error():
            lines.append(f"{format_cell(position)} {value.text}\n")
    if lines:
        return Result("".join(lines), 1)
    return Result(f"ok, {len(sheet.contents)} cells\n", 0)
