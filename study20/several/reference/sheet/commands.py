"""The commands; each takes the parsed options and returns lines to print."""

import refs
from errors import IMPOSSIBLE, PROBLEMS, USAGE, CellError, Stop
from evaluator import Evaluator
from formula import rewrite
from sheetfile import load, save
from values import is_number, show
from views import VIEWS, Entry, Table


def _cell(text):
    cell = refs.parse_cell(text)
    if cell is None:
        raise Stop(USAGE)
    return cell


def _area(text):
    area = None if "$" in text else refs.parse_area(text)
    if area is None:
        raise Stop(USAGE)
    return area


def _shown(sheet, evaluator, cell):
    return show(evaluator.cell_value(cell), sheet.decimals.get(cell.column))


def _value_lines(sheet, cells):
    evaluator = Evaluator(sheet)
    return [f"{cell} = {_shown(sheet, evaluator, cell)}" if cell in sheet.cells else f"{cell} empty"
            for cell in cells]


def do_calc(options):
    area = _area(options.range) if options.range else None
    sheet = load(options.file)
    evaluator = Evaluator(sheet)
    rows = [[Entry(cell, sheet.cells.get(cell, ""), _shown(sheet, evaluator, cell),
                   is_number(evaluator.cell_value(cell))) for cell in row]
            for row in (area or sheet.used_area()).rows()]
    lines = VIEWS[options.format](Table(rows, options.formulas))
    if options.out is None:
        return lines
    with open(options.out, "w", encoding="ascii", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return [f"wrote {options.out}"]


def do_get(options):
    cells = [_cell(text) for text in options.cells]
    return _value_lines(load(options.file), cells)


def do_set(options):
    changes = []
    for text in options.changes:
        cell, equals, content = text.partition("=")
        if not equals:
            raise Stop(USAGE)
        changes.append((_cell(cell), content.strip()))
    sheet = load(options.file)
    for cell, content in changes:
        sheet.put(cell, content)
    save(sheet, options.file)
    return _value_lines(sheet, [cell for cell, _ in changes])


def do_copy(options):
    source, target = _area(options.source), _cell(options.target)
    sheet = load(options.file)
    rows, columns = target.row - source.first.row, target.column - source.first.column
    if not source.last.moved(rows, columns).exists():
        raise Stop(IMPOSSIBLE, ["does not fit"])
    contents = [(cell, sheet.cells.get(cell, "")) for cell in source.cells()]
    for cell, content in contents:
        changed = rewrite(content, lambda text: refs.copied(text, rows, columns))
        sheet.put(cell.moved(rows, columns), changed)
    save(sheet, options.file)
    return [f"copied {len(contents)} cells"]


def do_check(options):
    sheet = load(options.file)
    evaluator = Evaluator(sheet)
    values = [(cell, evaluator.cell_value(cell)) for cell in sorted(sheet.cells)]
    lines = [f"{cell} {value.code}" for cell, value in values if isinstance(value, CellError)]
    if lines:
        raise Stop(PROBLEMS, lines)
    return [f"ok, {len(values)} cells"]
