"""The ways in which the program can end without success."""


class UsageError(Exception):
    """A command that does not have the right form."""


class Refused(Exception):
    """A command that has the right form but cannot be carried out."""


class SiteError(Exception):
    """site.txt is missing or has a faulty line; the text is the message to print."""
