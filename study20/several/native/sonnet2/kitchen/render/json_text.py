"""Writing JSON."""


def string(text: str) -> str:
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


def block(opening: str, closing: str, items: list[str], indent: str) -> str:
    """A list or object; the items are already written one level deeper."""
    if len(items) == 0:
        return opening + closing
    inner = indent + "  "
    body = ",\n".join([inner + item for item in items])
    return opening + "\n" + body + "\n" + indent + closing


def strings(values: list[str], indent: str) -> str:
    return block("[", "]", [string(value) for value in values], indent)
