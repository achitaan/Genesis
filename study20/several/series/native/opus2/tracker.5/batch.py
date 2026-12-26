"""Runs the command lines of a text one after the other."""

from commands import Result, run_words
from errors import UsageError


def run_batch(text: str, folder: str) -> Result:
    outputs: list[str] = []
    number = 0
    for line in text.split("\n"):
        number += 1
        stripped = line.strip()
        if stripped == "" or stripped.startswith("#"):
            continue
        result = run_line(stripped, folder)
        outputs.append(result.output)
        if result.status != 0:
            outputs.append(f"stopped at line {number}\n")
            return Result("".join(outputs), result.status, result.complaint)
    return Result("".join(outputs), 0, "")


def run_line(line: str, folder: str) -> Result:
    try:
        words = split_words(line)
    except UsageError as error:
        return Result("", 2, "tracker: " + error.message + "\n")
    if "--store" in words or words[0] == "batch":
        return Result("", 2, "tracker: not allowed in a batch\n")
    return run_words(words + ["--store", folder])


def split_words(line: str) -> list[str]:
    """Divides a line into words, with quotes as in a shell."""
    words: list[str] = []
    word = ""
    inside = False  # whether a word has begun; it may still be empty
    quote = ""
    for character in line:
        if quote != "":
            if character == quote:
                quote = ""
            else:
                word += character
        elif character == '"' or character == "'":
            quote = character
            inside = True
        elif character.isspace():
            if inside:
                words.append(word)
            word = ""
            inside = False
        else:
            word += character
            inside = True
    if quote != "":
        raise UsageError("a quote is not closed")
    if inside:
        words.append(word)
    return words
