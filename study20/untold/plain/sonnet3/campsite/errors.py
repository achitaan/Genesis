"""The ways in which a command can end without success."""


class UsageError(Exception):
    """A word or command that does not have its form (status 2)."""


class Refused(Exception):
    """A check of a command failed (status 1)."""


class SiteError(Exception):
    """site.txt is missing or faulty (status 3)."""
