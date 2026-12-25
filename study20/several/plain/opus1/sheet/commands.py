"""The commands.

Each takes an Invocation, checks its values (raising ValueError if one is
wrong) before it reads the file, and returns the lines to print and the exit
status.
"""

from addresses import Area, Cell
from errors import DoesNotFit
from formulas.moving import move_content
from reports import FORMATS, cell_line, report_lines
from results import Results
from sheetfile import WHITE_SPACE, read_sheet, write_sheet, write_text


def calc(invocation):
    [path] = invocation.arguments
    options = invocation.options
    area = Area.parse(options["--range"]) if "--range" in options else None
    form = options.get("--format", "grid")
    if form not in FORMATS:
        raise ValueError(f"unknown format {form}")

    sheet = read_sheet(path)
    lines = report_lines(
        Results(sheet), area or _used_area(sheet), form, "--formulas" in options
    )
    if "--out" not in options:
        return lines, 0
    write_text(options["--out"], "".join(line + "\n" for line in lines))
    return [f"wrote {options['--out']}"], 0


def _used_area(sheet):
    """From A1 to the last row and the last column with a cell."""
    row = max((cell.row for cell in sheet.contents), default=1)
    column = max((cell.column for cell in sheet.contents), default=0)
    return Area(Cell(1, 0), Cell(row, column))


def get(invocation):
    path, *names = invocation.arguments
    cells = [Cell.parse(name) for name in names]
    results = Results(read_sheet(path))
    return [cell_line(results, cell) for cell in cells], 0


def _parse_assignment(text):
    name, equals, content = text.partition("=")
    if not equals:
        raise ValueError(f"no `=` in {text!r}")
    content = content.strip(WHITE_SPACE + "\n")
    if "\n" in content:
        raise ValueError("a content is a single line")
    return Cell.parse(name), content


def set_cells(invocation):
    path, *texts = invocation.arguments
    assignments = [_parse_assignment(text) for text in texts]
    sheet = read_sheet(path)
    for cell, content in assignments:
        sheet.put(cell, content)
    results = Results(sheet)
    write_sheet(path, sheet)
    return [cell_line(results, cell) for cell, _ in assignments], 0


def copy(invocation):
    path, source, target = invocation.arguments
    area = Area.parse(source)
    corner = Cell.parse(target)
    rows = corner.row - area.first.row
    columns = corner.column - area.first.column

    sheet = read_sheet(path)
    if not area.last.moved(rows, columns).is_on_sheet:
        raise DoesNotFit()
    contents = [(cell, sheet.contents.get(cell, "")) for cell in area.cells()]
    for cell, content in contents:
        sheet.put(cell.moved(rows, columns), move_content(content, rows, columns))
    write_sheet(path, sheet)
    return [f"copied {area.size} cells"], 0


def check(invocation):
    [path] = invocation.arguments
    sheet = read_sheet(path)
    errors = Results(sheet).errors()
    if errors:
        return [f"{cell} {code}" for cell, code in errors], 1
    return [f"ok, {len(sheet.contents)} cells"], 0
