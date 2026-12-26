"""Walking the modules that a module is made of."""


def modules_below(top, by_name):
    """The top module and all modules used in it, parts before their users."""
    # A module only uses modules that ended before it, so file order works.
    seen = {top.name: top}
    todo = [top]
    while todo:
        for part in todo.pop().parts():
            if part.module_name not in seen:
                child = seen[part.module_name] = by_name[part.module_name]
                todo.append(child)
    return sorted(seen.values(), key=lambda module: module.line)
