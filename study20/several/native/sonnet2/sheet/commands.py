"""What the commands do."""
import sys

import render
from address import MAX_COLUMN, MAX_ROW, Area, cell_of_key, parse_area, parse_cell
from calculate import calculate
from cli import Request
from document import Document, FileProblem, load, write_text
from formula.shift import shift_content
from values import ERROR, Value, show


def emit(text: str) -> None:
    sys.stdout.write(text)


def used_area(document: Document) -> Area:
    """From A1 to the last column and row that have a cell."""
    column = 1
    row = 1
    for key in document.cells:
        cell = cell_of_key(key)
        column = max(column, cell.column)
        row = max(row, cell.row)
    return Area(parse_cell("A1"), parse_cell("ABCDEFGHIJKLMNOPQRSTUVWXYZ"[column - 1] + str(row)))


def calc(document: Document, request: Request) -> int:
    values = calculate(document)
    area = used_area(document) if request.area == "" else parse_area(request.area)
    if request.format == "grid":
        text = render.grid(document, values, area, request.formulas)
    elif request.format == "csv":
        text = render.csv(document, values, area, request.formulas)
    else:
        text = render.json(document, values, area)
    if not request.has_out:
        emit(text)
        return 0
    try:
        write_text(request.out, text)
    except OSError:
        sys.stderr.write("cannot write " + request.out + "\n")
        return 2
    emit("wrote " + request.out + "\n")
    return 0


def print_cells(document: Document, names: list[str]) -> None:
    values = calculate(document)
    for name in names:
        key = parse_cell(name).key()
        if key in document.cells:
            emit(name + " = " + show(values[key], document.decimals_of(key % 100)) + "\n")
        else:
            emit(name + " empty\n")


def set_cells(document: Document, request: Request) -> int:
    names: list[str] = []
    for argument in request.arguments:
        equals = argument.find("=")
        name = argument[:equals]
        names.append(name)
        document.put(parse_cell(name).key(), argument[equals + 1:].strip())
    write_text(request.path, document.text())
    print_cells(document, names)
    return 0


def copy_cells(document: Document, request: Request) -> int:
    source = parse_area(request.arguments[0])
    target = parse_cell(request.arguments[1])
    right = target.column - source.left
    down = target.row - source.top
    if source.right + right > MAX_COLUMN or source.bottom + down > MAX_ROW:
        emit("does not fit\n")
        return 4
    keys = source.keys()
    contents: list[str] = [document.cells.get(key, "") for key in keys]
    for index in range(len(keys)):
        moved = shift_content(contents[index], right, down)
        document.put(keys[index] + down * 100 + right, moved)
    write_text(request.path, document.text())
    emit("copied " + str(source.size()) + " cells\n")
    return 0


def check(document: Document) -> int:
    values = calculate(document)
    found = 0
    for key in sorted(document.cells.keys()):
        value = values[key]
        if value.kind == ERROR:
            emit(cell_of_key(key).name() + " " + value.text + "\n")
            found += 1
    if found > 0:
        return 1
    emit("ok, " + str(len(document.cells)) + " cells\n")
    return 0


def run_command(request: Request) -> int:
    try:
        document = load(request.path)
    except FileProblem as problem:
        emit("error " + request.path + ":" + str(problem.line) + "\n")
        return 3
    if request.command == "calc":
        return calc(document, request)
    if request.command == "get":
        print_cells(document, request.arguments)
        return 0
    if request.command == "set":
        return set_cells(document, request)
    if request.command == "copy":
        return copy_cells(document, request)
    return check(document)
