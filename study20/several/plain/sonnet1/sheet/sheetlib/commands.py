"""The commands; each returns (stdout text, exit status)."""
from . import sheetfile
from .calc import calculate
from .formula.move import move_formula
from .refs import Area, cell_name, fits
from .render import FORMATS, View
from .values import CellError


def _view(sheet):
    return View(sheet, calculate(sheet))


def calc(sheet, request):
    area = request.options.get("range")
    if area is None:
        cells = sheet.contents
        area = Area(1, 0, max((r for r, _ in cells), default=1),
                    max((c for _, c in cells), default=0))
    render = FORMATS[request.options.get("format", "grid")]
    text = render(_view(sheet), area, "formulas" in request.options)
    out = request.options.get("out")
    if out is None:
        return text, 0
    sheetfile.write_text(out, text)
    return "wrote %s\n" % out, 0


def get(sheet, request):
    view = _view(sheet)
    return "".join(view.line(c) + "\n" for c in request.targets), 0


def set_cells(sheet, request):
    for cell, content in request.targets:
        if content:
            sheet.contents[cell] = content
        else:
            sheet.contents.pop(cell, None)
    view = _view(sheet)
    output = "".join(view.line(c) + "\n" for c, _ in request.targets)
    sheetfile.write(request.path, sheet)
    return output, 0


def copy(sheet, request):
    area, target = request.targets
    rows, columns = target[0] - area.top, target[1] - area.left
    if not fits(area.bottom + rows, area.right + columns):
        return "does not fit\n", 4
    sources = [(cell, sheet.contents.get(cell)) for cell in area.cells()]
    for (row, column), content in sources:
        cell = row + rows, column + columns
        if content is None:
            sheet.contents.pop(cell, None)
            continue
        if content.startswith("="):
            content = "=" + move_formula(content[1:], rows, columns)
        sheet.contents[cell] = content
    sheetfile.write(request.path, sheet)
    return "copied %d cells\n" % area.size, 0


def check(sheet, request):
    values = calculate(sheet)
    faults = ["%s %s\n" % (cell_name(cell), value.code)
              for cell, value in sorted(values.items())
              if isinstance(value, CellError)]
    if faults:
        return "".join(faults), 1
    return "ok, %d cells\n" % len(sheet.contents), 0


COMMANDS = {"calc": calc, "get": get, "set": set_cells, "copy": copy,
            "check": check}
