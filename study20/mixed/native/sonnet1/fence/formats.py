"""Sets and reports as text, csv and json."""

from items import ICMP, MAX_ADDRESS, MAX_PORT, UDP_BASE, address_text


class Field:
    """One value of a report line in its csv and json forms."""

    def __init__(self, key: str, plain: str, json: str):
        self.key = key
        self.plain = plain
        self.json = json


def json_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def string_field(key: str, value: str) -> Field:
    return Field(key, value, json_string(value))


def number_field(key: str, value: int) -> Field:
    return Field(key, str(value), str(value))


def flag_field(key: str, value: bool) -> Field:
    return Field(key, "yes" if value else "no", "true" if value else "false")


def list_field(key: str, values: list[int]) -> Field:
    plain = " ".join([str(v) for v in values])
    return Field(key, plain, "[" + ",".join([str(v) for v in values]) + "]")


def table_lines(keys: list[str], rows: list[list[Field]], style: str) -> list[str]:
    lines: list[str] = []
    if style == "csv":
        lines.append(",".join(keys))
        for row in rows:
            lines.append(",".join([f.plain for f in row]))
    else:
        for row in rows:
            lines.append("{" + ",".join([json_string(f.key) + ":" + f.json for f in row]) + "}")
    return lines


def address_set(ranges: list[tuple[int, int]]) -> str:
    if len(ranges) == 1 and ranges[0][0] == 0 and ranges[0][1] == MAX_ADDRESS:
        return "any"
    parts: list[str] = []
    for low, high in ranges:
        if low == high:
            parts.append(address_text(low))
        else:
            parts.append(address_text(low) + "-" + address_text(high))
    return " ".join(parts)


def port_parts(ranges: list[tuple[int, int]], protocol: str, base: int) -> list[str]:
    parts: list[str] = []
    for low, high in ranges:
        first = max(low - base, 0)
        last = min(high - base, MAX_PORT)
        if first > last:
            continue
        if first == 0 and last == MAX_PORT:
            parts.append(protocol)
        elif first == last:
            parts.append(protocol + "/" + str(first))
        else:
            parts.append(protocol + "/" + str(first) + "-" + str(last))
    return parts


def service_set(ranges: list[tuple[int, int]]) -> str:
    if len(ranges) == 1 and ranges[0][0] == 0 and ranges[0][1] == ICMP:
        return "any"
    parts = port_parts(ranges, "tcp", 0) + port_parts(ranges, "udp", UDP_BASE)
    if len(ranges) > 0 and ranges[-1][1] == ICMP:
        parts.append("icmp")
    return " ".join(parts)
