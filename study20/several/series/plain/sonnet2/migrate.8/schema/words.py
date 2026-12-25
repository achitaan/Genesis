"""The words of which the lines of a schema file are made."""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
PATH_CHARACTERS = LETTERS + LETTERS.upper() + DIGITS + "_.-/"
SIMPLE_TYPES = ["int", "bigint", "bool", "text", "date", "timestamp"]


def consists_of(text: str, characters: str) -> bool:
    """Whether text is not empty and made of these characters only."""
    if text == "":
        return False
    for character in text:
        if character not in characters:
            return False
    return True


def is_name(text: str) -> bool:
    return consists_of(text, LETTERS + DIGITS + "_") and text[0] in LETTERS


def is_path(text: str) -> bool:
    """Whether text can be the PATH of an include line."""
    return consists_of(text, PATH_CHARACTERS) and not text.startswith("/")


def enum_words(type_name: str) -> list[str]:
    """The words of `enum(...)` in their order; empty for every other type."""
    if not type_name.startswith("enum(") or not type_name.endswith(")"):
        return []
    return type_name[len("enum("):-1].split(",")


def is_type(text: str) -> bool:
    words = enum_words(text)
    if words:
        return all(is_name(word) for word in words) and len(set(words)) == len(words)
    if text in SIMPLE_TYPES:
        return True
    if text.startswith("varchar(") and text.endswith(")"):
        return is_whole(text[len("varchar("):-1], 1, 9999)
    if text.startswith("decimal(") and text.endswith(")"):
        sizes = text[len("decimal("):-1].split(",")
        if len(sizes) != 2 or not is_whole(sizes[0], 1, 38):
            return False
        return is_whole(sizes[1], 0, int(sizes[0]))
    return False


def is_whole(text: str, least: int, most: int) -> bool:
    """Whether text is a number in these limits without leading zeros."""
    if not consists_of(text, DIGITS) or len(text) > 4:
        return False
    if len(text) > 1 and text[0] == "0":
        return False
    return least <= int(text) <= most


def is_number(text: str) -> bool:
    digits = text[1:] if text.startswith("-") else text
    point = digits.find(".")
    if point >= 0:
        return consists_of(digits[:point], DIGITS) and consists_of(digits[point + 1:], DIGITS)
    return consists_of(digits, DIGITS)


def is_quoted(text: str) -> bool:
    """Whether text is one text in quotes, with quotes inside doubled."""
    return text.startswith("'") and quoted_end(text, 0) == len(text)


def is_value(text: str) -> bool:
    return text == "true" or text == "false" or is_number(text) or is_quoted(text)


def is_note(text: str) -> bool:
    """Whether text is a text in quotes with something between them."""
    return len(text) > 2 and is_quoted(text)


def unquote(text: str) -> str:
    """The text that a text in quotes stands for; empty for none."""
    return text[1:-1].replace("''", "'")


def quoted_end(line: str, start: int) -> int:
    """The position after the quoted text at start, or -1 if it has no end."""
    position = start + 1
    while position < len(line):
        if line[position] != "'":
            position += 1
        elif line[position:position + 2] == "''":
            position += 2
        else:
            return position + 1
    return -1


def split_words(line: str) -> list[str]:
    """Divides a line at its spaces, except in the text after `default` or `note`.

    A text without an end is left as one word, which is no value.
    """
    words: list[str] = []
    position = 0
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        end = -1
        if line[position] == "'" and words and words[-1] in ("default", "note"):
            end = quoted_end(line, position)
            if end < 0:
                end = len(line)
        else:
            end = position
        while end < len(line) and line[end] != " ":
            end += 1
        words.append(line[position:end])
        position = end
    return words


def split_names(text: str) -> list[str]:
    """The names of a list with commas; empty if it is wrong."""
    names: list[str] = []
    for piece in text.split(","):
        name = piece.strip()
        if not is_name(name) or name in names:
            return []
        names.append(name)
    return names
