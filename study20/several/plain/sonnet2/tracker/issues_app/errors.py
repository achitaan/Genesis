"""The ways a command can fail; each knows its exit status and output."""


class CommandError(Exception):
    status = 1

    def output(self):
        """The line for stdout, or None."""
        return str(self)


class UsageError(CommandError):
    status = 2

    def output(self):
        return None


class StoreError(CommandError):
    """No project, or a broken file."""
    status = 3


class Refused(CommandError):
    status = 4

    def output(self):
        return f"refused: {self}"
