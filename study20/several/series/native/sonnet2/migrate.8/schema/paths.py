"""The paths of include lines and the names of the files."""

PATH_CHARACTERS = ("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                   "0123456789_.-/")


def is_include_path(text: str) -> bool:
    if text == "" or text.startswith("/"):
        return False
    for character in text:
        if character not in PATH_CHARACTERS:
            return False
    return True


def without_dots(path: str) -> str:
    """The path without `.` and with `..` and the folder before it taken out."""
    rooted = path.startswith("/")
    parts: list[str] = []
    for part in path.split("/"):
        if part == "" or part == ".":
            continue
        if part != "..":
            parts.append(part)
        elif parts and parts[-1] != "..":
            parts.pop()
        elif not rooted:
            parts.append(part)
    text = "/".join(parts)
    if rooted:
        return "/" + text
    return text if text != "" else "."


def included_name(including: str, path: str) -> str:
    """The name of the file that a line of the file `including` takes in."""
    slash = including.rfind("/")
    if slash < 0:
        return without_dots(path)
    return without_dots(including[:slash + 1] + path)
