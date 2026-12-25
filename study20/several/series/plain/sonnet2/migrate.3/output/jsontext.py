"""Builds indented JSON text out of parts that are JSON text already."""

SHORT_ESCAPES: dict[str, str] = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def json_string(text: str) -> str:
    pieces: list[str] = []
    for character in text:
        if character in SHORT_ESCAPES:
            pieces.append(SHORT_ESCAPES[character])
        elif ord(character) < 32:
            pieces.append("\\u" + format(ord(character), "04x"))
        else:
            pieces.append(character)
    return '"' + "".join(pieces) + '"'


def json_bool(value: bool) -> str:
    return "true" if value else "false"


def json_list(elements: list[str]) -> str:
    return enclose("[", elements, "]")


def json_object(members: list[tuple[str, str]]) -> str:
    return enclose("{", [json_string(key) + ": " + value for key, value in members], "}")


def enclose(opening: str, parts: list[str], closing: str) -> str:
    if not parts:
        return opening + closing
    # Strings hold no line ends, so every line end is one between parts.
    inner = ",\n".join(parts).replace("\n", "\n  ")
    return opening + "\n  " + inner + "\n" + closing
