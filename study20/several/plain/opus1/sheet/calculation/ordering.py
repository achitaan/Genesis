"""Finds the order in which formulas can be worked out."""


def order_cells(references):
    """Orders cells so that each comes after those it refers to.

    references maps each cell to the cells it refers to, all of them keys too.
    Returns the ordered cells and the set of those that lead back to
    themselves. This is Tarjan's search for strongly connected components,
    without recursion because chains of cells can be long.
    """
    ordered = []
    circular = set()
    numbers = {}  # cell -> when it was found
    lowest = {}  # cell -> the smallest number known to be reached from it
    path = []  # cells found whose component is not complete
    on_path = set()
    work = []  # the cells being followed, each with its references left

    def enter(cell):
        numbers[cell] = lowest[cell] = len(numbers)
        path.append(cell)
        on_path.add(cell)
        work.append((cell, iter(references[cell])))

    def leave(cell):
        if work:
            parent = work[-1][0]
            lowest[parent] = min(lowest[parent], lowest[cell])
        if lowest[cell] < numbers[cell]:
            return
        component = [path.pop()]
        while component[-1] != cell:
            component.append(path.pop())
        on_path.difference_update(component)
        ordered.extend(component)
        if len(component) > 1 or cell in references[cell]:
            circular.update(component)

    for start in references:
        if start not in numbers:
            enter(start)
        while work:
            cell, targets = work[-1]
            for target in targets:
                if target not in numbers:
                    enter(target)
                    break
                if target in on_path:
                    lowest[cell] = min(lowest[cell], numbers[target])
            else:
                work.pop()
                leave(cell)
    return ordered, circular
