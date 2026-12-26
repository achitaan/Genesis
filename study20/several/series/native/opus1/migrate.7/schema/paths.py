"""The names of schema files and of the files that they include."""

PATH_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-/"


def is_include_path(text: str) -> bool:
    if not text or text.startswith("/"):
        return False
    return all(char in PATH_CHARACTERS for char in text)


def tidy_path(path: str) -> str:
    """The path without parts `.`, and without `..` and the folder before it."""
    is_absolute = path.startswith("/")
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part != "..":
            parts.append(part)
        elif parts and parts[-1] != "..":
            parts.pop()
        elif not is_absolute:
            parts.append(part)
    tidy = "/".join(parts)
    if is_absolute:
        return f"/{tidy}"
    return tidy or "."


def included_path(including: str, path: str) -> str:
    """The name of a file that is included as `path` by the file `including`."""
    folder = including[: including.rfind("/") + 1]
    return tidy_path(folder + path)
