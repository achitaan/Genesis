"""The five commands. Each takes a parsed request and returns the exit status."""
from .calculate import calculate
from .copying import DoesNotFit, copy_area
from .refs import Area, Cell
from .render import FORMATS, View
from .storage import load, save, write_text
from .values import ErrorValue


def _view(sheet, formulas=False):
    return View(sheet, calculate(sheet.contents), formulas)


def _used_area(sheet):
    last_row = max((cell.row for cell in sheet.contents), default=1)
    last_column = max((cell.column for cell in sheet.contents), default=0)
    return Area(Cell(1, 0), Cell(last_row, last_column))


def calc(path, area=None, output_format="grid", formulas=False, out=None):
    sheet = load(path)
    text = FORMATS[output_format](_view(sheet, formulas), area or _used_area(sheet))
    if out is None:
        print(text, end="")
    else:
        write_text(out, text)
        print(f"wrote {out}")
    return 0


def get(path, cells):
    view = _view(load(path))
    for cell in cells:
        print(view.get_line(cell))
    return 0


def set_cells(path, assignments):
    sheet = load(path)
    for cell, content in assignments:
        sheet.put(cell, content)
    save(sheet, path)
    view = _view(sheet)
    for cell, _ in assignments:
        print(view.get_line(cell))
    return 0


def copy(path, source, target):
    sheet = load(path)
    try:
        copy_area(sheet, source, target)
    except DoesNotFit:
        print("does not fit")
        return 4
    save(sheet, path)
    print(f"copied {source.size} cells")
    return 0


def check(path):
    sheet = load(path)
    values = calculate(sheet.contents)
    errors = [(cell, value) for cell, value in sorted(values.items())
              if isinstance(value, ErrorValue)]
    for cell, error in errors:
        print(f"{cell.name} {error.code}")
    if errors:
        return 1
    print(f"ok, {len(sheet.contents)} cells")
    return 0
