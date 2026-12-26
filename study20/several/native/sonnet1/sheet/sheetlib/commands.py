"""The commands. Each returns (lines to print, exit status)."""
from sheetlib import render
from sheetlib.address import Area
from sheetlib.address import cell_id
from sheetlib.address import cell_name
from sheetlib.address import column_of
from sheetlib.address import row_of
from sheetlib.book import load_book
from sheetlib.book import save_book
from sheetlib.book import write_text
from sheetlib.copying import moved_content
from sheetlib.evaluate import evaluate_book
from sheetlib.values import ERROR


def used_area(book):
    """From A1 to the last column and row in which the book has a cell."""
    right = 0
    bottom = 1
    for cell in book.cells:
        right = max(right, column_of(cell))
        bottom = max(bottom, row_of(cell))
    return Area(cell_id(0, 1), cell_id(right, bottom))


def calc(request):
    book = load_book(request.path)
    evaluator = evaluate_book(book)
    area = request.area
    if area is None:
        area = used_area(book)
    if request.style == "json":
        lines = render.json_lines(evaluator, area)
    elif request.style == "csv":
        lines = render.csv_lines(evaluator, area, request.formulas)
    else:
        lines = render.grid_lines(evaluator, area, request.formulas)
    if request.out is None:
        return (lines, 0)
    write_text(request.out, lines)
    return (["wrote " + request.out], 0)


def value_lines(book, cells):
    evaluator = evaluate_book(book)
    lines = []
    for cell in cells:
        if cell in book.cells:
            lines.append(cell_name(cell) + " = " + render.shown_value(evaluator, cell))
        else:
            lines.append(cell_name(cell) + " empty")
    return lines


def get(request):
    return (value_lines(load_book(request.path), request.cells), 0)


def set_cells(request):
    book = load_book(request.path)
    for position in range(len(request.cells)):
        book.put(request.cells[position], request.contents[position])
    save_book(request.path, book)
    return (value_lines(book, request.cells), 0)


def copy(request):
    book = load_book(request.path)
    source = request.area
    target = request.cells[0]
    columns = column_of(target) - source.left
    rows = row_of(target) - source.top
    if source.right + columns > 25 or source.bottom + rows > 999:
        return (["does not fit"], 4)
    contents = [book.cells.get(source.cell_at(position), "") for position in range(source.size())]
    for position in range(source.size()):
        cell = source.cell_at(position) + rows * 100 + columns
        book.put(cell, moved_content(contents[position], columns, rows))
    save_book(request.path, book)
    return (["copied " + str(source.size()) + " cells"], 0)


def check(request):
    book = load_book(request.path)
    evaluator = evaluate_book(book)
    lines = []
    for cell in evaluator.ordered:
        value = evaluator.value_of(cell)
        if value.kind == ERROR:
            lines.append(cell_name(cell) + " " + value.text)
    if len(lines) > 0:
        return (lines, 1)
    return (["ok, " + str(len(book.cells)) + " cells"], 0)
