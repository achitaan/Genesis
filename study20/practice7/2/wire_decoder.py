"""Decode a captured stream of a toy framed protocol.

Each input line is  <direction> <hex bytes>  where direction is '>' (client) or
'<' (server). Bytes accumulate per direction, so a frame may span lines and one
line may carry several frames.

Frame layout (big endian):
    magic 0xC5A7 | type u8 | flags u8 | stream u16 | seq u32 | length u16
    payload[length] | crc32 u32 over header and payload
"""
from __future__ import annotations

import struct
import sys
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag

MAGIC = b"\xc5\xa7"
HEADER = struct.Struct(">2sBBHIH")
TRAILER = struct.Struct(">I")
MAX_PAYLOAD = 512


class FrameType(IntEnum):
    OPEN = 1
    DATA = 2
    ACK = 3
    CLOSE = 4
    PING = 5
    PONG = 6
    ERROR = 7


class Flag(IntFlag):
    MORE = 0x01
    COMPRESSED = 0x02
    RETRY = 0x04


@dataclass(frozen=True, slots=True)
class Frame:
    kind: FrameType
    flags: Flag
    stream: int
    seq: int
    payload: bytes

    def describe(self) -> str:
        flags = "|".join(f.name for f in Flag if f in self.flags) or "-"
        return f"{self.kind.name:<5} s{self.stream} #{self.seq} [{flags}] {len(self.payload)}B"


@dataclass(frozen=True, slots=True)
class Garbage:
    reason: str
    skipped: int


class Decoder:
    """Incremental parser that resynchronises on the magic number."""

    def __init__(self) -> None:
        self.buffer = bytearray()

    def feed(self, data: bytes) -> Iterator[Frame | Garbage]:
        self.buffer += data
        while True:
            start = self.buffer.find(MAGIC)
            if start < 0:
                # keep a trailing half-magic for the next chunk
                keep = 1 if self.buffer.endswith(MAGIC[:1]) else 0
                if drop := len(self.buffer) - keep:
                    del self.buffer[:drop]
                    yield Garbage("no frame start", drop)
                return
            if start:
                del self.buffer[:start]
                yield Garbage("junk before frame", start)
            if len(self.buffer) < HEADER.size:
                return
            _, kind, flags, stream, seq, length = HEADER.unpack_from(self.buffer)
            if length > MAX_PAYLOAD:
                del self.buffer[:2]
                yield Garbage(f"oversized length {length}", 2)
                continue
            total = HEADER.size + length + TRAILER.size
            if len(self.buffer) < total:
                return
            body = bytes(self.buffer[: total - TRAILER.size])
            (checksum,) = TRAILER.unpack_from(self.buffer, total - TRAILER.size)
            if zlib.crc32(body) != checksum:
                del self.buffer[:2]
                yield Garbage(f"bad checksum on seq {seq}", 2)
                continue
            del self.buffer[:total]
            try:
                frame_type = FrameType(kind)
            except ValueError:
                yield Garbage(f"unknown frame type {kind}", total)
                continue
            yield Frame(frame_type, Flag(flags & 0x07), stream, seq, body[HEADER.size:])


@dataclass
class Half:
    """One direction of one stream."""

    next_seq: int = 0
    pending: dict[int, Frame] = field(default_factory=dict)
    fragments: list[bytes] = field(default_factory=list)
    messages: list[bytes] = field(default_factory=list)
    acked: int = -1
    duplicates: int = 0


@dataclass
class Stream:
    number: int
    name: str
    halves: dict[str, Half] = field(default_factory=lambda: {">": Half(), "<": Half()})
    closed: set[str] = field(default_factory=set)


def printable(data: bytes, limit: int = 48) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return f"0x{data[:16].hex()}{'...' if len(data) > 16 else ''}"
    text = text.encode("unicode_escape").decode("ascii")
    return repr(text[:limit])[1:-1] + ("..." if len(text) > limit else "")


class Session:
    def __init__(self) -> None:
        self.streams: dict[int, Stream] = {}
        self.pings: dict[tuple[str, int], int] = {}
        self.problems: list[str] = []
        self.counts: dict[str, dict[str, int]] = {">": {}, "<": {}}

    def warn(self, line: int, text: str) -> None:
        self.problems.append(f"line {line}: {text}")
        print(f"      ! {text}")

    def handle(self, line: int, side: str, frame: Frame) -> None:
        tally = self.counts[side]
        tally[frame.kind.name] = tally.get(frame.kind.name, 0) + 1
        print(f"{line:>4} {side} {frame.describe()}")
        other = "<" if side == ">" else ">"

        match frame:
            case Frame(kind=FrameType.PING, seq=seq):
                self.pings[side, seq] = line
            case Frame(kind=FrameType.PONG, seq=seq):
                if self.pings.pop((other, seq), None) is None:
                    self.warn(line, f"PONG #{seq} answers no PING")
            case Frame(kind=FrameType.ERROR, payload=payload):
                code = int.from_bytes(payload[:2]) if len(payload) >= 2 else 0
                self.warn(line, f"peer error {code}: {printable(payload[2:])}")
            case Frame(kind=FrameType.OPEN, stream=number):
                if number in self.streams:
                    self.warn(line, f"stream {number} opened twice")
                else:
                    self.streams[number] = Stream(number, printable(frame.payload))
            case Frame(stream=number) if number not in self.streams:
                self.warn(line, f"{frame.kind.name} for unopened stream {number}")
            case Frame(kind=FrameType.DATA):
                self.on_data(line, side, self.streams[frame.stream], frame)
            case Frame(kind=FrameType.ACK, seq=seq):
                half = self.streams[frame.stream].halves[other]
                if seq >= half.next_seq:
                    self.warn(line, f"ACK #{seq} for data never delivered")
                else:
                    half.acked = max(half.acked, seq)
            case Frame(kind=FrameType.CLOSE):
                stream = self.streams[frame.stream]
                if side in stream.closed:
                    self.warn(line, f"stream {stream.number} closed twice by {side}")
                stream.closed.add(side)

    def on_data(self, line: int, side: str, stream: Stream, frame: Frame) -> None:
        half = stream.halves[side]
        if side in stream.closed:
            self.warn(line, "DATA after CLOSE")
            return
        if frame.seq < half.next_seq or frame.seq in half.pending:
            half.duplicates += 1
            if Flag.RETRY not in frame.flags:
                self.warn(line, f"duplicate #{frame.seq} without RETRY flag")
            return
        half.pending[frame.seq] = frame
        if frame.seq != half.next_seq:
            print(f"      . holding #{frame.seq}, waiting for #{half.next_seq}")
        while (ready := half.pending.pop(half.next_seq, None)) is not None:
            half.next_seq += 1
            self.reassemble(line, half, ready)

    def reassemble(self, line: int, half: Half, frame: Frame) -> None:
        half.fragments.append(frame.payload)
        if Flag.MORE in frame.flags:
            return
        message = b"".join(half.fragments)
        half.fragments.clear()
        if Flag.COMPRESSED in frame.flags:
            try:
                message = zlib.decompress(message)
            except zlib.error:
                self.warn(line, f"cannot decompress message ending at #{frame.seq}")
                return
        half.messages.append(message)
        print(f"      = message: {printable(message)} ({len(message)}B)")

    def summary(self) -> None:
        print("\n== streams ==")
        for number, stream in sorted(self.streams.items()):
            state = {0: "open", 1: "half-closed", 2: "closed"}[len(stream.closed)]
            print(f"stream {number} '{stream.name}' {state}")
            for side, half in stream.halves.items():
                if not (half.next_seq or half.pending):
                    continue
                size = sum(map(len, half.messages))
                unacked = half.next_seq - 1 - half.acked
                line = f"  {side} {len(half.messages)} msg, {size}B, {unacked} unacked"
                if half.duplicates:
                    line += f", {half.duplicates} dup"
                if half.pending:
                    line += f", stuck behind gap at #{half.next_seq}"
                if half.fragments:
                    line += ", incomplete message"
                print(line)
        print("== frames ==")
        for side, tally in self.counts.items():
            listing = ", ".join(f"{k}={v}" for k, v in sorted(tally.items()))
            print(f"{side} {listing or 'none'}")
        for side, seq in sorted(self.pings):
            print(f"unanswered PING #{seq} from {side}")
        print(f"problems: {len(self.problems)}")


def main() -> int:
    session = Session()
    decoders = {">": Decoder(), "<": Decoder()}
    for number, line in enumerate(sys.stdin, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        side, _, hexed = line.partition(" ")
        if side not in decoders:
            session.warn(number, "line must start with > or <")
            continue
        try:
            data = bytes.fromhex(hexed)
        except ValueError:
            session.warn(number, "invalid hex")
            continue
        for item in decoders[side].feed(data):
            match item:
                case Garbage(reason=reason, skipped=skipped):
                    session.warn(number, f"{side} {reason}, skipped {skipped}B")
                case Frame():
                    session.handle(number, side, item)
    for side, decoder in decoders.items():
        if decoder.buffer:
            session.warn(0, f"{side} capture ends inside a frame ({len(decoder.buffer)}B left)")
    session.summary()
    return 0


if __name__ == "__main__":
    main()
