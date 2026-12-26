#!/usr/bin/env python3
"""Encode, decode and compare a handful of classic text codecs.

Input is one command per line:

    text NAME STRING...      store a named piece of text
    encode CODEC NAME        show the encoded form
    check CODEC NAME         encode, decode and confirm the round trip
    decode CODEC PAYLOAD...  decode a payload typed by hand
    compare NAME             size of every codec's output for one text
    list                     list codecs and stored texts
"""

import heapq
import sys
from collections import Counter
from itertools import count, groupby
from typing import ClassVar, Protocol


class CodecError(ValueError):
    """Raised for any payload or text a codec cannot handle."""


class Codec(Protocol):
    name: ClassVar[str]

    def encode(self, data: bytes) -> str: ...

    def decode(self, payload: str) -> bytes: ...

    def bits(self, payload: str) -> int: ...


CODECS: dict[str, Codec] = {}


def register(cls):
    CODECS[cls.name] = cls()
    return cls


def parse_int(field: str, what: str) -> int:
    if not field.isdigit():
        raise CodecError(f"{what} must be a number, got {field!r}")
    return int(field)


def parse_byte(field: str) -> int:
    try:
        value = int(field, 16)
    except ValueError:
        raise CodecError(f"bad hex byte {field!r}") from None
    if not 0 <= value <= 255:
        raise CodecError(f"byte out of range: {field!r}")
    return value


@register
class RunLength:
    """Pairs of count*hexbyte, for example 3*61."""

    name = "rle"

    def encode(self, data: bytes) -> str:
        return " ".join(f"{sum(1 for _ in run)}*{byte:02x}" for byte, run in groupby(data))

    def decode(self, payload: str) -> bytes:
        out = bytearray()
        for token in payload.split():
            length, star, byte = token.partition("*")
            if not star:
                raise CodecError(f"missing '*' in {token!r}")
            n = parse_int(length, "run length")
            if not 1 <= n <= 10_000:
                raise CodecError(f"run length out of range: {n}")
            out += bytes([parse_byte(byte)]) * n
        return bytes(out)

    def bits(self, payload: str) -> int:
        return 16 * len(payload.split())


@register
class Lz77:
    """Tokens are literals (hex) or back references written distance:length."""

    name = "lz77"
    window = 255
    min_match = 3
    max_match = 18

    def encode(self, data: bytes) -> str:
        tokens = []
        pos = 0
        while pos < len(data):
            distance, length = self._longest_match(data, pos)
            if length >= self.min_match:
                tokens.append(f"{distance}:{length}")
                pos += length
            else:
                tokens.append(f"{data[pos]:02x}")
                pos += 1
        return " ".join(tokens)

    def _longest_match(self, data: bytes, pos: int) -> tuple[int, int]:
        best = (0, 0)
        limit = min(self.max_match, len(data) - pos)
        for start in range(max(0, pos - self.window), pos):
            length = 0
            # The match may run past pos, which encodes repetition.
            while length < limit and data[start + length] == data[pos + length]:
                length += 1
            if length >= best[1] and length > 0:
                best = (pos - start, length)
        return best

    def decode(self, payload: str) -> bytes:
        out = bytearray()
        for token in payload.split():
            if ":" not in token:
                out.append(parse_byte(token))
                continue
            left, _, right = token.partition(":")
            distance = parse_int(left, "distance")
            length = parse_int(right, "length")
            if not 1 <= distance <= len(out):
                raise CodecError(f"reference {token} points before the start")
            if not 1 <= length <= self.max_match:
                raise CodecError(f"bad length in {token}")
            for _ in range(length):
                out.append(out[-distance])
        return bytes(out)

    def bits(self, payload: str) -> int:
        # One flag bit, then 8 bits for a literal or 12 for a reference.
        return sum(13 if ":" in token else 9 for token in payload.split())


@register
class Huffman:
    """Payload is a code table 'hex=bits,...', a slash, then the bit string."""

    name = "huffman"

    def encode(self, data: bytes) -> str:
        if not data:
            return "/"
        codes = self._build_codes(Counter(data))
        table = ",".join(f"{byte:02x}={codes[byte]}" for byte in sorted(codes))
        return table + "/" + "".join(codes[byte] for byte in data)

    def _build_codes(self, freq: Counter) -> dict[int, str]:
        order = count()
        heap = [(n, next(order), {byte: ""}) for byte, n in sorted(freq.items())]
        heapq.heapify(heap)
        if len(heap) == 1:
            return {byte: "0" for byte in freq}
        while len(heap) > 1:
            n1, _, zeros = heapq.heappop(heap)
            n2, _, ones = heapq.heappop(heap)
            merged = {b: "0" + c for b, c in zeros.items()}
            merged |= {b: "1" + c for b, c in ones.items()}
            heapq.heappush(heap, (n1 + n2, next(order), merged))
        return heap[0][2]

    def decode(self, payload: str) -> bytes:
        table_text, slash, stream = payload.replace(" ", "").partition("/")
        if not slash:
            raise CodecError("huffman payload needs a '/' after the table")
        table: dict[str, int] = {}
        for entry in filter(None, table_text.split(",")):
            byte, eq, code = entry.partition("=")
            if not eq or not code or set(code) - {"0", "1"}:
                raise CodecError(f"bad table entry {entry!r}")
            if any(code.startswith(c) or c.startswith(code) for c in table):
                raise CodecError(f"code {code} is not prefix free")
            table[code] = parse_byte(byte)
        out, current = bytearray(), ""
        for bit in stream:
            current += bit
            if current in table:
                out.append(table[current])
                current = ""
        if current:
            raise CodecError(f"leftover bits {current!r}")
        return bytes(out)

    def bits(self, payload: str) -> int:
        table, _, stream = payload.partition("/")
        entries = list(filter(None, table.split(",")))
        overhead = sum(16 + len(e.partition("=")[2]) for e in entries)
        return overhead + len(stream)


@register
class Base32:
    name = "base32"
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

    def encode(self, data: bytes) -> str:
        bits = "".join(f"{byte:08b}" for byte in data)
        bits += "0" * (-len(bits) % 5)
        chars = [self.alphabet[int(bits[i:i + 5], 2)] for i in range(0, len(bits), 5)]
        return "".join(chars) + "=" * (-len(chars) % 8)

    def decode(self, payload: str) -> bytes:
        if len(payload) % 8:
            raise CodecError("base32 length must be a multiple of 8")
        bits = ""
        for ch in payload.rstrip("="):
            index = self.alphabet.find(ch)
            if index < 0:
                raise CodecError(f"character {ch!r} is not base32")
            bits += f"{index:05b}"
        usable = len(bits) - len(bits) % 8
        return bytes(int(bits[i:i + 8], 2) for i in range(0, usable, 8))

    def bits(self, payload: str) -> int:
        return 8 * len(payload)


class Session:
    def __init__(self) -> None:
        self.texts: dict[str, bytes] = {}

    def codec(self, name: str) -> Codec:
        if name not in CODECS:
            raise CodecError(f"unknown codec {name!r}")
        return CODECS[name]

    def text(self, name: str) -> bytes:
        if name not in self.texts:
            raise CodecError(f"no text called {name!r}")
        return self.texts[name]

    def run(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        args = rest.split()
        match command, args:
            case "text", [name, _, *_]:
                value = rest.split(maxsplit=1)[1]
                self.texts[name] = value.encode()
                print(f"stored {name}: {len(self.texts[name])} bytes")
            case "encode", [codec, name]:
                print(f"{codec}({name}) = {self.codec(codec).encode(self.text(name))}")
            case "check", [codec, name]:
                self.check(self.codec(codec), name)
            case "decode", [codec, _, *_]:
                payload = rest.split(maxsplit=1)[1]
                result = self.codec(codec).decode(payload)
                print(f"decoded: {result.decode(errors='replace')}")
            case "compare", [name]:
                self.compare(name)
            case "list", []:
                print("codecs:", ", ".join(sorted(CODECS)))
                print("texts:", ", ".join(sorted(self.texts)) or "(none)")
            case ("text" | "encode" | "check" | "decode" | "compare" | "list"), _:
                raise CodecError(f"wrong arguments for {command}")
            case _:
                raise CodecError(f"unknown command {command!r}")

    def check(self, codec: Codec, name: str) -> None:
        data = self.text(name)
        restored = codec.decode(codec.encode(data))
        verdict = "ok" if restored == data else "MISMATCH"
        print(f"{codec.name} round trip of {name}: {verdict}")

    def compare(self, name: str) -> None:
        data = self.text(name)
        original = 8 * len(data)
        print(f"{name}: {original} bits uncompressed")
        sizes = [(c.bits(c.encode(data)), c.name) for c in CODECS.values()]
        for bits, codec_name in sorted(sizes):
            print(f"  {codec_name:8} {bits:6} bits  {100 * bits / original:6.1f}%")


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            session.run(line)
        except CodecError as err:
            print(f"line {number}: error: {err}")


if __name__ == "__main__":
    main()
