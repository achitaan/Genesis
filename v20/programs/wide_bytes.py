"""Long whole numbers as bytes and back, and patterns that start in the middle of a text."""
import re


def attempt(f):
    try:
        return f()
    except (OverflowError, ValueError) as e:
        return f"{type(e).__name__}: {e}"


for size in (0, 1, 2, 15, 16, 17, 18, 33, 40):
    for n in (0, 1, 255, 256, 3 ** 80, 2 ** 135, 2 ** 135 - 1, 2 ** 136 - 1, 2 ** 136, -1, -(2 ** 135), -(2 ** 135) - 1):
        for order in ("big", "little"):
            for signed in (False, True):
                data = attempt(lambda: n.to_bytes(size, order, signed=signed).hex())
                print(size, order, signed, data)
                if ":" not in data:
                    raw = bytes.fromhex(data)
                    print(int.from_bytes(raw, order, signed=signed) == n, int.from_bytes(raw, order), int.from_bytes(bytearray(raw), "big", signed=True))
print(attempt(lambda: int.from_bytes([1] * 20 + [255])))

word = re.compile(r"[a-zé]+|\b")
for text in ("ab cd ef", "é ab éé cd", ""):
    for start in (-3, 0, 1, 2, 3, 7, 8, 9, 10, 11, 99):
        for m in (word.match(text, start), word.search(text, start), word.fullmatch(text, start)):
            print(start, m and (m.span(), m.group()), end=" ")
        print(word.findall(text, start), [m.start() for m in word.finditer(text, start)])
