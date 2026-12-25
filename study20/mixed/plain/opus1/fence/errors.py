"""Errors in the contents of files."""


class ContentError(Exception):
    """Ends the program with these lines on stdout and exit status 1."""

    def __init__(self, lines):
        super().__init__(lines)
        self.lines = lines


class ErrorList:
    """Collects the errors of one stage, at most one for each line."""

    def __init__(self):
        self.messages = {}            # by Place

    def add(self, place, message):
        self.messages.setdefault(place, message)

    def finish(self):
        """End the stage: raise ContentError if there were errors."""
        if self.messages:
            raise ContentError([f"{place}: {message}" for place, message
                                in sorted(self.messages.items())])
