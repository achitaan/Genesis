"""Which changes of a type keep every value."""


def sizes_of(type_name: str) -> list[int]:
    """The numbers of `varchar(N)` or `decimal(P,S)`."""
    return [int(size) for size in type_name[type_name.find("(") + 1:-1].split(",")]


def is_safe(before: str, after: str) -> bool:
    if before == after or after == "text":
        return True
    if (before, after) in [("int", "bigint"), ("date", "timestamp")]:
        return True
    if before.startswith("varchar") and after.startswith("varchar"):
        return sizes_of(after)[0] >= sizes_of(before)[0]
    if not after.startswith("decimal"):
        return False
    precision, scale = sizes_of(after)
    if before == "int":
        return precision - scale >= 10
    if before == "bigint":
        return precision - scale >= 19
    if before.startswith("decimal"):
        old_precision, old_scale = sizes_of(before)
        return scale >= old_scale and precision - scale >= old_precision - old_scale
    return False
