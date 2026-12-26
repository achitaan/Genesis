"""The ways a command can fail."""


class Failure(Exception):
    status = 0


class Refused(Failure):
    """A check of a command failed."""
    status = 1

    def __str__(self):
        return 'refused: ' + self.args[0]


class Usage(Failure):
    status = 2

    def __str__(self):
        return 'not understood'


class SiteError(Failure):
    status = 3
