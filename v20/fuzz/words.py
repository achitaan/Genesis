import shlex
import sys
import textwrap

for line in sys.stdin:
    text = line.rstrip("\n").replace("^", "\n").replace("~", "\t")
    w = len(text) % 17 + 1
    print(textwrap.wrap(text, w), textwrap.wrap(text, w, break_long_words=False), textwrap.wrap(text, w, break_on_hyphens=False))
    print(textwrap.fill(text, width=w + 4, initial_indent="* ", subsequent_indent="   "))
    print(repr(textwrap.dedent(text)), repr(textwrap.indent(text, "> ")))
    print(textwrap.shorten(text, w + 5), textwrap.shorten(text, width=w + 2, placeholder=".."))
    print(text.splitlines(True), [text.expandtabs(w % 9)], len(text.encode()), text.translate(str.maketrans("ab-", "xyz", "c")))
    if text.isascii():
        print([text.swapcase()], [text.casefold()], text.isidentifier())
    try:
        print(shlex.split(text), shlex.quote(text))
    except ValueError as e:
        print("error", e)
