"""The ways in which the program can fail."""


class UsageError(Exception):
    """A command that does not have the right form."""


class Refused(Exception):
    """A well-formed command that cannot be carried out; str() is the reason."""


class SiteError(Exception):
    """site.txt is missing or faulty; str() is the message for the user."""
