"""The command line."""


class UsageError(Exception):
    pass


class Request:
    def __init__(self, command: str):
        self.command = command
        self.policy = "main"
        self.style = "text"
        self.out = ""
        self.has_out = False
        self.files: list[str] = []


def parse_arguments(arguments: list[str]) -> Request:
    if len(arguments) == 0 or arguments[0] not in ["check", "show", "test", "audit"]:
        raise UsageError()
    request = Request(arguments[0])
    position = 1
    while position < len(arguments) and arguments[position].startswith("-"):
        option = arguments[position]
        if position + 1 >= len(arguments):
            raise UsageError()
        value = arguments[position + 1]
        position += 2
        if option == "-p":
            request.policy = value
        elif option == "-f" and request.command != "check":
            if value not in ["text", "csv", "json"]:
                raise UsageError()
            request.style = value
        elif option == "-o" and request.command != "check":
            request.out = value
            request.has_out = True
        else:
            raise UsageError()
    request.files = arguments[position:]
    for name in request.files:
        if name.startswith("-"):
            raise UsageError()
    if len(request.files) != (2 if request.command == "test" else 1):
        raise UsageError()
    return request
