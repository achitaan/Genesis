"""A byte-compression bench: run chains of codecs over text and report sizes.

Input lines:
    text NAME ANYTHING...        store a sample (escapes \\n \\t \\xNN work)
    repeat NAME COUNT CHUNK      store CHUNK repeated COUNT times
    pack NAME CODEC[+CODEC...]   compress, verify the round trip, print the result
    unpack HEX CODEC[+CODEC...]  decompress a hex string
    rank NAME                    try the usual chains and sort them by size
    entropy NAME                 order-0 entropy and the most common bytes
"""
import heapq
import math
import struct
import sys
import zlib
from collections import Counter

CODECS = {}


class CorruptData(Exception):
    pass


class UsageError(Exception):
    pass


def codec(name):
    """Class decorator: register an encode/decode pair under a short name."""
    def register(cls):
        CODECS[name] = cls
        return cls
    return register


# ---------------------------------------------------------------- integers

def put_varint(out, value):
    while value >= 0x80:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)


def get_varint(data, pos):
    value = shift = 0
    while True:
        if pos >= len(data):
            raise CorruptData("truncated integer")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return value, pos
        if shift > 35:
            raise CorruptData("integer too long")


# ---------------------------------------------------------------- codecs

@codec("rle")
class RunLength:
    """PackBits: 0..127 copies n+1 literals, 129..255 repeats a byte 257-n times."""

    @staticmethod
    def encode(data):
        out = bytearray()
        literal = bytearray()

        def flush():
            while literal:
                chunk = literal[:128]
                out.append(len(chunk) - 1)
                out.extend(chunk)
                del literal[:128]

        i = 0
        while i < len(data):
            j = i
            while j < len(data) and data[j] == data[i] and j - i < 128:
                j += 1
            if j - i >= 3:
                flush()
                out += bytes((257 - (j - i), data[i]))
            else:
                literal += data[i:j]
            i = j
        flush()
        return bytes(out)

    @staticmethod
    def decode(data):
        out = bytearray()
        stream = iter(data)
        for head in stream:
            if head == 128:
                continue
            wanted = head + 1 if head < 128 else 1
            chunk = bytes(b for _, b in zip(range(wanted), stream))
            if len(chunk) < wanted:
                raise CorruptData("run-length data ends early")
            out += chunk if head < 128 else chunk * (257 - head)
        return bytes(out)


@codec("mtf")
class MoveToFront:
    @staticmethod
    def encode(data):
        table = list(range(256))
        out = bytearray()
        for byte in data:
            where = table.index(byte)
            out.append(where)
            table.insert(0, table.pop(where))
        return bytes(out)

    @staticmethod
    def decode(data):
        table = list(range(256))
        out = bytearray()
        for where in data:
            byte = table.pop(where)
            out.append(byte)
            table.insert(0, byte)
        return bytes(out)


@codec("bwt")
class BurrowsWheeler:
    """The transform of all rotations, preceded by the row of the original."""

    @staticmethod
    def encode(data):
        doubled = data + data
        size = len(data)
        rows = sorted(range(size), key=lambda i: doubled[i:i + size])
        origin = rows.index(0) if rows else 0
        return struct.pack(">H", origin) + bytes(data[i - 1] for i in rows)

    @staticmethod
    def decode(data):
        if len(data) < 2:
            raise CorruptData("missing row number")
        (origin,), last = struct.unpack(">H", data[:2]), data[2:]
        if not last:
            return b""
        if origin >= len(last):
            raise CorruptData("row number out of range")
        follow = sorted(range(len(last)), key=last.__getitem__)
        out = bytearray()
        row = origin
        for _ in last:
            row = follow[row]
            out.append(last[row])
        return bytes(out)


@codec("lz")
class SlidingWindow:
    """LZ77 tokens: varint literal count, literals, varint length, varint distance."""

    MIN_MATCH = 4
    WINDOW = 4096

    @classmethod
    def encode(cls, data):
        out = bytearray()
        chains = {}
        start = i = 0
        while i < len(data):
            key = data[i:i + cls.MIN_MATCH]
            length, distance = cls.longest(data, i, chains.get(key, ()))
            step = length or 1
            if length:
                put_varint(out, i - start)
                out += data[start:i]
                put_varint(out, length)
                put_varint(out, distance)
                start = i + length
            for k in range(i, min(i + step, len(data) - cls.MIN_MATCH + 1)):
                chains.setdefault(data[k:k + cls.MIN_MATCH], []).append(k)
            i += step
        if start < len(data):
            put_varint(out, len(data) - start)
            out += data[start:]
        return bytes(out)

    @classmethod
    def longest(cls, data, i, candidates):
        best = (0, 0)
        for j in reversed(candidates):
            if i - j > cls.WINDOW:
                break
            n = cls.MIN_MATCH
            while i + n < len(data) and data[j + n] == data[i + n]:
                n += 1
            if n > best[0]:
                best = (n, i - j)
        return best

    @staticmethod
    def decode(data):
        out = bytearray()
        pos = 0
        while pos < len(data):
            count, pos = get_varint(data, pos)
            if pos + count > len(data):
                raise CorruptData("literals run past the end")
            out += data[pos:pos + count]
            pos += count
            if pos == len(data):
                break
            length, pos = get_varint(data, pos)
            distance, pos = get_varint(data, pos)
            if not 0 < distance <= len(out):
                raise CorruptData(f"distance {distance} reaches before the start")
            if length > 1 << 20:
                raise CorruptData("match too long")
            for _ in range(length):
                out.append(out[-distance])
        return bytes(out)


@codec("huff")
class CanonicalHuffman:
    """Varint size, symbol count - 1, (symbol, length) pairs, then the bits."""

    @staticmethod
    def code_lengths(data):
        heap = [(n, symbol, (symbol,)) for symbol, n in Counter(data).items()]
        lengths = dict.fromkeys((entry[1] for entry in heap), 0)
        if len(heap) == 1:
            return {heap[0][1]: 1}
        heapq.heapify(heap)
        while len(heap) > 1:
            n1, tie1, group1 = heapq.heappop(heap)
            n2, tie2, group2 = heapq.heappop(heap)
            for symbol in group1 + group2:
                lengths[symbol] += 1
            heapq.heappush(heap, (n1 + n2, min(tie1, tie2), group1 + group2))
        return lengths

    @staticmethod
    def assign(lengths):
        code = previous = 0
        codes = {}
        for symbol, length in sorted(lengths.items(), key=lambda kv: (kv[1], kv[0])):
            code <<= length - previous
            codes[symbol] = format(code, f"0{length}b")
            code += 1
            previous = length
        return codes

    @classmethod
    def encode(cls, data):
        out = bytearray()
        put_varint(out, len(data))
        if not data:
            return bytes(out)
        lengths = cls.code_lengths(data)
        out.append(len(lengths) - 1)
        for pair in sorted(lengths.items()):
            out += bytes(pair)
        codes = cls.assign(lengths)
        bits = "".join(codes[b] for b in data)
        bits += "0" * (-len(bits) % 8)
        return bytes(out) + int(bits, 2).to_bytes(len(bits) // 8, "big")

    @classmethod
    def decode(cls, data):
        size, pos = get_varint(data, 0)
        if size == 0:
            return b""
        if pos >= len(data):
            raise CorruptData("missing code table")
        body = pos + 1 + 2 * (data[pos] + 1)
        table = data[pos + 1:body]
        if len(table) < body - pos - 1 or 0 in table[1::2]:
            raise CorruptData("bad code table")
        symbols = {c: s for s, c in cls.assign(dict(zip(table[::2], table[1::2]))).items()}
        out = bytearray()
        code = ""
        for byte in data[body:]:
            for bit in f"{byte:08b}":
                code += bit
                if code in symbols:
                    out.append(symbols[code])
                    code = ""
                    if len(out) == size:
                        return bytes(out)
        raise CorruptData("bit stream ends early")


# ---------------------------------------------------------------- commands

def parse_chain(text):
    names = text.split("+")
    for name in names:
        if name not in CODECS:
            raise UsageError(f"unknown codec {name!r}; have {', '.join(sorted(CODECS))}")
    return [CODECS[name] for name in names]


def compress(data, chain):
    for step in chain:
        data = step.encode(data)
    return data


def expand(data, chain):
    for step in reversed(chain):
        data = step.decode(data)
    return data


def unescape(text):
    try:
        return text.encode("latin-1", "backslashreplace").decode("unicode_escape").encode()
    except UnicodeDecodeError as error:
        raise UsageError(f"bad escape: {error.reason}") from None


def percent(part, whole):
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def hexdump(data, width=24, limit=3):
    for offset in range(0, min(len(data), width * limit), width):
        print(f"    {offset:04x}  {data[offset:offset + width].hex(' ')}")
    if len(data) > width * limit:
        print(f"    ... {len(data) - width * limit} more bytes")


class Bench:
    CHAINS = ("rle", "huff", "lz", "lz+huff", "bwt+rle", "bwt+mtf+huff", "bwt+mtf+rle+huff")

    def __init__(self):
        self.samples = {}

    def sample(self, name):
        if name not in self.samples:
            raise UsageError(f"no sample named {name!r}")
        return self.samples[name]

    def store(self, name, data):
        if len(data) > 0xFFFF:
            raise UsageError("samples are limited to 65535 bytes")
        self.samples[name] = data
        print(f"  {name}: {len(data)} bytes, crc {zlib.crc32(data):08x}")

    def cmd_text(self, rest):
        name, _, body = rest.partition(" ")
        self.store(name, unescape(body))

    def cmd_repeat(self, rest):
        name, count, chunk = rest.split(" ", 2)
        self.store(name, unescape(chunk) * int(count))

    def cmd_pack(self, rest):
        name, chain_text = rest.split()
        data, chain = self.sample(name), parse_chain(chain_text)
        packed = compress(data, chain)
        assert expand(packed, chain) == data
        print(f"  {len(data)} -> {len(packed)} bytes ({percent(len(packed), len(data))})")
        hexdump(packed)

    def cmd_unpack(self, rest):
        text, chain_text = rest.split()
        print(f"  {expand(bytes.fromhex(text), parse_chain(chain_text))!r}")

    def cmd_rank(self, rest):
        data = self.sample(rest)
        sizes = {name: len(compress(data, parse_chain(name))) for name in self.CHAINS}
        for name, size in sorted(sizes.items(), key=lambda item: item[1]):
            print(f"  {name:<18}{size:>6}  {percent(size, len(data)):>7}")

    def cmd_entropy(self, rest):
        data = self.sample(rest)
        counts = Counter(data)
        bits = sum(n * math.log2(len(data) / n) for n in counts.values())
        print(f"  {bits / len(data) if data else 0:.3f} bits/byte, {len(counts)} symbols")
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        print("  " + " ".join(f"{bytes([b])!r}={n}"[1:] for b, n in ranked[:5]))


def main():
    bench = Bench()
    for number, line in enumerate(sys.stdin, 1):
        line = line.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        print(line)
        command, _, rest = line.partition(" ")
        action = getattr(bench, "cmd_" + command, None)
        try:
            if action is None:
                raise UsageError(f"unknown command {command!r}")
            action(rest)
        except CorruptData as error:
            print(f"  corrupt data: {error}")
        except UsageError as error:
            print(f"  line {number}: {error}")
        except ValueError:
            print(f"  line {number}: bad arguments for {command}")


if __name__ == "__main__":
    main()
