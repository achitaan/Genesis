"""Which changes of a type keep every value."""
from schema.model import enum_words


def digits_before_point(kind: str) -> int:
    """How many digits before the point the numbers of a type can have."""
    if kind == "int":
        return 10
    if kind == "bigint":
        return 19
    sizes = decimal_sizes(kind)
    return sizes[0] - sizes[1]


def decimal_sizes(kind: str) -> list[int]:
    """P and S of a decimal(P,S)."""
    return [int(part) for part in kind[len("decimal("):-1].split(",")]


def varchar_size(kind: str) -> int:
    return int(kind[len("varchar("):-1])


def missing_words(old: str, new: str) -> list[str]:
    """The words of an enum that another type does not have."""
    known = enum_words(new)
    return [word for word in enum_words(old) if word not in known]


def is_safe(old: str, new: str) -> bool:
    """Whether every value of the old type fits into the new one."""
    if new == "text" or old == new:
        return True
    if old == "int" and new == "bigint":
        return True
    if old == "date" and new == "timestamp":
        return True
    words = enum_words(old)
    if len(words) > 0 and new.startswith("varchar"):
        return max([len(word) for word in words]) <= varchar_size(new)
    if len(words) > 0 and new.startswith("enum"):
        return len(missing_words(old, new)) == 0
    if old.startswith("varchar") and new.startswith("varchar"):
        return varchar_size(new) >= varchar_size(old)
    if not new.startswith("decimal"):
        return False
    if old.startswith("decimal"):
        if decimal_sizes(new)[1] < decimal_sizes(old)[1]:
            return False
    elif old != "int" and old != "bigint":
        return False
    return digits_before_point(new) >= digits_before_point(old)
