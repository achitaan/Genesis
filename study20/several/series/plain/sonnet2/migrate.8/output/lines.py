"""Lines of output as one text."""


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])
