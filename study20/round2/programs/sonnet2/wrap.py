import sys


def fill(words, width):
    """Greedily group words into lines, cutting words longer than width."""
    pieces = []
    for word in words:
        pieces.extend(word[i:i + width] for i in range(0, len(word), width))

    lines = []
    line = []
    length = 0
    for word in pieces:
        if line and length + 1 + len(word) > width:
            lines.append(line)
            line = []
        length = length + 1 + len(word) if line else len(word)
        line.append(word)
    if line:
        lines.append(line)
    return lines


def align(words, width, mode, last):
    text = " ".join(words)
    if mode == "right":
        return text.rjust(width)
    if mode == "center":
        return " " * ((width - len(text)) // 2) + text
    if mode == "full" and not last and len(words) > 1:
        gaps = len(words) - 1
        base, extra = divmod(width - sum(map(len, words)), gaps)
        result = ""
        for i, word in enumerate(words[:-1]):
            result += word + " " * (base + (i < extra))
        return result + words[-1]
    return text


def main():
    header, _, body = sys.stdin.read().partition("\n")
    width, mode = header.split()
    width = int(width)

    paragraphs = []
    current = []
    for line in body.split("\n"):
        if line.strip():
            current.extend(line.split())
        elif current:
            paragraphs.append(current)
            current = []
    if current:
        paragraphs.append(current)

    output = []
    for words in paragraphs:
        lines = fill(words, width)
        output.append("\n".join(
            align(line, width, mode, i == len(lines) - 1)
            for i, line in enumerate(lines)
        ))
    if output:
        print("\n\n".join(output))


if __name__ == "__main__":
    main()
