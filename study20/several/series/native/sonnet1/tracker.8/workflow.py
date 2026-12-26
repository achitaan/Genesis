"""The statuses of a project and the ways from one to another.

A project has the status open, then its own steps, then done and dropped.
"""

OPEN = "open"
DONE_STATUS = "done"
DROPPED = "dropped"
CLOSED_STATUSES = [DONE_STATUS, DROPPED]
DEFAULT_STEPS = ["active"]  # of a project whose steps have not been set


def is_step_list(steps: list[str]) -> bool:
    """Whether the names, each with the form of a label, may be the steps."""
    if not steps or len(set(steps)) != len(steps):
        return False
    return all(step not in [OPEN] + CLOSED_STATUSES for step in steps)


def statuses_with(steps: list[str]) -> list[str]:
    """All statuses in their order."""
    return [OPEN] + steps + CLOSED_STATUSES


def can_go(steps: list[str], old: str, new: str) -> bool:
    if old in CLOSED_STATUSES:
        return new == OPEN
    if old == OPEN:
        return new == steps[0] or new == DROPPED
    at = steps.index(old)
    following = steps[at + 1] if at + 1 < len(steps) else DONE_STATUS
    return new == following or new in steps[:at] or new == OPEN or new == DROPPED
