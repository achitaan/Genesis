"""Reading and writing whole text files."""


def read_text(path):
    """Returns the text of a file; raises OSError if it cannot be read."""
    with open(path, "rb") as file:
        return file.read().decode("utf-8", "surrogateescape")


def write_text(path, text):
    with open(path, "wb") as file:
        file.write(text.encode("utf-8", "surrogateescape"))


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def split_lines(text):
    """The lines of a text, whether or not the last one is ended."""
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines
