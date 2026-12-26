"""Which changes of a type cannot lose or refuse a value."""


def type_base(type_name: str) -> str:
    """The type without its sizes."""
    opening = type_name.find("(")
    return type_name if opening < 0 else type_name[:opening]


def type_sizes(type_name: str) -> list[int]:
    opening = type_name.find("(")
    if opening < 0:
        return []
    return [int(part) for part in type_name[opening + 1:-1].split(",")]


def is_safe_type_change(old: str, new: str) -> bool:
    before = type_base(old)
    after = type_base(new)
    if after == "text":
        return True
    if before == "int" and after == "bigint":
        return True
    if before == "date" and after == "timestamp":
        return True
    if after == "varchar" and before == "varchar":
        return type_sizes(new)[0] >= type_sizes(old)[0]
    if after != "decimal":
        return False
    digits = type_sizes(new)[0] - type_sizes(new)[1]
    if before == "int":
        return digits >= 10
    if before == "bigint":
        return digits >= 19
    if before != "decimal":
        return False
    old_sizes = type_sizes(old)
    return type_sizes(new)[1] >= old_sizes[1] and digits >= old_sizes[0] - old_sizes[1]
