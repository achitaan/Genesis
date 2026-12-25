"""The statuses of an issue and the ways from one to another.

A project decides which steps lie between open and the closed statuses.
"""

from forms import CLOSED_STATUSES, is_name

OPEN = "open"
DONE = "done"
DROPPED = "dropped"
DEFAULT_STEPS = ["active"]


def are_steps(steps: list[str]) -> bool:
    """Whether these may be the steps of a project."""
    return (
        len(steps) > 0
        and len(set(steps)) == len(steps)
        and all(is_name(step) and step not in [OPEN] + CLOSED_STATUSES for step in steps)
    )


def statuses(steps: list[str]) -> list[str]:
    """All statuses, in their order."""
    return [OPEN] + steps + CLOSED_STATUSES


def next_statuses(steps: list[str], status: str) -> list[str]:
    """The statuses an issue can go to from this one."""
    if status in CLOSED_STATUSES:
        return [OPEN]
    if status == OPEN:
        return [steps[0], DROPPED]
    position = steps.index(status)
    onward = (steps + [DONE])[position + 1]
    return [onward] + steps[:position] + [OPEN, DROPPED]
