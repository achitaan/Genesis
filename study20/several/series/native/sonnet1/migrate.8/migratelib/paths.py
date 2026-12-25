"""The names of schema files that include each other."""

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
PATH_CHARS = LETTERS + "0123456789_.-/"


def is_include_path(text):
    """Whether the text may stand after `include`."""
    if text == "" or text.startswith("/"):
        return False
    for char in text:
        if char not in PATH_CHARS:
            return False
    return True


def plain_name(path):
    """The path without the parts `.`, and with `..` and the folder before it taken out."""
    root = "/" if path.startswith("/") else ""
    pieces = path.split("/")
    parts = []
    for position in range(len(pieces)):
        piece = pieces[position]
        # An empty part counts only at the end, where it asks for a folder.
        if piece == "." or (piece == "" and position + 1 < len(pieces)):
            continue
        if piece != "..":
            parts.append(piece)
        elif len(parts) > 0 and parts[-1] != "..":
            parts.pop()
        elif root == "":
            parts.append(piece)
    name = root + "/".join(parts)
    return name if name != "" else "."


def included_name(including, path):
    """The name of the file that the file `including` takes in with `path`."""
    cut = including.rfind("/")
    folder = including[:cut + 1]  # empty, or ends with a slash
    return plain_name(folder + path)
