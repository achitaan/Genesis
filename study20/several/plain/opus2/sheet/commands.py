"""Carrying out the requests of the command line; each returns the exit status."""

import commandline
from formula.calculator import Calculator
from formula.values import Error
from output.numbers import show_value
from output.tables import FORMATTERS
from textio import write_lines
from workbook.address import Area, Cell
from workbook.copying import copy_area, fits
from workbook.sheetfile import read_sheet, write_sheet

DONE, FOUND_ERRORS, DOES_NOT_FIT = 0, 1, 4


def run_command(request):
    return _COMMANDS[type(request)](request)


def _calc(request):
    sheet = read_sheet(request.path)
    area = request.area or Area(Cell(1, 1), sheet.last_corner())
    lines = FORMATTERS[request.format](sheet, area, request.formulas)
    if request.out is None:
        _print_lines(lines)
    else:
        write_lines(request.out, lines)
        print(f"wrote {request.out}")
    return DONE


def _get(request):
    _print_cells(read_sheet(request.path), request.cells)
    return DONE


def _set(request):
    sheet = read_sheet(request.path)
    for cell, content in request.changes:
        sheet.put(cell, content)
    write_sheet(request.path, sheet)
    _print_cells(sheet, [cell for cell, _ in request.changes])
    return DONE


def _copy(request):
    sheet = read_sheet(request.path)
    if not fits(request.area, request.target):
        print("does not fit")
        return DOES_NOT_FIT
    copy_area(sheet, request.area, request.target)
    write_sheet(request.path, sheet)
    print(f"copied {request.area.size} cells")
    return DONE


def _check(request):
    sheet = read_sheet(request.path)
    cells = sheet.cells_in_order()
    values = Calculator(sheet).values(cells)
    faults = [f"{cell} {values[cell].code}" for cell in cells if isinstance(values[cell], Error)]
    if faults:
        _print_lines(faults)
        return FOUND_ERRORS
    print(f"ok, {len(cells)} cells")
    return DONE


_COMMANDS = {
    commandline.CalcRequest: _calc,
    commandline.GetRequest: _get,
    commandline.SetRequest: _set,
    commandline.CopyRequest: _copy,
    commandline.CheckRequest: _check,
}


def _print_cells(sheet, cells):
    values = Calculator(sheet).values(cells)
    for cell in cells:
        if cell in sheet.contents:
            print(f"{cell} = {show_value(values[cell], sheet.decimals.get(cell.column))}")
        else:
            print(f"{cell} empty")


def _print_lines(lines):
    for line in lines:
        print(line)
