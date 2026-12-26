"""The statuses of issues and the ways between them."""

from project.values import parse_words

OPEN = "open"
DONE = "done"
DROPPED = "dropped"
CLOSED_STATUSES = [DONE, DROPPED]
DEFAULT_STEPS = ["active"]


def parse_steps(text: str) -> list[str] | None:
    """The steps of a list in their order; None if they cannot be steps."""
    steps = parse_words(text)
    if not steps or len(set(steps)) != len(steps):
        return None
    if OPEN in steps or DONE in steps or DROPPED in steps:
        return None
    return steps


def can_go(steps: list[str], old: str, new: str) -> bool:
    """Whether an issue may go from one status to another one."""
    if old in CLOSED_STATUSES:
        return new == OPEN
    if new == DROPPED:
        return True
    way = [OPEN] + steps + [DONE]
    return way.index(new) <= way.index(old) + 1
