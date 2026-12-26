"""The forms of names, types and default values in schema files."""

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"

SIMPLE_TYPES = ["int", "bigint", "bool", "text", "date", "timestamp"]
LONGEST_VARCHAR = 9999
MOST_DIGITS = 38


def _is_digits(text: str) -> bool:
    return text != "" and all(char in DIGITS for char in text)


def is_name(text: str) -> bool:
    if not text or text[0] not in LETTERS:
        return False
    return all(char in LETTERS or char in DIGITS or char == "_" for char in text)


def is_whole(text: str, least: int, most: int) -> bool:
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
        return is_whole(inside, 1, LONGEST_VARCHAR)
    if name == "decimal":
        digits, comma, scale = inside.partition(",")
        if not comma or not is_whole(digits, 1, MOST_DIGITS):
            return False
        return is_whole(scale, 0, int(digits))
    if name == "enum":
        words = inside.split(",")
        return all(is_name(word) for word in words) and len(set(words)) == len(words)
    return False


def enum_words(text: str) -> list[str]:
    """The words of a type enum(...), and none for all other types."""
    if not text.startswith("enum("):
        return []
    return text[len("enum(") : -1].split(",")


def varchar_length(text: str) -> int:
    """N of a type varchar(N)."""
    return int(text[len("varchar(") : -1])


def decimal_size(text: str) -> tuple[int, int]:
    """P and S of a type decimal(P,S)."""
    digits, _, scale = text[len("decimal(") : -1].partition(",")
    return int(digits), int(scale)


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


def is_note(text: str) -> bool:
    return is_quoted(text) and len(text) > 2


def unquoted(text: str) -> str:
    """The characters that a text in `'` stands for."""
    return text[1:-1].replace("''", "'")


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
