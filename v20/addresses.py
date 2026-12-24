"""IP addresses and networks, written in Python. The IPv4 and IPv6 classes come from one text each."""
import ast
import ipaddress
import re

ERRORS = '''
class AddressValueError(ValueError):
    pass


class NetmaskValueError(ValueError):
    pass
'''

PARSE4 = '''
def _octet(text):
    if not text:
        raise ValueError("Empty octet not permitted")
    if not (text.isascii() and text.isdigit()):
        raise ValueError("Only decimal digits permitted in %r" % text)
    if len(text) > 3:
        raise ValueError("At most 3 characters permitted in %r" % text)
    if text != "0" and text[0] == "0":
        raise ValueError("Leading zeros are not permitted in %r" % text)
    value = int(text)
    if value > 255:
        raise ValueError("Octet %d (> 255) not permitted" % value)
    return value


def _parse4(text):
    if not text:
        raise AddressValueError("Address cannot be empty")
    octets = text.split(".")
    if len(octets) != 4:
        raise AddressValueError("Expected 4 octets in %r" % text)
    value = 0
    try:
        for o in octets:
            value = value * 256 + _octet(o)
    except ValueError as exc:
        raise AddressValueError("%s in %r" % (exc, text)) from None
    return value


def _text4(ip):
    return f"{ip >> 24}.{ip >> 16 & 255}.{ip >> 8 & 255}.{ip & 255}"


def _long4(ip):
    return _text4(ip)


def _groups4(ip):
    return _text4(ip)


def _prefix4(text):
    if text.isascii() and text.isdigit():
        length = int(text)
        if 0 <= length <= 32:
            return length
    try:
        ip = _parse4(text)
    except AddressValueError:
        raise NetmaskValueError("%r is not a valid netmask" % text) from None
    for mask in (ip, ip ^ 0xFFFFFFFF):
        for length in range(33):
            if mask == 0xFFFFFFFF ^ (0xFFFFFFFF >> length):
                return length
    raise NetmaskValueError("%r is not a valid netmask" % text)
'''

PARSE6 = '''
def _hextet(text):
    for c in text:
        if c not in "0123456789abcdefABCDEF":
            raise ValueError("Only hex digits permitted in %r" % text)
    if len(text) > 4:
        raise ValueError("At most 4 characters permitted in %r" % text)
    return int(text, 16)


def _parse6(text):
    if not text:
        raise AddressValueError("Address cannot be empty")
    if len(text) > 45:
        shorten = text
        if len(shorten) > 100:
            shorten = f"{text[:45]}({len(text) - 90} chars elided){text[-45:]}"
        raise AddressValueError(f"At most 45 characters expected in {shorten!r}")
    parts = text.split(":", 9)
    if len(parts) < 3:
        raise AddressValueError("At least 3 parts expected in %r" % text)
    if "." in parts[-1]:
        try:
            low = _parse4(parts.pop())
        except AddressValueError as exc:
            raise AddressValueError("%s in %r" % (exc, text)) from None
        parts.append("%x" % (low >> 16))
        parts.append("%x" % (low & 0xFFFF))
    if len(parts) > 9:
        raise AddressValueError("At most 8 colons permitted in %r" % text)
    skip = -1
    for i in range(1, len(parts) - 1):
        if not parts[i]:
            if skip >= 0:
                raise AddressValueError("At most one '::' permitted in %r" % text)
            skip = i
    if skip >= 0:
        high = skip
        low_count = len(parts) - skip - 1
        if not parts[0]:
            high -= 1
            if high:
                raise AddressValueError("Leading ':' only permitted as part of '::' in %r" % text)
        if not parts[-1]:
            low_count -= 1
            if low_count:
                raise AddressValueError("Trailing ':' only permitted as part of '::' in %r" % text)
        skipped = 8 - (high + low_count)
        if skipped < 1:
            raise AddressValueError("Expected at most 7 other parts with '::' in %r" % text)
    else:
        if len(parts) != 8:
            raise AddressValueError("Exactly 8 parts expected without '::' in %r" % text)
        if not parts[0]:
            raise AddressValueError("Leading ':' only permitted as part of '::' in %r" % text)
        if not parts[-1]:
            raise AddressValueError("Trailing ':' only permitted as part of '::' in %r" % text)
        high = 8
        low_count = 0
        skipped = 0
    try:
        value = 0
        for i in range(high):
            value = value * 65536 + _hextet(parts[i])
        value = value << 16 * skipped
        for i in range(len(parts) - low_count, len(parts)):
            value = value * 65536 + _hextet(parts[i])
        return value
    except ValueError as exc:
        raise AddressValueError("%s in %r" % (exc, text)) from None


def _text6(ip):
    if ip >> 32 == 0xFFFF:
        return "::ffff:" + _text4(ip & 0xFFFFFFFF)
    digits = "%032x" % ip
    parts = ["%x" % int(digits[i:i + 4], 16) for i in range(0, 32, 4)]
    best = 0
    where = -1
    run = 0
    for i, part in enumerate(parts):
        run = run + 1 if part == "0" else 0
        if run > best:
            best = run
            where = i - run + 1
    if best < 2:
        return ":".join(parts)
    return ":".join(parts[:where]) + "::" + ":".join(parts[where + best:])


def _long6(ip):
    if ip >> 32 == 0xFFFF:
        return "0000:0000:0000:0000:0000:ffff:" + _text4(ip & 0xFFFFFFFF)
    return _groups6(ip)


def _groups6(ip):
    digits = "%032x" % ip
    return ":".join([digits[i:i + 4] for i in range(0, 32, 4)])


def _prefix6(text):
    if text.isascii() and text.isdigit():
        length = int(text)
        if 0 <= length <= 128:
            return length
    raise NetmaskValueError("%r is not a valid netmask" % text)
'''

# V is the version, BITS its number of bits, ONES the largest address.
CLASSES = '''
class IPvVAddress:
    version = V
    max_prefixlen = BITS

    def __init__(self, address):
        if isinstance(address, int):
            if address < 0:
                raise AddressValueError("%d (< 0) is not permitted as an IPvV address" % address)
            if address > ONES:
                raise AddressValueError("%d (>= 2**BITS) is not permitted as an IPvV address" % address)
            ip = address
        elif isinstance(address, bytes):
            if len(address) != BYTES:
                raise AddressValueError(f"{address!r} (len {len(address)} != BYTES) is not permitted as an IPvV address")
            ip = int.from_bytes(address, "big")
        else:
            text = str(address)
            if "/" in text:
                raise AddressValueError(f"Unexpected '/' in {address!r}")
            ip = _parseV(text)
        self._ip = ip

    def __int__(self):
        return self._ip

    def __index__(self):
        return self._ip

    def __str__(self):
        return _textV(self._ip)

    def __repr__(self):
        return "IPvVAddress(%r)" % _textV(self._ip)

    def __format__(self, fmt):
        if not fmt or fmt[-1] == "s":
            return format(_textV(self._ip), fmt)
        kind = fmt[-1]
        rest = fmt[:-1]
        if kind not in "xbnX" or rest not in ("", "#", "_", "#_"):
            raise TypeError("unsupported format string passed to IPvVAddress.__format__")
        if kind == "n":
            kind = "BASE"
        width = BITS if kind == "b" else BITS // 4
        if "_" in rest:
            width += width // 4 - 1
        if "#" in rest:
            width += 2
        return format(self._ip, f"{'#' if '#' in rest else ''}0{width}{'_' if '_' in rest else ''}{kind}")

    def __hash__(self):
        return hash(self._ip)

    def __eq__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        return self._ip == other._ip and self.version == other.version

    def __lt__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        if self.version != other.version:
            raise TypeError("%s and %s are not of the same version" % (self, other))
        return self._ip < other._ip

    def __le__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        return self < other or self == other

    def __gt__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        return not self < other and self != other

    def __ge__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        return not self < other

    def __add__(self, other):
        if not isinstance(other, int):
            return NotImplemented
        return IPvVAddress(self._ip + other)

    def __sub__(self, other):
        if not isinstance(other, int):
            return NotImplemented
        return IPvVAddress(self._ip - other)

    @property
    def packed(self):
        return self._ip.to_bytes(BYTES, "big")

    @property
    def compressed(self):
        return _textV(self._ip)

    @property
    def exploded(self):
        return _longV(self._ip)

    @property
    def reverse_pointer(self):
        return REVERSE

    ADDRESS_TESTS


class IPvVNetwork:
    version = V
    max_prefixlen = BITS

    def __init__(self, address, strict=True):
        length = BITS
        if isinstance(address, tuple):
            start = IPvVAddress(address[0])
            if len(address) > 1:
                length = _lengthV(address[1])
        elif isinstance(address, (int, bytes)):
            start = IPvVAddress(address)
        else:
            parts = str(address).split("/")
            if len(parts) > 2:
                raise AddressValueError(f"Only one '/' permitted in {address!r}")
            start = IPvVAddress(parts[0])
            if len(parts) > 1:
                length = _prefixV(parts[1])
        mask = ONES ^ (ONES >> length)
        if start._ip & mask != start._ip:
            if strict:
                raise ValueError(f"{start}/{length} has host bits set")
            start = IPvVAddress(start._ip & mask)
        self.network_address = start
        self.prefixlen = length
        self._mask = mask

    def __str__(self):
        return f"{self.network_address}/{self.prefixlen}"

    def __repr__(self):
        return "IPvVNetwork(%r)" % str(self)

    @property
    def netmask(self):
        return IPvVAddress(self._mask)

    @property
    def hostmask(self):
        return IPvVAddress(self._mask ^ ONES)

    @property
    def _last(self):
        return self.network_address._ip | (self._mask ^ ONES)

    @property
    def broadcast_address(self):
        return IPvVAddress(self._last)

    @property
    def num_addresses(self):
        return (self._mask ^ ONES) + 1

    @property
    def compressed(self):
        return str(self)

    @property
    def exploded(self):
        return f"{_groupsV(self.network_address._ip)}/{self.prefixlen}"

    @property
    def with_prefixlen(self):
        return str(self)

    @property
    def with_netmask(self):
        return f"{self.network_address}/{self.netmask}"

    @property
    def with_hostmask(self):
        return f"{self.network_address}/{self.hostmask}"

    def __hash__(self):
        return hash((self.network_address._ip, self._mask))

    def __eq__(self, other):
        if not isinstance(other, (IPv4Network, IPv6Network)):
            return NotImplemented
        return self.version == other.version and self.network_address._ip == other.network_address._ip and self.prefixlen == other.prefixlen

    def __lt__(self, other):
        if not isinstance(other, (IPv4Network, IPv6Network)):
            return NotImplemented
        if self.version != other.version:
            raise TypeError("%s and %s are not of the same version" % (self, other))
        return (self.network_address._ip, self.prefixlen) < (other.network_address._ip, other.prefixlen)

    def __le__(self, other):
        if not isinstance(other, (IPv4Network, IPv6Network)):
            return NotImplemented
        return self < other or self == other

    def __gt__(self, other):
        if not isinstance(other, (IPv4Network, IPv6Network)):
            return NotImplemented
        return not self < other and self != other

    def __ge__(self, other):
        if not isinstance(other, (IPv4Network, IPv6Network)):
            return NotImplemented
        return not self < other

    def __contains__(self, other):
        if self.version != other.version:
            return False
        if isinstance(other, (IPv4Network, IPv6Network)):
            return False
        return other._ip & self._mask == self.network_address._ip

    def __iter__(self):
        for ip in range(self.network_address._ip, self._last + 1):
            yield IPvVAddress(ip)

    def __getitem__(self, n):
        ip = self.network_address._ip + n if n >= 0 else self._last + n + 1
        if ip > self._last or ip < self.network_address._ip:
            raise IndexError("address out of range")
        return IPvVAddress(ip)

    def hosts(self):
        first = self.network_address._ip
        last = self._last
        if self.prefixlen < BITS - 1:
            first += 1
            last -= HOSTS_END
        for ip in range(first, last + 1):
            yield IPvVAddress(ip)

    def overlaps(self, other):
        return self.version == other.version and self.network_address._ip <= other._last and other.network_address._ip <= self._last

    def subnet_of(self, other):
        if self.version != other.version:
            raise TypeError(f"{self} and {other} are not of the same version")
        return other.network_address._ip <= self.network_address._ip and other._last >= self._last

    def supernet_of(self, other):
        if self.version != other.version:
            raise TypeError(f"{other} and {self} are not of the same version")
        return self.network_address._ip <= other.network_address._ip and self._last >= other._last

    def compare_networks(self, other):
        if self.version != other.version:
            raise TypeError("%s and %s are not of the same type" % (self, other))
        return -1 if self < other else 0 if self == other else 1

    def subnets(self, prefixlen_diff=1, new_prefix=None):
        if self.prefixlen == BITS:
            yield self
            return
        more = prefixlen_diff
        if new_prefix is not None:
            if new_prefix < self.prefixlen:
                raise ValueError("new prefix must be longer")
            if prefixlen_diff != 1:
                raise ValueError("cannot set prefixlen_diff and new_prefix")
            more = new_prefix - self.prefixlen
        if more < 0:
            raise ValueError("prefix length diff must be > 0")
        length = self.prefixlen + more
        if length > BITS:
            raise ValueError("prefix length diff %d is invalid for netblock %s" % (length, self))
        for ip in range(self.network_address._ip, self._last + 1, 1 << BITS - length):
            yield IPvVNetwork((ip, length))

    def supernet(self, prefixlen_diff=1, new_prefix=None):
        if self.prefixlen == 0:
            return self
        less = prefixlen_diff
        if new_prefix is not None:
            if new_prefix > self.prefixlen:
                raise ValueError("new prefix must be shorter")
            if prefixlen_diff != 1:
                raise ValueError("cannot set prefixlen_diff and new_prefix")
            less = self.prefixlen - new_prefix
        length = self.prefixlen - less
        if length < 0:
            raise ValueError("current prefixlen is %d, cannot have a prefixlen_diff of %d" % (self.prefixlen, less))
        return IPvVNetwork((self.network_address._ip & (self._mask << less), length))

    def address_exclude(self, other):
        if self.version != other.version:
            raise TypeError("%s and %s are not of the same version" % (self, other))
        if not other.subnet_of(self):
            raise ValueError("%s not contained in %s" % (other, self))
        here = self
        while here.prefixlen < other.prefixlen:
            half = here.prefixlen + 1
            low = IPvVNetwork((here.network_address._ip, half))
            high = IPvVNetwork((here.network_address._ip + (1 << BITS - half), half))
            if other.subnet_of(low):
                yield high
                here = low
            else:
                yield low
                here = high

    NETWORK_TESTS


class IPvVInterface(IPvVAddress):
    def __init__(self, address):
        if isinstance(address, tuple):
            start = IPvVAddress(address[0])
        elif isinstance(address, int):
            start = IPvVAddress(address)
        else:
            start = IPvVAddress(str(address).partition("/")[0])
        super().__init__(start._ip)
        self.network = IPvVNetwork(address, False)

    @property
    def ip(self):
        return IPvVAddress(self._ip)

    @property
    def netmask(self):
        return self.network.netmask

    @property
    def hostmask(self):
        return self.network.hostmask

    @property
    def with_prefixlen(self):
        return str(self)

    @property
    def with_netmask(self):
        return f"{self.ip}/{self.netmask}"

    @property
    def with_hostmask(self):
        return f"{self.ip}/{self.hostmask}"

    def __str__(self):
        return f"{_textV(self._ip)}/{self.network.prefixlen}"

    def __repr__(self):
        return "IPvVInterface(%r)" % str(self)

    def __format__(self, fmt):
        if fmt and fmt[-1] != "s":
            return format(self.ip, fmt)
        return format(str(self), fmt)

    def __hash__(self):
        return hash((self._ip, self.network.prefixlen))

    def __eq__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        if not isinstance(other, (IPv4Interface, IPv6Interface)):
            return False
        return self.version == other.version and self._ip == other._ip and self.network == other.network

    def __lt__(self, other):
        if not isinstance(other, (IPv4Address, IPv6Address)):
            return NotImplemented
        if self.version != other.version:
            raise TypeError("%s and %s are not of the same version" % (self, other))
        if not isinstance(other, (IPv4Interface, IPv6Interface)):
            return False
        return self.network < other.network or self.network == other.network and self._ip < other._ip


def _lengthV(value):
    if isinstance(value, int):
        if not 0 <= value <= BITS:
            raise NetmaskValueError("%r is not a valid netmask" % value)
        return value
    return _prefixV(value)


def _summaryV(first, last):
    out = []
    while first <= last:
        bits = 0
        while bits < BITS and first >> bits & 1 == 0 and first + (2 << bits) - 1 <= last:
            bits += 1
        out.append(IPvVNetwork((first, BITS - bits)))
        first += 1 << bits
    return out
'''

FUNCTIONS = '''
def ip_address(address):
    try:
        return IPv4Address(address)
    except (AddressValueError, NetmaskValueError):
        pass
    try:
        return IPv6Address(address)
    except (AddressValueError, NetmaskValueError):
        pass
    raise ValueError(f"{address!r} does not appear to be an IPv4 or IPv6 address")


def ip_network(address, strict=True):
    try:
        return IPv4Network(address, strict)
    except (AddressValueError, NetmaskValueError):
        pass
    try:
        return IPv6Network(address, strict)
    except (AddressValueError, NetmaskValueError):
        pass
    raise ValueError(f"{address!r} does not appear to be an IPv4 or IPv6 network")


def ip_interface(address):
    try:
        return IPv4Interface(address)
    except (AddressValueError, NetmaskValueError):
        pass
    try:
        return IPv6Interface(address)
    except (AddressValueError, NetmaskValueError):
        pass
    raise ValueError(f"{address!r} does not appear to be an IPv4 or IPv6 interface")


def summarize_address_range(first, last):
    if first.version != last.version:
        raise TypeError("%s and %s are not of the same version" % (first, last))
    if first > last:
        raise ValueError("last IP address must be greater than first")
    if isinstance(first, IPv4Address):
        yield from _summary4(first._ip, last._ip)
    else:
        yield from _summary6(first._ip, last._ip)


def collapse_addresses(addresses):
    nets = []
    for a in addresses:
        if isinstance(a, IPv4Address):
            net = IPv4Network((a._ip, 32))
        elif isinstance(a, IPv6Address):
            net = IPv6Network((a._ip, 128))
        else:
            net = a
        if nets and nets[-1].version != net.version:
            raise TypeError("%s and %s are not of the same version" % (a, nets[-1]))
        nets.append(net)
    out = []
    for net in sorted(nets):
        if out and out[-1]._last >= net._last:
            continue
        out.append(net)
        while len(out) > 1 and out[-1].prefixlen == out[-2].prefixlen and out[-1].prefixlen > 0 and out[-1].supernet() == out[-2].supernet():
            out.pop()
            out.append(out.pop().supernet())
    yield from out
'''

PRIVATE = {4: "0.0.0.0/8 10.0.0.0/8 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.0.0.170/31 192.0.2.0/24 192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 203.0.113.0/24 240.0.0.0/4 255.255.255.255/32",
           6: "::1/128 ::/128 ::ffff:0:0/96 64:ff9b:1::/48 100::/64 2001::/23 2001:db8::/32 2002::/16 3fff::/20 fc00::/7 fe80::/10"}
EXCEPT = {4: "192.0.0.9/32 192.0.0.10/32", 6: "2001:1::1/128 2001:1::2/128 2001:3::/32 2001:4:112::/48 2001:20::/28 2001:30::/28"}
SETS = {4: {"loopback": "127.0.0.0/8", "multicast": "224.0.0.0/4", "reserved": "240.0.0.0/4", "link_local": "169.254.0.0/16", "unspecified": "0.0.0.0/32"},
        6: {"loopback": "::1/128", "multicast": "ff00::/8", "reserved": "::/8 100::/8 200::/7 400::/6 800::/5 1000::/4 4000::/3 6000::/3 8000::/3 a000::/3 c000::/3 e000::/4 f000::/5 f800::/6 fe00::/9", "link_local": "fe80::/10", "unspecified": "::/128", "site_local": "fec0::/10"}}


def ranges(text):
    return [(int(n.network_address), int(n.broadcast_address)) for n in map(ipaddress.ip_network, text.split())]


def within(text, *names):
    """A test that every name lies in one and the same of the networks."""
    return "(" + " or ".join("(" + " and ".join(f"{a} <= {n} <= {b}" for n in names) + ")" for a, b in ranges(text)) + ")"


def tests(v):
    """The is_... properties of addresses and of networks."""
    one, two = [], []

    def add(out, name, *body):
        out.append("@property\ndef is_" + name + "(self):\n" + "".join(f"    {b}\n" for b in body))
    mapped = lambda name: [f"if self._ip >> 32 == 65535:", f"    return IPv4Address(self._ip & 0xFFFFFFFF).is_{name}"] if v == 6 and name != "site_local" else []
    ends = ["a = self.network_address._ip", "b = self._last"]
    for name, nets in SETS[v].items():
        add(one, name, *mapped(name), "ip = self._ip", "return " + within(nets, "ip"))
        if name in ("reserved", "multicast", "link_local", "unspecified", "loopback", "site_local"):
            add(two, name, f"return self.network_address.is_{name} and self.broadcast_address.is_{name}")
    add(one, "private", *mapped("private"), "ip = self._ip", f"return {within(PRIVATE[v], 'ip')} and not {within(EXCEPT[v], 'ip')}")
    shared = "not 1681915904 <= self._ip <= 1686110207 and " if v == 4 else ""
    add(one, "global", *mapped("global"), f"return {shared}not self.is_private")
    add(two, "private", *ends, f"return {within(PRIVATE[v], 'a', 'b')} and not {within(EXCEPT[v], 'a')} and not {within(EXCEPT[v], 'b')}")
    add(two, "global", "return not (self.network_address._ip >= 1681915904 and self._last <= 1686110207) and not self.is_private" if v == 4 else "return not self.is_private")
    if v == 6:
        one.append("@property\ndef ipv4_mapped(self):\n    return IPv4Address(self._ip & 0xFFFFFFFF) if self._ip >> 32 == 65535 else None\n")
        one.append("@property\ndef scope_id(self):\n    return None\n")
    return ["\n".join(x).replace("\n", "\n    ").strip() for x in (one, two)]


def classes(v):
    bits = {4: 32, 6: 128}[v]
    address, network = tests(v)
    reverse = '".".join(_text4(self._ip).split(".")[::-1]) + ".in-addr.arpa"' if v == 4 else '".".join(("%032x" % self._ip)[::-1]) + ".ip6.arpa"'
    text = CLASSES.replace("ADDRESS_TESTS", address).replace("NETWORK_TESTS", network).replace("REVERSE", reverse).replace("HOSTS_END", "1" if v == 4 else "0")
    text = text.replace("BYTES", str(bits // 8)).replace("BITS", str(bits)).replace("ONES", str(2 ** bits - 1)).replace("BASE", "b" if v == 4 else "x")
    for name in ("IPv", "_parse", "_text", "_long", "_groups", "_prefix", "_length", "_summary"):
        text = text.replace(name + "V", f"{name}{v}")
    return text.replace("version = V", f"version = {v}")


PUBLIC = {"IPv4Interface", "IPv6Interface", "ip_interface", "IPv4Address", "IPv6Address", "IPv4Network", "IPv6Network", "ip_address", "ip_network", "summarize_address_range", "collapse_addresses", "AddressValueError", "NetmaskValueError"}


def needed(text, used):
    """The definitions in the text that these names lead to."""
    tree = ast.parse(text)
    named = lambda d: d.targets[0].id if isinstance(d, ast.Assign) else getattr(d, "name", None)
    defined = {named(d): d for d in tree.body if named(d)}
    keep, todo = set(), list(used)
    while todo:
        name = todo.pop()
        if name in defined and name not in keep:
            keep.add(name)
            todo += [n.id for n in ast.walk(defined[name]) if isinstance(n, ast.Name)]
    tree.body = [d for d in tree.body if named(d) in keep or isinstance(d, ast.Import) and any(isinstance(n, ast.Name) and n.id == d.names[0].name for k in keep for n in ast.walk(defined[k]))]
    return tree


def source(used, octets):
    """The part of the module that a program needs. Without IPv6 the tests for two versions name only one.
    Only a program that has bytes itself (octets) gets the parts that work with them."""
    if all(u.startswith("IPv4") or u.endswith("ValueError") for u in used):
        text = ERRORS + PARSE4 + classes(4).replace("(IPv4Address, IPv6Address)", "IPv4Address").replace("(IPv4Network, IPv6Network)", "IPv4Network").replace("(IPv4Interface, IPv6Interface)", "IPv4Interface")
    else:
        text = ERRORS + PARSE4 + PARSE6 + classes(4) + classes(6) + FUNCTIONS
    if not octets:
        text = re.sub(r"        elif isinstance\(address, bytes\):\n(            .*\n)+", "", text)
        text = re.sub(r"    @property\n    def packed\(self\):\n.*\n\n", "", text).replace("(int, bytes)", "int")
    return needed(text, used)
