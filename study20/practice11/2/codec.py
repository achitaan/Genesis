"""Compression workbench: several codecs, pipelines of them, shown as hex.

Commands, one per line:

    text NAME "STRING"           define a buffer (Python-style escapes)
    hex NAME BYTES               define a buffer from hex digits
    repeat NAME COUNT "STRING"   define a buffer from a repeated string
    pack NAME CODEC[+CODEC...]   compress, show a dump and verify the round trip
    unpack CODEC[+...] HEX       decompress a container given as hex
    compare NAME                 try every codec and some useful pipelines

A container is: magic "CW", CRC-32 of the original data, payload.
"""

import abc
import ast
import binascii
import io
import struct
import sys
from collections import Counter
from heapq import heapify, heappop, heappush
from itertools import groupby

HEADER = struct.Struct(">2sI")
MAGIC = b"CW"
MAX_OUTPUT = 1 << 16


class CodecError(Exception):
    """Compressed data or a command is invalid."""


# --- Primitive readers and writers -----------------------------------------

def write_varint(out: io.BytesIO, value: int) -> None:
    while value > 0x7F:
        out.write(bytes([value & 0x7F | 0x80]))
        value >>= 7
    out.write(bytes([value]))


class ByteReader(io.BytesIO):
    def exactly(self, size: int) -> bytes:
        data = self.read(size)
        if len(data) != size:
            raise CodecError(f"data ends early: wanted {size} byte(s), got {len(data)}")
        return data

    def byte(self) -> int:
        return self.exactly(1)[0]

    def varint(self) -> int:
        value = 0
        for shift in range(0, 35, 7):
            byte = self.byte()
            value |= (byte & 0x7F) << shift
            if byte < 0x80:
                return value
        raise CodecError("number is too long")

    def length(self) -> int:
        """A varint announcing output size, bounded to resist hostile input."""
        if (value := self.varint()) > MAX_OUTPUT:
            raise CodecError(f"declared length {value} is too large")
        return value


# --- Codecs ----------------------------------------------------------------

class Codec(abc.ABC):
    """Subclasses register themselves under their class keyword 'name'."""

    registry: dict[str, "Codec"] = {}
    name: str

    def __init_subclass__(cls, *, name: str, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.name = name
        Codec.registry[name] = cls()

    @abc.abstractmethod
    def encode(self, data: bytes) -> bytes:
        ...

    @abc.abstractmethod
    def decode(self, data: bytes) -> bytes:
        ...


class RunLength(Codec, name="rle"):
    """Runs of equal bytes, PackBits style: count >= 0x80 marks a run."""

    def encode(self, data):
        out, literal = io.BytesIO(), bytearray()

        def flush():
            for start in range(0, len(literal), 128):
                chunk = literal[start:start + 128]
                out.write(bytes([len(chunk) - 1]) + chunk)
            literal.clear()

        for value, group in groupby(data):
            run = sum(1 for _ in group)
            if run < 3:
                literal += bytes([value]) * run
                continue
            flush()
            while run:
                step = min(run, 128)
                out.write(bytes([0x7F + step, value]))
                run -= step
        flush()
        return out.getvalue()

    def decode(self, data):
        reader, out = ByteReader(data), bytearray()
        while head := reader.read(1):
            count = head[0]
            if count >= 0x80:
                out += reader.exactly(1) * (count - 0x7F)
            else:
                out += reader.exactly(count + 1)
        return bytes(out)


class MoveToFront(Codec, name="mtf"):
    """Recently seen bytes become small numbers, which later stages like."""

    def encode(self, data):
        table, out = list(range(256)), bytearray()
        for value in data:
            index = table.index(value)
            out.append(index)
            table.insert(0, table.pop(index))
        return bytes(out)

    def decode(self, data):
        table, out = list(range(256)), bytearray()
        for index in data:
            table.insert(0, table.pop(index))
            out.append(table[0])
        return bytes(out)


class BurrowsWheeler(Codec, name="bwt"):
    """Sorts all rotations; output is the primary index and the last column."""

    def encode(self, data):
        out, doubled, size = io.BytesIO(), data + data, len(data)
        order = sorted(range(size), key=lambda i: doubled[i:i + size])
        write_varint(out, order.index(0) if order else 0)
        out.write(bytes(data[i - 1] for i in order))
        return out.getvalue()

    def decode(self, data):
        reader = ByteReader(data)
        row = reader.varint()
        last = reader.read()
        if row >= max(len(last), 1):
            raise CodecError(f"primary index {row} outside block of {len(last)}")
        # A stable sort links each row to the rotation one step further on.
        following = sorted(range(len(last)), key=last.__getitem__)
        out = bytearray()
        for _ in last:
            row = following[row]
            out.append(last[row])
        return bytes(out)


class Lz77(Codec, name="lz"):
    """Literal runs alternating with (length, distance) copies."""

    MIN_MATCH = 4
    MAX_CANDIDATES = 32

    def encode(self, data):
        out = io.BytesIO()
        write_varint(out, len(data))
        chains: dict[bytes, list[int]] = {}
        pos = anchor = 0
        while pos < len(data):
            length, distance = self._longest(data, pos, chains)
            step = length or 1
            if length:
                self._emit(out, data[anchor:pos], length, distance)
                anchor = pos + length
            for start in range(pos, pos + step):
                chains.setdefault(data[start:start + self.MIN_MATCH], []).append(start)
            pos += step
        if anchor < pos:
            self._emit(out, data[anchor:], 0, 0)
        return out.getvalue()

    def _longest(self, data, pos, chains):
        best = (0, 0)
        candidates = chains.get(data[pos:pos + self.MIN_MATCH], [])
        for start in reversed(candidates[-self.MAX_CANDIDATES:]):
            length = 0
            while pos + length < len(data) and data[start + length] == data[pos + length]:
                length += 1
            if length >= self.MIN_MATCH and length > best[0]:
                best = length, pos - start
        return best

    @staticmethod
    def _emit(out, literal, length, distance):
        write_varint(out, len(literal))
        out.write(literal)
        write_varint(out, length)
        if length:
            write_varint(out, distance)

    def decode(self, data):
        reader, out = ByteReader(data), bytearray()
        size = reader.length()
        while len(out) < size:
            out += reader.exactly(reader.length())
            if length := reader.length():
                distance = reader.varint()
                if not 0 < distance <= len(out):
                    raise CodecError(f"copy distance {distance} with {len(out)} byte(s) of output")
                for _ in range(length):  # may overlap its own output
                    out.append(out[-distance])
        if len(out) != size:
            raise CodecError(f"expected {size} bytes but produced {len(out)}")
        return bytes(out)


class Huffman(Codec, name="huffman"):
    """Canonical Huffman code; the table is (symbol, code length) pairs."""

    @staticmethod
    def _lengths(data: bytes) -> dict[int, int]:
        heap = [(weight, symbol, (symbol,)) for symbol, weight in Counter(data).items()]
        heapify(heap)
        lengths = dict.fromkeys(sorted(set(data)), int(len(heap) == 1))
        while len(heap) > 1:
            (w1, tie, left), (w2, _, right) = heappop(heap), heappop(heap)
            for symbol in left + right:
                lengths[symbol] += 1
            heappush(heap, (w1 + w2, tie, left + right))
        return lengths

    @staticmethod
    def _codes(lengths: dict[int, int]) -> dict[int, str]:
        """Assign codes in order of length, then symbol."""
        codes, code, previous = {}, 0, 0
        for length, symbol in sorted((n, s) for s, n in lengths.items()):
            code <<= length - previous
            if length == 0 or code >> length:
                raise CodecError("impossible code lengths")
            codes[symbol] = f"{code:0{length}b}"
            code, previous = code + 1, length
        return codes

    def encode(self, data):
        out = io.BytesIO()
        lengths = self._lengths(data)
        write_varint(out, len(data))
        write_varint(out, len(lengths))
        for pair in lengths.items():
            out.write(bytes(pair))
        codes = self._codes(lengths)
        bits = "".join(codes[value] for value in data)
        size = (len(bits) + 7) // 8
        out.write(int(bits.ljust(size * 8, "0") or "0", 2).to_bytes(size))
        return out.getvalue()

    def decode(self, data):
        reader, out = ByteReader(data), bytearray()
        size, symbols = reader.length(), reader.varint()
        lengths = dict(struct.iter_unpack("BB", reader.exactly(2 * symbols)))
        symbol_of = {code: symbol for symbol, code in self._codes(lengths).items()}
        bits = (bit for byte in reader.read() for bit in f"{byte:08b}")
        code = ""
        while len(out) < size:
            if (bit := next(bits, None)) is None:
                raise CodecError(f"bit stream ends after {len(out)} of {size} symbols")
            code += bit
            if code in symbol_of:
                out.append(symbol_of[code])
                code = ""
        return bytes(out)


# --- Containers and pipelines ----------------------------------------------

def parse_pipeline(spec: str) -> list[Codec]:
    try:
        return [Codec.registry[name] for name in spec.split("+")]
    except KeyError as missing:
        raise CodecError(f"no codec called {missing}") from None


def pack(data: bytes, pipeline: list[Codec]) -> bytes:
    payload = data
    for codec in pipeline:
        payload = codec.encode(payload)
    return HEADER.pack(MAGIC, binascii.crc32(data)) + payload


def unpack(blob: bytes, pipeline: list[Codec]) -> bytes:
    if len(blob) < HEADER.size:
        raise CodecError("container is shorter than its header")
    magic, checksum = HEADER.unpack_from(blob)
    if magic != MAGIC:
        raise CodecError(f"bad magic {magic!r}")
    data = blob[HEADER.size:]
    for codec in reversed(pipeline):
        data = codec.decode(data)
    if (actual := binascii.crc32(data)) != checksum:
        raise CodecError(f"checksum mismatch: stored {checksum:08x}, computed {actual:08x}")
    return data


def dump(data: bytes, rows: int = 8) -> None:
    for offset in range(0, min(len(data), rows * 16), 16):
        chunk = data[offset:offset + 16]
        shown = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"    {offset:04x}  {chunk.hex(' '):<47}  {shown}")
    if len(data) > rows * 16:
        print(f"    ... {len(data) - rows * 16} more byte(s)")


class Workbench:
    PIPELINES = ("bwt+mtf+huffman", "bwt+mtf+rle+huffman", "mtf+rle", "lz+huffman")

    def __init__(self):
        self.buffers: dict[str, bytes] = {}
        self.commands = {
            "text": (2, self.text), "hex": (2, self.hex),
            "repeat": (3, self.repeat), "pack": (2, self.pack),
            "unpack": (2, self.unpack), "compare": (1, self.compare),
        }

    def run(self, line: str) -> None:
        name, *rest = line.split(maxsplit=1)
        if name not in self.commands:
            raise CodecError(f"unknown command {name!r}")
        arity, method = self.commands[name]
        args = rest[0].split(maxsplit=arity - 1) if rest else []
        if len(args) != arity:
            raise CodecError(f"{name} needs {arity} argument(s)")
        method(*args)

    def _store(self, name: str, data: bytes) -> None:
        if len(data) > MAX_OUTPUT:
            raise CodecError("buffer is too large")
        self.buffers[name] = data
        print(f"  {name}: {len(data)} byte(s), crc {binascii.crc32(data):08x}")

    def _buffer(self, name: str) -> bytes:
        if name not in self.buffers:
            raise CodecError(f"no buffer called {name!r}")
        return self.buffers[name]

    @staticmethod
    def _quoted(source: str) -> bytes:
        try:
            value = ast.literal_eval(source)
            return value.encode()
        except (ValueError, SyntaxError, AttributeError):
            raise CodecError(f"expected a quoted string, got {source}") from None

    @staticmethod
    def _digits(source: str) -> bytes:
        try:
            return bytes.fromhex(source)
        except ValueError:
            raise CodecError("invalid hex digits") from None

    def text(self, name: str, source: str) -> None:
        self._store(name, self._quoted(source))

    def hex(self, name: str, source: str) -> None:
        self._store(name, self._digits(source))

    def repeat(self, name: str, times: str, source: str) -> None:
        if not times.isdecimal() or int(times) > MAX_OUTPUT:
            raise CodecError(f"bad repeat count {times!r}")
        self._store(name, self._quoted(source) * int(times))

    def pack(self, name: str, spec: str) -> None:
        data, pipeline = self._buffer(name), parse_pipeline(spec)
        blob = pack(data, pipeline)
        verdict = "ok" if unpack(blob, pipeline) == data else "FAILED"
        print(f"  {len(data)} -> {len(blob)} byte(s), round trip {verdict}")
        dump(blob)

    def unpack(self, spec: str, source: str) -> None:
        data = unpack(self._digits(source), parse_pipeline(spec))
        print(f"  {len(data)} byte(s)")
        dump(data)

    def compare(self, name: str) -> None:
        data = self._buffer(name)
        sizes = {spec: len(pack(data, parse_pipeline(spec))) - HEADER.size
                 for spec in (*Codec.registry, *self.PIPELINES)}
        for spec, size in sorted(sizes.items(), key=lambda item: (item[1], item[0])):
            ratio = f"{size / len(data):7.1%}" if data else "      -"
            print(f"  {spec:<20}{size:>6} {ratio}")


def main() -> None:
    bench = Workbench()
    for line in map(str.strip, sys.stdin):
        if line and not line.startswith("#"):
            print(f"> {line}")
            try:
                bench.run(line)
            except CodecError as error:
                print(f"  error: {error}")


if __name__ == "__main__":
    main()
