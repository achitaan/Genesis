"""Names of schema files."""


def folder_of(path: str) -> str:
    """The folder of a file with a `/` at its end; empty if there is none."""
    return path[:path.rfind("/") + 1]


def simple_path(path: str) -> str:
    """The path without `.` and with `..` and the part before it taken out."""
    absolute = path.startswith("/")
    parts: list[str] = []
    for part in path.split("/"):
        if part == "" or part == ".":
            continue
        if part != "..":
            parts.append(part)
        elif len(parts) > 0 and parts[-1] != "..":
            parts.pop()
        elif not absolute:
            parts.append(part)
    joined = "/".join(parts)
    if absolute:
        return "/" + joined
    return joined if joined != "" else "."
