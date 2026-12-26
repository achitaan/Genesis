"""The ways in which a command or site.txt can fail."""


class UsageError(Exception):
    """A command that is not understood."""


class Refused(Exception):
    """A command that is understood but cannot be carried out."""


class SiteError(Exception):
    """site.txt is missing or has a faulty line."""


class BadWord(ValueError):
    """A word that does not have its form."""
