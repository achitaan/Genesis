import sys


def read_paragraphs(lines):
    """Return each paragraph as a list of words."""
    paragraphs = []
    words = []
    for line in lines:
        if line.strip():
            words.extend(line.split())
        elif words:
            paragraphs.append(words)
            words = []
    if words:
        paragraphs.append(words)
    return paragraphs


def fill(words, width):
    """Split words greedily into lines, each a list of words."""
    pieces = [
        word[i:i + width] for word in words for i in range(0, len(word), width)
    ]
    lines = []
    current = []
    length = 0
    for piece in pieces:
        if current and length + 1 + len(piece) > width:
            lines.append(current)
            current = []
        if current:
            length += 1 + len(piece)
        else:
            length = len(piece)
        current.append(piece)
    lines.append(current)
    return lines


def justify(words, width):
    gaps = len(words) - 1
    spaces = width - sum(map(len, words))
    each, extra = divmod(spaces, gaps)
    result = words[0]
    for i, word in enumerate(words[1:]):
        result += " " * (each + (i < extra)) + word
    return result


def align(words, width, mode, is_last):
    text = " ".join(words)
    if mode == "right":
        return text.rjust(width)
    if mode == "center":
        return " " * ((width - len(text)) // 2) + text
    if mode == "full" and not is_last and len(words) > 1:
        return justify(words, width)
    return text


def main():
    header, *lines = sys.stdin.read().splitlines()
    width, mode = header.split()
    width = int(width)

    for number, words in enumerate(read_paragraphs(lines)):
        if number:
            print()
        filled = fill(words, width)
        for i, line in enumerate(filled):
            print(align(line, width, mode, i == len(filled) - 1))


if __name__ == "__main__":
    main()
