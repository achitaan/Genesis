import textwrap, sys
T = """  The quick-brown fox---jumped over the well-known lazy dog's back; a self-contained
paragraph with	tabs, e-mail, --option-name and supercalifragilisticexpialidocious words -- ok? "x"--y  end.  """
for w in (1, 5, 10, 13, 20, 40, 70):
    print(textwrap.wrap(T, w))
    print(textwrap.fill(T, width=w, initial_indent="* ", subsequent_indent="   ") if w > 4 else "")
    print(textwrap.wrap(T, w, break_long_words=False), textwrap.wrap(T, w, break_on_hyphens=False))
    if w > 5:
        print(textwrap.shorten(T, w), textwrap.shorten(T, width=w, placeholder="..."))
print(textwrap.dedent("  a\n    b\n\n  c\n   \n"), textwrap.dedent("\ta\n  b"), textwrap.indent("a\n\nb\n", "> "), textwrap.wrap("", 5), textwrap.wrap("é-é漢字 ünï-cödé", 4))
try:
    textwrap.wrap("a", 0)
except ValueError as e:
    print(e)
