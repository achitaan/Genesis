"""Builds indented JSON out of parts that are JSON already."""


def json_string(text: str) -> str:
    result = '"'
    for char in text:
        if char == '"' or char == "\\":
            result += "\\" + char
        elif char == "\n":
            result += "\\n"
        elif char == "\r":
            result += "\\r"
        elif char == "\t":
            result += "\\t"
        elif char == "\b":
            result += "\\b"
        elif char == "\f":
            result += "\\f"
        elif ord(char) < 32:
            code = ord(char)
            result += "\\u00" + "0123456789abcdef"[code // 16] + "0123456789abcdef"[code % 16]
        else:
            result += char
    return result + '"'


def json_bool(value: bool) -> str:
    return "true" if value else "false"


def json_list(elements: list[str]) -> str:
    return enclose("[", elements, "]")


def json_object(members: list[tuple[str, str]]) -> str:
    return enclose("{", [json_string(key) + ": " + value for key, value in members], "}")


def enclose(opening: str, parts: list[str], closing: str) -> str:
    if len(parts) == 0:
        return opening + closing
    # Texts hold no line ends, so every line end is one between parts.
    inner = ",\n".join(parts).replace("\n", "\n  ")
    return opening + "\n  " + inner + "\n" + closing
