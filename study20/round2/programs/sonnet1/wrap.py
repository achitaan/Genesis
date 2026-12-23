import re
import sys


def fill(words, width):
    """Greedily group words into lines of at most width characters."""
    lines = []
    line = []
    length = 0
    for word in words:
        for start in range(0, len(word), width):
            piece = word[start:start + width]
            if line and length + 1 + len(piece) > width:
                lines.append(line)
                line = []
            length = length + 1 + len(piece) if line else len(piece)
            line.append(piece)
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
        spaces, extra = divmod(width - sum(map(len, words)), gaps)
        result = words[0]
        for i, word in enumerate(words[1:]):
            result += " " * (spaces + (i < extra)) + word
        return result
    return text


def main():
    header, _, body = sys.stdin.read().partition("\n")
    if not header.strip():
        return
    width, mode = header.split()
    width = int(width)

    output = []
    for paragraph in re.split(r"\n\s*\n", body):
        lines = fill(paragraph.split(), width)
        if lines:
            output.append("\n".join(
                align(words, width, mode, i == len(lines) - 1)
                for i, words in enumerate(lines)
            ))
    if output:
        print("\n\n".join(output))


if __name__ == "__main__":
    main()
