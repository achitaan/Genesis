"""The five commands. Each returns the exit status."""

from calculation import Results
from document import Document, load_document, save_document
from formats import format_csv, format_grid, format_json
from formula.moving import move_formula
from places import LAST_COLUMN, LAST_ROW, Area, Cell, cell_name
from values import ERROR

DONE = 0
FOUND_ERRORS = 1
DOES_NOT_FIT = 4


def calc(path: str, area: Area | None, form: str, formulas: bool, out: str) -> int:
    """Shows an area (None: all that is used), in the file `out` if it is given."""
    document = load_document(path)
    results = Results(document)
    shown_area = document.used_area() if area is None else area
    if form == "json":
        lines = format_json(results, shown_area)
    elif form == "csv":
        lines = format_csv(results, shown_area, formulas)
    else:
        lines = format_grid(results, shown_area, formulas)
    if not out:
        print("\n".join(lines))
        return DONE
    with open(out, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    print(f"wrote {out}")
    return DONE


def _print_cells(document: Document, cells: list[Cell]) -> None:
    results = Results(document)
    for cell in cells:
        if cell in document.contents:
            print(f"{cell_name(cell)} = {results.shown(cell)}")
        else:
            print(f"{cell_name(cell)} empty")


def get(path: str, cells: list[Cell]) -> int:
    _print_cells(load_document(path), cells)
    return DONE


def set_contents(path: str, changes: list[tuple[Cell, str]]) -> int:
    document = load_document(path)
    for cell, content in changes:
        document.put(cell, content.strip())
    save_document(path, document)
    _print_cells(document, [cell for cell, _ in changes])
    return DONE


def _moved_content(content: str, rows: int, columns: int) -> str:
    if content.startswith("="):
        return "=" + move_formula(content[1:], rows, columns)
    return content


def copy_area(path: str, area: Area, target: Cell) -> int:
    document = load_document(path)
    rows = target[0] - area.top
    columns = target[1] - area.left
    if area.bottom + rows > LAST_ROW or area.right + columns > LAST_COLUMN:
        print("does not fit")
        return DOES_NOT_FIT
    changes: list[tuple[Cell, str]] = []
    for row, column in area.cells():
        content = document.contents.get((row, column), "")
        moved = _moved_content(content, rows, columns)
        changes.append(((row + rows, column + columns), moved))
    for cell, content in changes:
        document.put(cell, content)
    save_document(path, document)
    print(f"copied {area.size()} cells")
    return DONE


def check(path: str) -> int:
    document = load_document(path)
    results = Results(document)
    faults = 0
    for cell in document.cells():
        value = results.value(cell)
        if value.kind == ERROR:
            print(f"{cell_name(cell)} {value.text}")
            faults += 1
    if faults > 0:
        return FOUND_ERRORS
    print(f"ok, {len(document.contents)} cells")
    return DONE
