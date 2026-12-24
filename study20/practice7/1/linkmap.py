"""A static linker for a textual object format.

Input is a series of commands and modules:

    base text 0x1000            load address of a section (text, data or bss)
    entry main                  the symbol where execution starts
    library mathlib             modules up to `endlibrary` are archive members,
                                linked only if they define something needed
    module name                 begins an object file, finished by `end`
      section text              later lines describe this section
      align 4
      export name / weak name   define a symbol here (global / weak)
      local name                define a symbol visible in this module only
      bytes 01 02 ff
      ref abs32 symbol+4        emit a field to be patched: abs32, rel32,
                                abs16 or hi16 (upper half of the address)
      skip 16                   reserve zeroed space

Output is a link map, a hex dump of the image and any errors.
"""

import re
import struct
import sys
from collections import namedtuple

SECTIONS = ("text", "data", "bss")
FIELD_SIZE = {"abs32": 4, "rel32": 4, "abs16": 2, "hi16": 2}

Symbol = namedtuple("Symbol", "name module section offset binding")
Reloc = namedtuple("Reloc", "section offset kind symbol addend line")


class ParseError(Exception):
    pass


def new_module(name, library):
    return {
        "name": name,
        "library": library,
        "data": {section: bytearray() for section in SECTIONS},
        "align": dict.fromkeys(SECTIONS, 1),
        "symbols": {},
        "relocs": [],
    }


def number(text):
    try:
        value = int(text, 0)
    except ValueError:
        raise ParseError(f"bad number {text!r}") from None
    if value < 0:
        raise ParseError(f"{text} is negative")
    return value


def pad(data, alignment):
    data.extend(bytes(-len(data) % alignment))


def module_line(module, section, words, line_no):
    """Handle one line inside a module and return the current section."""
    keyword, *args = words
    if keyword == "section":
        if len(args) != 1 or args[0] not in SECTIONS:
            raise ParseError(f"unknown section {' '.join(args)!r}")
        return args[0]
    data = module["data"][section]
    if keyword == "bytes":
        try:
            raw = bytes.fromhex("".join(args))
        except ValueError:
            raise ParseError("bytes must be pairs of hex digits") from None
        if section == "bss":
            raise ParseError("bss cannot hold initialised bytes")
        data.extend(raw)
    elif keyword == "ref" and len(args) == 2:
        kind, target = args
        match = re.fullmatch(r"([\w.$]+)(?:([+-])(\w+))?", target)
        if kind not in FIELD_SIZE or not match:
            raise ParseError(f"bad reference {kind} {target}")
        if section == "bss":
            raise ParseError("bss cannot hold references")
        addend = number(match[3] or "0")
        if match[2] == "-":
            addend = -addend
        module["relocs"].append(Reloc(section, len(data), kind, match[1], addend, line_no))
        data.extend(bytes(FIELD_SIZE[kind]))
    elif keyword in ("export", "weak", "local") and len(args) == 1:
        name = args[0]
        if name in module["symbols"]:
            raise ParseError(f"{name} is defined twice in {module['name']}")
        module["symbols"][name] = Symbol(name, module["name"], section, len(data), keyword)
    elif keyword == "skip" and len(args) == 1:
        data.extend(bytes(number(args[0])))
    elif keyword == "align" and len(args) == 1:
        amount = number(args[0])
        if amount == 0 or amount & (amount - 1):
            raise ParseError(f"alignment {amount} is not a power of two")
        module["align"][section] = max(amount, module["align"][section])
        pad(data, amount)
    else:
        raise ParseError(f"cannot understand {' '.join(words)!r}")
    return section


def parse(lines, errors):
    config = {"base": {"text": 0x1000}, "entry": None}
    modules, names = [], set()
    module = library = None
    section = "text"
    for line_no, line in enumerate(lines, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            if module is not None:
                if words == ["end"]:
                    modules.append(module)
                    module = None
                else:
                    section = module_line(module, section, words, line_no)
                continue
            match words:
                case ["module", name]:
                    module, section = new_module(name, library), "text"
                    if name in names:
                        module["name"] = f"{name}@{line_no}"
                        raise ParseError(f"second module called {name}")
                    names.add(name)
                case ["library", name]:
                    library = name
                case ["endlibrary"]:
                    library = None
                case ["entry", name]:
                    config["entry"] = name
                case ["base", target, address] if target in SECTIONS:
                    config["base"][target] = number(address)
                case _:
                    raise ParseError(f"cannot understand {' '.join(words)!r}")
        except ParseError as exc:
            errors.append(f"line {line_no}: {exc}")
    if module is not None:
        errors.append(f"module {module['name']} has no end")
        modules.append(module)
    return config, modules


def select(modules, entry, errors):
    """Choose the modules to link and build the table of global symbols."""
    chosen, table, wanted = [], {}, []

    def include(module, reason):
        chosen.append((module, reason))
        for symbol in module["symbols"].values():
            if symbol.binding == "local":
                continue
            other = table.get(symbol.name)
            if other is None or (other.binding == "weak" and symbol.binding == "export"):
                table[symbol.name] = symbol
            elif other.binding == symbol.binding == "export":
                errors.append(f"{symbol.name} is exported by both {other.module} and {symbol.module}")
        for reloc in module["relocs"]:
            if reloc.symbol not in module["symbols"]:
                wanted.append((reloc.symbol, module["name"]))

    for module in modules:
        if module["library"] is None:
            include(module, "given")
    if entry:
        wanted.append((entry, "entry"))

    members = [m for m in modules if m["library"] is not None]
    index = {}
    for member in members:
        for symbol in member["symbols"].values():
            if symbol.binding != "local":
                index.setdefault(symbol.name, member)
    loaded = set()
    for name, user in wanted:           # grows while members are pulled in
        member = index.get(name)
        if name not in table and member and member["name"] not in loaded:
            loaded.add(member["name"])
            include(member, f"{member['library']}, for {name} in {user}")
    unused = [m["name"] for m in members if m["name"] not in loaded]
    return chosen, table, unused


def lay_out(chosen, bases, errors):
    """Give every module's part of every section an address."""
    placement, extents = {}, {}
    cursor = 0
    for section in SECTIONS:
        start = bases.get(section, -(-cursor // 16) * 16)
        cursor = start
        for module, _ in chosen:
            size = len(module["data"][section])
            alignment = module["align"][section]
            if size:
                cursor = -(-cursor // alignment) * alignment
            placement[module["name"], section] = cursor
            cursor += size
        extents[section] = (start, cursor)
    used = sorted((lo, hi, name) for name, (lo, hi) in extents.items() if hi > lo)
    for (_, hi, first), (lo, _, second) in zip(used, used[1:]):
        if lo < hi:
            errors.append(f"sections {first} and {second} overlap at {lo:#06x}")
    return placement, extents


def patch(module, table, placement, errors):
    """Apply one module's relocations to its section data."""
    for reloc in module["relocs"]:
        where = f"line {reloc.line}: {module['name']}"
        symbol = module["symbols"].get(reloc.symbol) or table.get(reloc.symbol)
        # A strong definition elsewhere overrides this module's own weak one.
        if symbol and symbol.binding == "weak":
            symbol = table[reloc.symbol]
        if symbol is None:
            errors.append(f"{where}: undefined symbol {reloc.symbol}")
            continue
        value = placement[symbol.module, symbol.section] + symbol.offset + reloc.addend
        data = module["data"][reloc.section]
        site = placement[module["name"], reloc.section] + reloc.offset
        try:
            if reloc.kind == "abs32":
                struct.pack_into("<I", data, reloc.offset, value)
            elif reloc.kind == "rel32":
                struct.pack_into("<i", data, reloc.offset, value - (site + 4))
            elif reloc.kind == "abs16":
                struct.pack_into("<H", data, reloc.offset, value)
            else:
                struct.pack_into("<H", data, reloc.offset, value >> 16)
        except struct.error:
            errors.append(f"{where}: {reloc.symbol} = {value:#x} does not fit {reloc.kind}")


def print_map(chosen, table, unused, placement, extents):
    print("modules")
    for module, reason in chosen:
        sizes = " ".join(f"{s}={len(module['data'][s])}" for s in SECTIONS if module["data"][s])
        print(f"  {module['name']:<10} {sizes or 'empty':<24} ({reason})")
    if unused:
        print(f"  not needed: {', '.join(unused)}")
    print("sections")
    for section, (lo, hi) in extents.items():
        print(f"  {section:<5} {lo:#010x}..{hi:#010x} {hi - lo:>6} bytes")
    print("symbols")
    rows = [(placement[s.module, s.section] + s.offset, s.name, s) for s in table.values()]
    for address, name, symbol in sorted(rows):
        note = " weak" if symbol.binding == "weak" else ""
        print(f"  {address:#010x} {symbol.section:<5} {name} [{symbol.module}]{note}")


def print_image(chosen, placement, extents):
    print("image")
    for section in ("text", "data"):
        lo, hi = extents[section]
        image = bytearray(hi - lo)
        for module, _ in chosen:
            start = placement[module["name"], section] - lo
            data = module["data"][section]
            image[start:start + len(data)] = data
        for offset in range(0, len(image), 16):
            row = image[offset:offset + 16]
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
            print(f"  {lo + offset:08x}  {row.hex(' '):<47}  {text}")


def main():
    errors = []
    config, modules = parse(sys.stdin.read().splitlines(), errors)
    chosen, table, unused = select(modules, config["entry"], errors)
    placement, extents = lay_out(chosen, config["base"], errors)
    for module, _ in chosen:
        patch(module, table, placement, errors)

    print_map(chosen, table, unused, placement, extents)
    print_image(chosen, placement, extents)
    entry = table.get(config["entry"])
    if entry:
        address = placement[entry.module, entry.section] + entry.offset
        print(f"entry {entry.name} at {address:#010x}")
    elif config["entry"]:
        errors.append(f"entry symbol {config['entry']} is undefined")
    else:
        errors.append("no entry symbol given")
    print(f"{len(errors)} error(s)" if errors else "linked without errors")
    for message in errors:
        print(f"  {message}")


if __name__ == "__main__":
    main()
