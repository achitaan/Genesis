"""Reads the packets for the command test."""
from items import BadItem, read_address, read_service_range, split_line


class Packet:
    def __init__(self, line: int, words: list[str]) -> None:
        self.line = line
        self.source_text = words[0]
        self.target_text = words[1]
        self.service_text = words[2]
        self.source = read_address(words[0])
        self.target = read_address(words[1])
        low, high = read_service_range(words[2])
        if low != high or "-" in words[2]:
            raise BadItem()
        self.service = low


class PacketFile:
    def __init__(self, path: str, text: str) -> None:
        self.packets: list[Packet] = []
        self.errors: list[str] = []
        number = 0
        for source in text.split("\n"):
            number += 1
            words = split_line(source)
            if len(words) == 0:
                continue
            try:
                if len(words) != 3:
                    raise BadItem()
                self.packets.append(Packet(number, words))
            except BadItem:
                self.errors.append(f"{path}:{number}: bad packet")
