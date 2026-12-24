"""Sliding-window protocol simulator with scripted packet loss.

A message is cut into chunks and carried over a lossy link. The two endpoints
are generators: each is sent an event and answers with a list of actions, so
all the timing lives in the link simulation and none in the protocols.

    set window|timeout|delay|chunk N
    lose data N...       drop the Nth, ... data transmissions of each run
    lose ack N...        likewise for acknowledgements
    lose none            forget all scripted losses
    trace on|off
    send PROTOCOL TEXT   PROTOCOL is stopwait, gobackn or selective
    compare TEXT         run all three protocols and tabulate them
    show                 print the settings
"""

import heapq
import sys
from itertools import count
from typing import NamedTuple

MAX_TRIES = 8


# Events delivered to an endpoint.
class Start(NamedTuple):
    pass


class Data(NamedTuple):
    seq: int
    body: str


class Ack(NamedTuple):
    seq: int


class Expired(NamedTuple):
    seq: int


# Actions requested by an endpoint (Data and Ack are also sent as actions).
class SetTimer(NamedTuple):
    seq: int


class StopTimer(NamedTuple):
    seq: int


class Deliver(NamedTuple):
    body: str


class GiveUp(NamedTuple):
    seq: int


def go_back_n_sender(chunks, window):
    """One timer for the oldest unacknowledged packet; acks are cumulative."""
    base = following = failures = 0
    event = yield
    while True:
        actions = []
        match event:
            case Ack(seq) if seq >= base:
                actions.append(StopTimer(base))
                base = seq + 1
                failures = 0
                if base < following:
                    actions.append(SetTimer(base))
            case Expired(seq) if seq == base:
                failures += 1
                if failures >= MAX_TRIES:
                    yield [GiveUp(base)]
                    return
                actions.append(SetTimer(base))
                actions += [Data(n, chunks[n]) for n in range(base, following)]
        while following < min(base + window, len(chunks)):
            if following == base:
                actions.append(SetTimer(base))
            actions.append(Data(following, chunks[following]))
            following += 1
        event = yield actions


def go_back_n_receiver(_window):
    """Accept packets strictly in order and re-acknowledge the last good one."""
    expected = 0
    event = yield
    while True:
        actions = []
        if event.seq == expected:
            actions.append(Deliver(event.body))
            expected += 1
        if expected:
            actions.append(Ack(expected - 1))
        event = yield actions


def selective_sender(chunks, window):
    """Every packet has its own timer and its own acknowledgement."""
    base = following = 0
    done = set()
    tries = [0] * len(chunks)
    event = yield
    while True:
        actions = []
        match event:
            case Ack(seq) if seq not in done:
                done.add(seq)
                actions.append(StopTimer(seq))
                while base in done:
                    base += 1
            case Expired(seq):
                tries[seq] += 1
                if tries[seq] >= MAX_TRIES:
                    yield [GiveUp(seq)]
                    return
                actions += [Data(seq, chunks[seq]), SetTimer(seq)]
        while following < min(base + window, len(chunks)):
            actions += [Data(following, chunks[following]), SetTimer(following)]
            following += 1
        event = yield actions


def selective_receiver(window):
    """Hold packets that arrive early until the gap before them is filled."""
    expected = 0
    held = {}
    event = yield
    while True:
        actions = []
        if expected <= event.seq < expected + window:
            held[event.seq] = event.body
        while expected in held:
            actions.append(Deliver(held.pop(expected)))
            expected += 1
        actions.append(Ack(event.seq))
        event = yield actions


class Protocol(NamedTuple):
    sender: object
    receiver: object
    fixed_window: int | None = None


PROTOCOLS = {
    "stopwait": Protocol(go_back_n_sender, go_back_n_receiver, fixed_window=1),
    "gobackn": Protocol(go_back_n_sender, go_back_n_receiver),
    "selective": Protocol(selective_sender, selective_receiver),
}


class Outcome(NamedTuple):
    finished: bool
    time: int
    data_sent: int
    acks_sent: int
    lost: int
    text: str


class Link:
    """Moves packets between two endpoints and keeps the clock and timers."""

    def __init__(self, sender, receiver, settings, losses, trace):
        self.endpoints = {"sender": sender, "receiver": receiver}
        self.settings = settings
        self.losses = losses
        self.trace = trace
        self.clock = 0
        self.queue = []
        self.order = count()
        self.timers = {}
        self.sent = {"data": 0, "ack": 0}
        self.lost = 0
        self.received = []
        self.gave_up = False
        for endpoint in self.endpoints.values():
            next(endpoint)

    def log(self, text):
        if self.trace:
            print(f"  t={self.clock:<3} {text}")

    def schedule(self, delay, target, event):
        ticket = next(self.order)
        heapq.heappush(self.queue, (self.clock + delay, ticket, target, event))
        return ticket

    def transmit(self, kind, target, packet):
        self.sent[kind] += 1
        dropped = self.sent[kind] in self.losses[kind]
        body = f" {packet.body!r}" if kind == "data" else ""
        self.log(f"{kind} {packet.seq}{body} sent{' - lost' if dropped else ''}")
        if dropped:
            self.lost += 1
        else:
            self.schedule(self.settings["delay"], target, packet)

    def perform(self, action):
        match action:
            case Data():
                self.transmit("data", "receiver", action)
            case Ack():
                self.transmit("ack", "sender", action)
            case SetTimer(seq):
                self.timers[seq] = self.schedule(
                    self.settings["timeout"], "sender", Expired(seq))
            case StopTimer(seq):
                self.timers.pop(seq, None)
            case Deliver(body):
                self.received.append(body)
                self.log(f"delivered {body!r}")
            case GiveUp(seq):
                self.gave_up = True
                self.log(f"sender gives up on packet {seq}")

    def dispatch(self, target, event):
        for action in self.endpoints[target].send(event):
            self.perform(action)

    def run(self, total):
        self.dispatch("sender", Start())
        while self.queue and not self.gave_up:
            time, ticket, target, event = heapq.heappop(self.queue)
            if isinstance(event, Expired):
                if self.timers.get(event.seq) != ticket:
                    continue  # the timer was stopped or restarted
                self.clock = time
                self.log(f"timeout for packet {event.seq}")
            self.clock = time
            self.dispatch(target, event)
        finished = not self.gave_up and len(self.received) == total
        return Outcome(finished, self.clock, self.sent["data"], self.sent["ack"],
                       self.lost, "".join(self.received))


class CommandError(Exception):
    pass


def positive(text):
    if not text.isdecimal() or int(text) == 0:
        raise CommandError(f"expected a positive number, got '{text}'")
    return int(text)


class Lab:
    def __init__(self):
        self.settings = {"window": 3, "timeout": 10, "delay": 3, "chunk": 4}
        self.losses = {"data": set(), "ack": set()}
        self.trace = True

    def transfer(self, name, text, trace):
        size = self.settings["chunk"]
        chunks = [text[i:i + size] for i in range(0, len(text), size)]
        protocol = PROTOCOLS[name]
        window = protocol.fixed_window or self.settings["window"]
        link = Link(protocol.sender(chunks, window), protocol.receiver(window),
                    self.settings, self.losses, trace)
        return link.run(len(chunks))

    def execute(self, line):
        verb, _, rest = line.partition(" ")
        rest = rest.strip()
        match verb, rest.split():
            case "set", [name, value]:
                self.change_setting(name, positive(value))
            case "lose", ["none"]:
                self.losses = {"data": set(), "ack": set()}
                print("no losses")
            case "lose", ["data" | "ack" as kind, first, *others]:
                self.losses[kind] |= {positive(n) for n in (first, *others)}
                print(f"losing {kind} transmissions {sorted(self.losses[kind])}")
            case "trace", ["on" | "off" as state]:
                self.trace = state == "on"
                print(f"trace {state}")
            case "send", [name, _, *_]:
                if name not in PROTOCOLS:
                    raise CommandError(f"unknown protocol '{name}'")
                self.send(name, rest.removeprefix(name).strip())
            case "compare", [_, *_]:
                self.compare(rest)
            case "show", []:
                print(", ".join(f"{key} {value}" for key, value in self.settings.items()))
                for kind, numbers in self.losses.items():
                    print(f"  lost {kind}: {', '.join(map(str, sorted(numbers))) or 'none'}")
            case "set" | "lose" | "trace" | "send" | "compare" | "show", _:
                raise CommandError(f"wrong arguments for '{verb}'")
            case _:
                raise CommandError(f"unknown command '{verb}'")

    def change_setting(self, name, value):
        if name not in self.settings:
            raise CommandError(f"no setting called '{name}'")
        changed = self.settings | {name: value}
        if changed["timeout"] <= 2 * changed["delay"]:
            raise CommandError("timeout must be longer than a round trip (twice the delay)")
        self.settings = changed
        print(f"{name} = {value}")

    def send(self, name, text):
        print(f"{name}: sending {text!r}")
        outcome = self.transfer(name, text, self.trace)
        verdict = "complete" if outcome.finished else "FAILED"
        print(f"  {verdict} at t={outcome.time}: {outcome.data_sent} data, "
              f"{outcome.acks_sent} acks, {outcome.lost} lost, received {outcome.text!r}")

    def compare(self, text):
        print(f"{'protocol':<10} {'time':>5} {'data':>5} {'acks':>5} {'lost':>5}  result")
        for name in PROTOCOLS:
            outcome = self.transfer(name, text, trace=False)
            print(f"{name:<10} {outcome.time:>5} {outcome.data_sent:>5} "
                  f"{outcome.acks_sent:>5} {outcome.lost:>5}  "
                  f"{'ok' if outcome.finished else 'failed'}")


def main():
    lab = Lab()
    for number, line in enumerate(map(str.strip, sys.stdin), 1):
        if not line or line.startswith("#"):
            continue
        try:
            lab.execute(line)
        except CommandError as error:
            print(f"input line {number}: {error}")


if __name__ == "__main__":
    main()
