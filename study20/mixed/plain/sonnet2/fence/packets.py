"""The packet file of `test`."""
import files
import items
from errors import Rejected, Unusable


def _service(text):
    if text == "icmp":
        return items.ICMP
    if text.startswith(("tcp/", "udp/")) and "-" not in text:
        value = items.service_item(text)
        if value is not None:
            return value[0][0]
    return None


def read(path):
    """[(line number, source, target, service)]"""
    try:
        lines = files.read_lines(path)
    except (OSError, ValueError) as error:
        raise Unusable(str(error))
    packets, wrong = [], []
    for number, parts in lines:
        values = [None]
        if len(parts) == 3:
            values = [items.parse_address(parts[0]),
                      items.parse_address(parts[1]), _service(parts[2])]
        if None in values:
            wrong.append("%s:%d: bad packet" % (path, number))
        else:
            packets.append((number, *values))
    if wrong:
        raise Rejected(wrong)
    return packets
