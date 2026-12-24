"""Pin-jointed plane truss checker (direct stiffness method).

The input is split into sections; '#' starts a comment.  Units are m, kN and,
for material properties, GPa (modulus) and MPa (yield).  Areas are in cm^2 and
second moments of area in cm^4.

    [materials]   NAME E_GPA YIELD_MPA DENSITY_KG_M3
    [sections]    NAME AREA_CM2 I_CM4
    [nodes]       NAME X Y
    [members]     NAME NODE NODE MATERIAL SECTION
    [supports]    NODE pin | rollerx | rollery      (rollerx slides along x)
    [case NAME]   NODE FX FY           point load, +y is up
                  selfweight           include member weight
    [combo NAME]  FACTOR CASE

Every case and combination is solved after the whole input has been read.
"""

import math
import sys
from itertools import count

GRAVITY = 9.80665
SUPPORTS = {"pin": (True, True), "rollerx": (False, True), "rollery": (True, False)}


class InputError(Exception):
    pass


def number(text, *, positive=False):
    try:
        value = float(text)
    except ValueError:
        raise InputError(f"'{text}' is not a number") from None
    if not math.isfinite(value) or (positive and value <= 0):
        raise InputError(f"'{text}' must be a {'positive' if positive else 'finite'} number")
    return value


class Material:
    def __init__(self, fields):
        modulus, strength, density = (number(f, positive=True) for f in fields)
        self.modulus = modulus * 1e6      # kN/m^2
        self.strength = strength * 1e3    # kN/m^2
        self.density = density


class Section:
    def __init__(self, fields):
        area, inertia = (number(f, positive=True) for f in fields)
        self.area = area * 1e-4
        self.inertia = inertia * 1e-8


class Member:
    def __init__(self, name, start, end, material, section):
        self.name = name
        self.ends = (start, end)
        self.material = material
        self.section = section
        dx = end.x - start.x
        dy = end.y - start.y
        self.length = math.hypot(dx, dy)
        if self.length == 0:
            raise InputError("member has zero length")
        self.cos = dx / self.length
        self.sin = dy / self.length

    @property
    def direction(self):
        """Coefficients that turn end displacements into elongation."""
        return (-self.cos, -self.sin, self.cos, self.sin)

    @property
    def stiffness(self):
        return self.material.modulus * self.section.area / self.length

    @property
    def weight(self):
        return self.material.density * self.section.area * self.length * GRAVITY / 1000

    @property
    def dofs(self):
        start, end = self.ends
        return (*start.dofs, *end.dofs)

    def capacity(self, force):
        """Axial capacity for the sign of the force, and the governing mode."""
        squash = self.material.strength * self.section.area
        if force >= 0:
            return squash, "yield"
        euler = math.pi ** 2 * self.material.modulus * self.section.inertia / self.length ** 2
        return (euler, "buckling") if euler < squash else (squash, "yield")


class Node:
    def __init__(self, name, x, y, index):
        self.name = name
        self.x = x
        self.y = y
        self.dofs = (2 * index, 2 * index + 1)


def solve_linear(matrix, vector):
    """Gauss-Jordan elimination; returns None for a singular system."""
    size = len(vector)
    table = [row[:] + [value] for row, value in zip(matrix, vector)]
    scale = max((abs(v) for row in matrix for v in row), default=1.0)
    for col in range(size):
        best = max(range(col, size), key=lambda r: abs(table[r][col]))
        if abs(table[best][col]) <= 1e-10 * scale:
            return None
        table[col], table[best] = table[best], table[col]
        pivot = table[col][col]
        table[col] = [v / pivot for v in table[col]]
        for r in range(size):
            factor = table[r][col]
            if r != col and factor != 0:
                table[r] = [a - factor * b for a, b in zip(table[r], table[col])]
    return [row[size] for row in table]


class Model:
    def __init__(self):
        self.materials = {}
        self.sections = {}
        self.nodes = {}
        self.members = {}
        self.supports = {}
        self.cases = {}
        self.combos = {}

    # -- section handlers: each receives the fields of one line ------------

    def add_materials(self, fields):
        name, *rest = expect(fields, 4, "NAME E YIELD DENSITY")
        unique(self.materials, name, "material")
        self.materials[name] = Material(rest)

    def add_sections(self, fields):
        name, *rest = expect(fields, 3, "NAME AREA I")
        unique(self.sections, name, "section")
        self.sections[name] = Section(rest)

    def add_nodes(self, fields):
        name, x, y = expect(fields, 3, "NAME X Y")
        unique(self.nodes, name, "node")
        self.nodes[name] = Node(name, number(x), number(y), len(self.nodes))

    def add_members(self, fields):
        name, a, b, material, section = expect(fields, 5, "NAME NODE NODE MATERIAL SECTION")
        unique(self.members, name, "member")
        if a == b:
            raise InputError("member joins a node to itself")
        self.members[name] = Member(
            name,
            lookup(self.nodes, a, "node"),
            lookup(self.nodes, b, "node"),
            lookup(self.materials, material, "material"),
            lookup(self.sections, section, "section"),
        )

    def add_supports(self, fields):
        node, kind = expect(fields, 2, "NODE TYPE")
        lookup(self.nodes, node, "node")
        unique(self.supports, node, "support at")
        self.supports[node] = lookup(SUPPORTS, kind, "support type")

    def add_case(self, name, fields):
        case = self.cases[name]
        if fields == ["selfweight"]:
            case["selfweight"] = True
            return
        node, fx, fy = expect(fields, 3, "NODE FX FY")
        lookup(self.nodes, node, "node")
        load = (number(fx), number(fy))
        old = case["loads"].get(node, (0.0, 0.0))
        case["loads"][node] = (old[0] + load[0], old[1] + load[1])

    def add_combo(self, name, fields):
        factor, case = expect(fields, 2, "FACTOR CASE")
        self.combos[name].append((number(factor), lookup(self.cases, case, "case")))

    def open_section(self, header):
        """Return the line handler for a '[...]' header."""
        words = header.strip("[]").split()
        if len(words) == 1 and words[0] in ("materials", "sections", "nodes", "members", "supports"):
            return getattr(self, f"add_{words[0]}")
        if len(words) == 2 and words[0] in ("case", "combo"):
            kind, name = words
            if name in self.cases or name in self.combos:
                raise InputError(f"duplicate load case '{name}'")
            if kind == "case":
                self.cases[name] = {"loads": {}, "selfweight": False}
                return lambda fields: self.add_case(name, fields)
            self.combos[name] = []
            return lambda fields: self.add_combo(name, fields)
        raise InputError(f"unknown section {header}")

    # -- analysis -----------------------------------------------------------

    def load_vector(self, case):
        forces = [0.0] * (2 * len(self.nodes))
        for name, (fx, fy) in case["loads"].items():
            x_dof, y_dof = self.nodes[name].dofs
            forces[x_dof] += fx
            forces[y_dof] += fy
        if case["selfweight"]:
            for member in self.members.values():
                for node in member.ends:
                    forces[node.dofs[1]] -= member.weight / 2
        return forces

    def stiffness_matrix(self):
        size = 2 * len(self.nodes)
        matrix = [[0.0] * size for _ in range(size)]
        for member in self.members.values():
            vector = member.direction
            for i, row in enumerate(member.dofs):
                for j, col in enumerate(member.dofs):
                    matrix[row][col] += member.stiffness * vector[i] * vector[j]
        return matrix

    def fixed_dofs(self):
        fixed = set()
        for name, flags in self.supports.items():
            fixed.update(dof for dof, held in zip(self.nodes[name].dofs, flags) if held)
        return fixed

    def analyse(self, forces):
        matrix = self.stiffness_matrix()
        fixed = self.fixed_dofs()
        free = [d for d in range(len(forces)) if d not in fixed]
        solution = solve_linear([[matrix[r][c] for c in free] for r in free],
                                [forces[d] for d in free])
        if solution is None:
            return None
        displacement = [0.0] * len(forces)
        for dof, value in zip(free, solution):
            displacement[dof] = value
        reactions = {
            dof: sum(k * u for k, u in zip(matrix[dof], displacement)) - forces[dof]
            for dof in fixed
        }
        axial = {
            m.name: m.stiffness * sum(a * displacement[d] for a, d in zip(m.direction, m.dofs))
            for m in self.members.values()
        }
        return displacement, reactions, axial


def expect(fields, size, usage):
    if len(fields) != size:
        raise InputError(f"expected {usage}")
    return fields


def unique(table, name, kind):
    if name in table:
        raise InputError(f"duplicate {kind} '{name}'")


def lookup(table, name, kind):
    if name not in table:
        raise InputError(f"unknown {kind} '{name}'")
    return table[name]


def read_model(lines):
    model = Model()
    handler = None
    for line_no, raw in zip(count(1), lines):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            if line.startswith("["):
                handler = None
                handler = model.open_section(line)
            elif handler is None:
                raise InputError("data outside a valid section")
            else:
                handler(line.split())
        except InputError as error:
            print(f"line {line_no}: {error}")
    return model


def clean(value):
    return 0.0 if abs(value) < 5e-7 else value


def report(model, title, forces):
    print(f"\n=== {title} ===")
    result = model.analyse(forces)
    if result is None:
        print("unstable: the structure is a mechanism or is not supported enough")
        return None
    displacement, reactions, axial = result

    print("reactions (kN)")
    for name in model.supports:
        x, y = (clean(reactions.get(d, 0.0)) for d in model.nodes[name].dofs)
        print(f"  {name:<5} Rx={x:9.3f}  Ry={y:9.3f}")
    for axis, label in enumerate("xy"):
        residual = sum(forces[axis::2]) + sum(v for d, v in reactions.items() if d % 2 == axis)
        if abs(residual) > 1e-6:
            print(f"  WARNING: sum of forces in {label} is {residual:.3g} kN")

    print("members")
    print("  name  force(kN)  stress(MPa)  state        use   mode")
    worst = (0.0, "-")
    for name, member in model.members.items():
        force = clean(axial[name])
        stress = force / member.section.area / 1000
        capacity, mode = member.capacity(force)
        use = abs(force) / capacity
        state = "tension" if force > 0 else "compression" if force < 0 else "zero"
        flag = "  <-- FAILS" if use > 1 else ""
        print(f"  {name:<5} {force:9.3f}  {stress:11.2f}  {state:<11} {use:5.2f}  {mode}{flag}")
        worst = max(worst, (use, name))

    print("displacements (mm)")
    for node in model.nodes.values():
        dx, dy = (clean(displacement[d] * 1000) for d in node.dofs)
        print(f"  {node.name:<5} dx={dx:8.3f}  dy={dy:8.3f}")
    print(f"highest utilisation: {worst[0]:.2f} in {worst[1]}")
    return worst


def combined_loads(model, parts):
    total = [0.0] * (2 * len(model.nodes))
    for factor, case in parts:
        total = [t + factor * f for t, f in zip(total, model.load_vector(case))]
    return total


def main():
    model = read_model(sys.stdin)
    if not model.nodes or not model.members:
        print("nothing to analyse")
        return
    weight = sum(m.weight for m in model.members.values())
    print(f"truss: {len(model.nodes)} nodes, {len(model.members)} members, "
          f"self weight {weight:.3f} kN")
    degree = len(model.members) + len(model.fixed_dofs()) - 2 * len(model.nodes)
    print("determinacy:", "statically determinate" if degree == 0
          else f"indeterminate to degree {degree}" if degree > 0
          else f"deficient by {-degree} (mechanism)")

    jobs = [(f"case {name}", model.load_vector(case)) for name, case in model.cases.items()]
    for name, parts in model.combos.items():
        if parts:
            jobs.append((f"combo {name}", combined_loads(model, parts)))
        else:
            print(f"combo {name} is empty, skipped")

    summary = []
    for title, forces in jobs:
        worst = report(model, title, forces)
        if worst:
            summary.append((worst, title))
    if summary:
        (use, member), title = max(summary)
        verdict = "PASS" if use <= 1 else "FAIL"
        print(f"\noverall: {verdict}, governing {title}, member {member}, utilisation {use:.2f}")


if __name__ == "__main__":
    main()
