"""Ways in which a command can fail; each has an exit status."""


class KitchenError(Exception):
    status = 1
    message = ""  # what goes to stdout

    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class UsageError(KitchenError):
    """Wrong command line; nothing goes to stdout."""
    status = 2


class FileError(KitchenError):
    status = 3

    def __init__(self, path, line):
        super().__init__("error %s:%d" % (path, line))


class NotPossible(KitchenError):
    status = 4
