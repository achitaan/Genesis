"""The ways in which a command can fail."""


class UsageError(Exception):
    """The words of a command do not have the right form."""


class Refused(Exception):
    """The command is well formed but one of its checks failed."""


class SiteError(Exception):
    """site.txt is missing or faulty; the text is what the user sees."""
