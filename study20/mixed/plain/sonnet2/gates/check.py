"""The `check` command: the size of a design."""
from hierarchy import modules_below


def totals(top, by_name):
    """Per module: (registers, register bits, instances, {module: uses})."""
    result = {}
    for module in modules_below(top, by_name):
        regs = module.signals("reg")
        count, bits = len(regs), sum(r.width for r in regs)
        instances, uses = 0, {}
        for part in module.parts():
            c_count, c_bits, c_instances, c_uses = result[part.module_name]
            count += c_count
            bits += c_bits
            instances += c_instances + 1
            uses[part.module_name] = uses.get(part.module_name, 0) + 1
            for name, times in c_uses.items():
                uses[name] = uses.get(name, 0) + times
        result[module.name] = (count, bits, instances, uses)
    return result[top.name]


def report(top, by_name):
    registers, register_bits, instances, uses = totals(top, by_name)
    lines = ["module " + top.name]
    for kind in ("input", "output"):
        signals = top.signals(kind)
        lines.append("%ss %d, bits %d"
                     % (kind, len(signals), sum(s.width for s in signals)))
    lines.append("registers %d, bits %d" % (registers, register_bits))
    lines.append("instances %d" % instances)
    lines += ["uses %s %d" % (name, uses[name]) for name in sorted(uses)]
    return "".join(line + "\n" for line in lines)
