"""Simulate TCP connections between named hosts over a lossy, one-tick link.

Script commands (one per line, '#' starts a comment):

    host NAME [isn=N]          add a host with its initial sequence number
    listen HOST:PORT           open a passive socket
    connect HOST:PORT HOST:PORT
    send HOST:PORT TEXT        queue text for transmission
    close HOST:PORT            finish sending, then FIN
    abort HOST:PORT            send RST and forget the connection
    drop N                     lose the next N segments put on the wire
    tick [N]                   let N ticks pass (default 1)
    run                        tick until nothing is left to happen
    status                     show every socket
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum, Flag, auto

MSS = 8
WINDOW_SEGMENTS = 3
RETRANSMIT_TICKS = 4
MAX_RETRIES = 3
TIME_WAIT_TICKS = 6
SEQ_MODULUS = 1 << 32
RUN_LIMIT = 500


class ScriptError(Exception):
    """A command that cannot be carried out."""


class State(Enum):
    CLOSED = auto()
    LISTEN = auto()
    SYN_SENT = auto()
    SYN_RCVD = auto()
    ESTABLISHED = auto()
    FIN_WAIT_1 = auto()
    FIN_WAIT_2 = auto()
    CLOSING = auto()
    TIME_WAIT = auto()
    CLOSE_WAIT = auto()
    LAST_ACK = auto()


class Ctl(Flag):
    NONE = 0
    SYN = auto()
    ACK = auto()
    FIN = auto()
    RST = auto()


CAN_QUEUE = {State.SYN_SENT, State.SYN_RCVD, State.ESTABLISHED, State.CLOSE_WAIT}
CAN_RECEIVE = {State.ESTABLISHED, State.FIN_WAIT_1, State.FIN_WAIT_2}


@dataclass(frozen=True, order=True)
class Address:
    host: str
    port: int

    @classmethod
    def parse(cls, text: str) -> Address:
        host, colon, port = text.partition(":")
        if not (host and colon and port.isdecimal()):
            raise ScriptError(f"bad address {text!r}")
        number = int(port)
        if not 0 < number < 65536:
            raise ScriptError(f"port {number} out of range")
        return cls(host, number)

    def __str__(self) -> str:
        return f"{self.host}:{self.port}"


@dataclass(frozen=True)
class Segment:
    src: Address
    dst: Address
    seq: int
    ack: int
    ctl: Ctl
    data: bytes = b""

    @property
    def length(self) -> int:
        """Sequence space used: SYN and FIN count as one byte each."""
        return len(self.data) + bool(self.ctl & Ctl.SYN) + bool(self.ctl & Ctl.FIN)

    def __str__(self) -> str:
        names = "+".join(c.name or "?" for c in Ctl if c in self.ctl) or "-"
        text = f"{self.src} > {self.dst} {names} seq={self.seq}"
        if Ctl.ACK in self.ctl:
            text += f" ack={self.ack}"
        if self.data:
            text += f" data={self.data.decode('utf-8', 'backslashreplace')!r}"
        return text


def seq_add(seq: int, amount: int) -> int:
    return (seq + amount) % SEQ_MODULUS


def seq_after(a: int, b: int) -> bool:
    """True when a is later than b, allowing for wrap-around."""
    return 0 < (a - b) % SEQ_MODULUS < SEQ_MODULUS // 2


@dataclass
class Socket:
    local: Address
    state: State = State.CLOSED
    peer: Address | None = None
    snd_nxt: int = 0
    rcv_nxt: int = 0
    pending: bytearray = field(default_factory=bytearray)
    unacked: list[Segment] = field(default_factory=list)
    received: bytearray = field(default_factory=bytearray)
    closing: bool = False
    passive: bool = False
    retries: int = 0
    deadline: int | None = None


class Network:
    def __init__(self) -> None:
        self.now = 0
        self.hosts: dict[str, int] = {}
        self.sockets: dict[Address, Socket] = {}
        self.wire: list[tuple[int, Segment]] = []
        self.to_drop = 0
        self.counts = {"sent": 0, "lost": 0, "resent": 0}

    # ---- output ----

    def log(self, text: str) -> None:
        print(f"[{self.now:3}] {text}")

    def move(self, sock: Socket, state: State) -> None:
        self.log(f"  {sock.local}: {sock.state.name} -> {state.name}")
        sock.state = state

    # ---- sending ----

    def put(self, segment: Segment, note: str = "") -> None:
        self.counts["sent"] += 1
        if self.to_drop:
            self.to_drop -= 1
            self.counts["lost"] += 1
            self.log(f"{segment}{note} LOST")
            return
        self.log(f"{segment}{note}")
        self.wire.append((self.now + 1, segment))

    def emit(self, sock: Socket, ctl: Ctl, data: bytes = b"") -> None:
        """Send a segment; anything that uses sequence space is kept until acked."""
        assert sock.peer is not None
        segment = Segment(sock.local, sock.peer, sock.snd_nxt, sock.rcv_nxt, ctl, data)
        self.put(segment)
        if segment.length:
            sock.snd_nxt = seq_add(sock.snd_nxt, segment.length)
            sock.unacked.append(segment)
            if sock.deadline is None:
                sock.deadline = self.now + RETRANSMIT_TICKS

    def flush(self, sock: Socket) -> None:
        """Send as much queued data as the window allows, then a FIN if wanted."""
        if sock.state not in (State.ESTABLISHED, State.CLOSE_WAIT):
            return
        while sock.pending and len(sock.unacked) < WINDOW_SEGMENTS:
            chunk = bytes(sock.pending[:MSS])
            del sock.pending[:MSS]
            self.emit(sock, Ctl.ACK, chunk)
        if sock.closing and not sock.pending:
            self.emit(sock, Ctl.FIN | Ctl.ACK)
            after = State.FIN_WAIT_1 if sock.state is State.ESTABLISHED else State.LAST_ACK
            self.move(sock, after)

    # ---- receiving ----

    def deliver(self, seg: Segment) -> None:
        sock = self.sockets.get(seg.dst)
        if sock is None or sock.state is State.CLOSED:
            self.refuse(seg)
        elif sock.state is State.LISTEN:
            self.on_listen(sock, seg)
        elif seg.src != sock.peer:
            self.refuse(seg)
        elif Ctl.RST in seg.ctl:
            self.log(f"  {sock.local}: reset by peer")
            self.shut(sock)
        elif sock.state is State.SYN_SENT:
            self.on_syn_sent(sock, seg)
        else:
            self.on_synchronized(sock, seg)

    def refuse(self, seg: Segment) -> None:
        if Ctl.RST not in seg.ctl:
            seq = seg.ack if Ctl.ACK in seg.ctl else 0
            ack = seq_add(seg.seq, seg.length)
            self.put(Segment(seg.dst, seg.src, seq, ack, Ctl.RST | Ctl.ACK))

    def on_listen(self, sock: Socket, seg: Segment) -> None:
        if seg.ctl != Ctl.SYN:
            self.refuse(seg)
            return
        sock.peer = seg.src
        sock.passive = True
        sock.snd_nxt = self.hosts[sock.local.host]
        sock.rcv_nxt = seq_add(seg.seq, 1)
        self.move(sock, State.SYN_RCVD)
        self.emit(sock, Ctl.SYN | Ctl.ACK)

    def on_syn_sent(self, sock: Socket, seg: Segment) -> None:
        if Ctl.SYN | Ctl.ACK not in seg.ctl:
            return
        self.take_ack(sock, seg.ack)
        sock.rcv_nxt = seq_add(seg.seq, 1)
        self.move(sock, State.ESTABLISHED)
        self.emit(sock, Ctl.ACK)
        self.flush(sock)

    def on_synchronized(self, sock: Socket, seg: Segment) -> None:
        if Ctl.ACK in seg.ctl:
            self.take_ack(sock, seg.ack)
            if not sock.unacked:
                self.on_all_acked(sock)
        if sock.state is State.CLOSED:
            return
        if seg.length:
            if seg.seq == sock.rcv_nxt and Ctl.SYN not in seg.ctl:
                self.accept(sock, seg)
            else:
                self.log(f"  {sock.local}: seq {seg.seq} not expected, want {sock.rcv_nxt}")
            self.emit(sock, Ctl.ACK)
        self.flush(sock)

    def take_ack(self, sock: Socket, ack: int) -> None:
        before = len(sock.unacked)
        sock.unacked = [
            s for s in sock.unacked if seq_after(seq_add(s.seq, s.length), ack)
        ]
        if len(sock.unacked) < before:
            sock.retries = 0
            sock.deadline = self.now + RETRANSMIT_TICKS if sock.unacked else None

    def on_all_acked(self, sock: Socket) -> None:
        match sock.state:
            case State.SYN_RCVD:
                self.move(sock, State.ESTABLISHED)
            case State.FIN_WAIT_1:
                self.move(sock, State.FIN_WAIT_2)
            case State.CLOSING:
                self.start_time_wait(sock)
            case State.LAST_ACK:
                self.shut(sock)

    def accept(self, sock: Socket, seg: Segment) -> None:
        sock.rcv_nxt = seq_add(sock.rcv_nxt, seg.length)
        if seg.data and sock.state in CAN_RECEIVE:
            sock.received += seg.data
        if Ctl.FIN in seg.ctl:
            match sock.state:
                case State.ESTABLISHED:
                    self.move(sock, State.CLOSE_WAIT)
                case State.FIN_WAIT_1:
                    self.move(sock, State.CLOSING)
                case State.FIN_WAIT_2:
                    self.start_time_wait(sock)

    # ---- timers ----

    def start_time_wait(self, sock: Socket) -> None:
        self.move(sock, State.TIME_WAIT)
        sock.deadline = self.now + TIME_WAIT_TICKS

    def shut(self, sock: Socket) -> None:
        """End a connection; a passive socket goes back to listening."""
        self.move(sock, State.CLOSED)
        sock.unacked.clear()
        sock.pending.clear()
        sock.deadline = None
        sock.retries = 0
        sock.closing = False
        if sock.passive:
            sock.passive = False
            sock.peer = None
            self.move(sock, State.LISTEN)

    def expire(self, sock: Socket) -> None:
        if sock.state is State.TIME_WAIT:
            self.shut(sock)
        elif sock.retries >= MAX_RETRIES:
            self.log(f"  {sock.local}: gave up after {MAX_RETRIES} retries")
            self.shut(sock)
        else:
            sock.retries += 1
            sock.deadline = self.now + (RETRANSMIT_TICKS << sock.retries)
            self.counts["resent"] += len(sock.unacked)
            for segment in sock.unacked:
                self.put(segment, f" (retry {sock.retries})")

    def tick(self) -> None:
        self.now += 1
        arriving = [s for due, s in self.wire if due <= self.now]
        self.wire = [(due, s) for due, s in self.wire if due > self.now]
        for segment in arriving:
            self.deliver(segment)
        for sock in list(self.sockets.values()):
            if sock.deadline is not None and sock.deadline <= self.now:
                self.expire(sock)

    @property
    def busy(self) -> bool:
        return bool(self.wire) or any(
            s.deadline is not None for s in self.sockets.values()
        )

    # ---- commands ----

    def fresh(self, address: Address) -> Socket:
        if address.host not in self.hosts:
            raise ScriptError(f"unknown host {address.host}")
        old = self.sockets.get(address)
        if old is not None and old.state is not State.CLOSED:
            raise ScriptError(f"{address} is in use ({old.state.name})")
        sock = self.sockets[address] = Socket(address)
        return sock

    def live(self, text: str) -> Socket:
        address = Address.parse(text)
        sock = self.sockets.get(address)
        if sock is None or sock.state is State.CLOSED:
            raise ScriptError(f"no open socket at {address}")
        return sock

    def close(self, sock: Socket) -> None:
        if sock.state in (State.LISTEN, State.SYN_SENT):
            sock.passive = False
            self.shut(sock)
        elif sock.closing:
            raise ScriptError(f"{sock.local} is already closing")
        else:
            sock.closing = True
            self.flush(sock)

    def status(self) -> Iterator[str]:
        for address, sock in sorted(self.sockets.items()):
            peer = sock.peer or "*"
            yield f"  {str(address):12} {sock.state.name:12} peer={peer}"
            if sock.pending or sock.unacked:
                yield f"    queued={len(sock.pending)} unacked={len(sock.unacked)}"
            if sock.received:
                yield f"    received={sock.received.decode('utf-8', 'replace')!r}"
        yield "  " + " ".join(f"{k}={v}" for k, v in self.counts.items())

    def execute(self, line: str) -> None:
        match line.split():
            case ["host", name, *options]:
                self.add_host(name, options)
            case ["listen", where]:
                self.move(self.fresh(Address.parse(where)), State.LISTEN)
            case ["connect", src, dst]:
                source, target = Address.parse(src), Address.parse(dst)
                if target.host not in self.hosts:
                    raise ScriptError(f"unknown host {target.host}")
                if source == target:
                    raise ScriptError("cannot connect a socket to itself")
                sock = self.fresh(source)
                sock.peer = target
                sock.snd_nxt = self.hosts[source.host]
                self.move(sock, State.SYN_SENT)
                self.emit(sock, Ctl.SYN)
            case ["send", where, _, *_]:
                sock = self.live(where)
                if sock.closing or sock.state not in CAN_QUEUE:
                    raise ScriptError(f"{where} cannot send in {sock.state.name}")
                sock.pending += line.split(maxsplit=2)[2].encode()
                self.flush(sock)
            case ["close", where]:
                self.close(self.live(where))
            case ["abort", where]:
                sock = self.live(where)
                if sock.peer is not None:
                    self.emit(sock, Ctl.RST)
                self.shut(sock)
            case ["drop", count]:
                self.to_drop += parse_count(count)
            case ["tick"]:
                self.tick()
            case ["tick", count]:
                for _ in range(parse_count(count)):
                    self.tick()
            case ["run"]:
                stop = self.now + RUN_LIMIT
                while self.busy and self.now < stop:
                    self.tick()
            case ["status"]:
                print("\n".join(self.status()))
            case [word, *_]:
                raise ScriptError(f"cannot understand {word!r} command")

    def add_host(self, name: str, options: list[str]) -> None:
        if name in self.hosts:
            raise ScriptError(f"host {name} already exists")
        isn = 100 * (len(self.hosts) + 1)
        for option in options:
            key, _, value = option.partition("=")
            if key != "isn" or not value.isdecimal():
                raise ScriptError(f"bad option {option!r}")
            isn = int(value) % SEQ_MODULUS
        self.hosts[name] = isn


def parse_count(text: str) -> int:
    if not text.isdecimal() or not 0 < int(text) <= RUN_LIMIT:
        raise ScriptError(f"bad count {text!r}")
    return int(text)


def main() -> None:
    network = Network()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        print(f"> {line}")
        try:
            network.execute(line)
        except ScriptError as error:
            print(f"line {number}: error: {error}")


if __name__ == "__main__":
    main()
