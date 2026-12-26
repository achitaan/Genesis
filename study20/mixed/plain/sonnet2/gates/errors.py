"""The ways a command can fail, each with its exit status."""


class Failure(Exception):
    status = 1
    message = None   # the line for stdout, if any


class UsageError(Failure):
    status = 2


class DesignError(Failure):
    status = 3

    def __init__(self, line=None):
        super().__init__(line)
        self.message = ("design error: loop" if line is None
                        else "design error in line %d" % line)


class ScriptError(Failure):
    status = 4

    def __init__(self, line):
        super().__init__(line)
        self.message = "script error in line %d" % line
