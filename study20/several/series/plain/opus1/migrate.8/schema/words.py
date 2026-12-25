"""The forms of names, types and default values in schema files."""

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
PATH_CHARACTERS = LETTERS + LETTERS.upper() + DIGITS + "_.-/"

SIMPLE_TYPES = ["int", "bigint", "bool", "text", "date", "timestamp"]
LONGEST_VARCHAR = 9999
MOST_DIGITS = 38


def _is_digits(text: str) -> bool:
    return text != "" and all(char in DIGITS for char in text)


def is_name(text: str) -> bool:
    if not text or text[0] not in LETTERS:
        return False
    return all(char in LETTERS or char in DIGITS or char == "_" for char in text)


def is_path(text: str) -> bool:
    """Whether the text can stand after `include`."""
    if text == "" or text.startswith("/"):
        return False
    return all(char in PATH_CHARACTERS for char in text)


def is_whole_between(text: str, least: int, most: int) -> bool:
    """Whether the text is a number in this range without leading zeros."""
    if not _is_digits(text) or len(text) > 4 or (text[0] == "0" and text != "0"):
        return False
    return least <= int(text) <= most


def is_type(text: str) -> bool:
    if text in SIMPLE_TYPES:
        return True
    name, bracket, rest = text.partition("(")
    if not bracket or not rest.endswith(")"):
        return False
    inside = rest[:-1]
    if name == "varchar":
        return is_whole_between(inside, 1, LONGEST_VARCHAR)
    if name == "enum":
        words = inside.split(",")
        return all(is_name(word) for word in words) and len(set(words)) == len(words)
    if name == "decimal":
        digits, comma, scale = inside.partition(",")
        if not comma or not is_whole_between(digits, 1, MOST_DIGITS):
            return False
        return is_whole_between(scale, 0, int(digits))
    return False


def enum_words(schema_type: str) -> list[str]:
    """The words of an enum; none for all other types."""
    name, _, rest = schema_type.partition("(")
    return rest[:-1].split(",") if name == "enum" else []


def type_numbers(schema_type: str) -> list[int]:
    """The numbers in the brackets of a varchar or decimal; none for other types."""
    if enum_words(schema_type):
        return []
    inside = schema_type.partition("(")[2].rstrip(")")
    return [int(part) for part in inside.split(",")] if inside else []


def is_whole_number(text: str) -> bool:
    """Whether a default value is a number without a point."""
    return _is_digits(text[1:] if text.startswith("-") else text)


def is_number(text: str) -> bool:
    whole, point, decimals = text.partition(".")
    return is_whole_number(whole) and (not point or _is_digits(decimals))


def is_truth(text: str) -> bool:
    return text in ("true", "false")


def is_quoted(text: str) -> bool:
    """Whether a default value is a text in `'`, with `''` for one `'`."""
    if len(text) < 2 or text[0] != "'" or text[-1] != "'":
        return False
    return "'" not in text[1:-1].replace("''", "")


def unquoted(text: str) -> str:
    """What a text in `'` stands for."""
    return text[1:-1].replace("''", "'")


def quoted_length(text: str) -> int:
    """The number of characters in a text in `'`."""
    return len(unquoted(text))


def split_words(line: str) -> list[str]:
    """The words of a line; a text in `'` is one word, with its spaces.

    A text without an end becomes a word that no form allows.
    """
    words: list[str] = []
    position = 0
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        start = position
        in_quotes = False
        while position < len(line) and (in_quotes or line[position] != " "):
            if line[position] == "'":
                in_quotes = not in_quotes
            position += 1
        words.append(line[start:position])
    return words
