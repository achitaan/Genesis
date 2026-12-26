"""The statuses of a project and the ways between them."""
from trackerlib import values

FIRST = "open"
CLOSED = ["done", "dropped"]
DEFAULT_STEPS = ["active"]


def is_closed(status):
    return status in CLOSED


def parse_steps(text):
    """The steps in a comma separated list, or None."""
    steps = values.parse_names(text)
    if steps is None or len(steps) == 0 or len(set(steps)) != len(steps):
        return None
    for step in steps:
        if step == FIRST or is_closed(step):
            return None
    return steps


class Workflow:
    def __init__(self, steps):
        self.steps = steps
        self.statuses = [FIRST] + steps + CLOSED

    def is_default(self):
        return self.steps == DEFAULT_STEPS

    def allows(self, old, new):
        """Whether an issue can go from status `old` to another one."""
        if is_closed(old):
            return new == FIRST
        if new == "dropped":
            return True
        return self.statuses.index(new) <= self.statuses.index(old) + 1

    def needs_second_person(self):
        """Whether somebody else than the owner has to finish an issue."""
        return len(self.steps) > 1

    def text(self):
        return " -> ".join([FIRST] + self.steps + ["done"])
