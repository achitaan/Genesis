"""Ceramic glaze calculator: unity molecular formula from a batch recipe.

    material NAME OXIDE=PERCENT ... [loi=PERCENT]
    recipe NAME CONE
    NAME PARTS            (inside a recipe)
    batch GRAMS           (optional, scales the printed batch)
    end

A few common materials are built in; "material" adds or replaces one.
"""
import sys

MOLAR_MASS = {
    "SiO2": 60.08, "Al2O3": 101.96, "B2O3": 69.62, "Na2O": 61.98,
    "K2O": 94.20, "CaO": 56.08, "MgO": 40.30, "ZnO": 81.38,
    "BaO": 153.33, "Li2O": 29.88, "Fe2O3": 159.69, "TiO2": 79.87,
}
FLUXES = ("Na2O", "K2O", "Li2O", "CaO", "MgO", "ZnO", "BaO")
OTHERS = ("B2O3", "Al2O3", "SiO2", "Fe2O3", "TiO2")

BUILT_IN = {
    "silica": "SiO2=100",
    "kaolin": "SiO2=46.5 Al2O3=39.5 loi=14",
    "feldspar": "SiO2=68 Al2O3=18.5 K2O=10 Na2O=3 loi=0.5",
    "whiting": "CaO=56 loi=44",
    "dolomite": "CaO=30.4 MgO=21.9 loi=47.7",
    "talc": "SiO2=63.4 MgO=31.9 loi=4.7",
    "frit3134": "SiO2=46.5 B2O3=23.1 CaO=20.1 Na2O=10.3",
    "zinc_oxide": "ZnO=100",
    "red_iron": "Fe2O3=98 loi=2",
}

# Typical limit ranges (moles per mole of flux) by firing cone.
LIMITS = {
    "6": {"Al2O3": (0.25, 0.65), "SiO2": (2.4, 4.7), "B2O3": (0.0, 0.35)},
    "10": {"Al2O3": (0.30, 0.70), "SiO2": (3.0, 5.0), "B2O3": (0.0, 0.1)},
    "04": {"Al2O3": (0.15, 0.40), "SiO2": (1.4, 2.8), "B2O3": (0.3, 1.0)},
}


def positive(text):
    value = float(text)
    if not 0 < value < 1e7:
        raise ValueError(f"expected a positive amount, got {text}")
    return value


def parse_analysis(pairs):
    """Turn ["SiO2=50", "loi=5"] into ({oxide: percent}, loi)."""
    oxides, loss = {}, 0.0
    for pair in pairs:
        key, equals, text = pair.partition("=")
        if not equals:
            raise ValueError(f"expected OXIDE=PERCENT, got {pair}")
        if key != "loi" and key not in MOLAR_MASS:
            raise ValueError(f"unknown oxide {key}")
        value = float(text)
        if not 0 <= value <= 100:
            raise ValueError(f"{key} percentage out of range")
        if key == "loi":
            loss = value
        else:
            oxides[key] = value
    total = sum(oxides.values()) + loss
    if not oxides or total > 101:
        raise ValueError(f"analysis totals {total:.1f}%")
    return oxides, loss


def oxide_moles(ingredients, materials):
    moles = {}
    for name, parts in ingredients.items():
        oxides, _ = materials[name]
        for oxide, percent in oxides.items():
            grams = parts * percent / 100
            moles[oxide] = moles.get(oxide, 0.0) + grams / MOLAR_MASS[oxide]
    return moles


def unity_formula(moles):
    """Scale so the fluxes sum to one mole. None if there is no flux."""
    flux = sum(moles.get(oxide, 0.0) for oxide in FLUXES)
    if flux == 0:
        return None
    return {oxide: amount / flux for oxide, amount in moles.items()}


def surface_guess(formula):
    silica = formula.get("SiO2", 0.0)
    alumina = formula.get("Al2O3", 0.0)
    if not alumina:
        return None, "runny (no alumina to stiffen the melt)"
    ratio = silica / alumina
    if ratio < 5:
        return ratio, "matte"
    if ratio < 7:
        return ratio, "satin"
    return ratio, "gloss"


def thermal_expansion(moles):
    """Appen-style linear estimate, in units of 1e-6 per degree C."""
    coefficient = {
        "SiO2": 3.8, "Al2O3": 5.0, "B2O3": 0.0, "Na2O": 39.5, "K2O": 46.5,
        "Li2O": 27.0, "CaO": 13.0, "MgO": 6.0, "ZnO": 5.0, "BaO": 20.0,
        "Fe2O3": 12.5, "TiO2": 3.0,
    }
    total = sum(moles.values())
    return sum(coefficient[o] * m / total for o, m in moles.items())


def report(name, cone, ingredients, batch, materials):
    print(f"## {name} (cone {cone})")
    total = sum(ingredients.values())
    size = batch or 100.0
    print(f"  batch for {size:g} g")
    for material, parts in ingredients.items():
        print(f"    {material:<12} {parts / total * size:9.1f} g")

    moles = oxide_moles(ingredients, materials)
    formula = unity_formula(moles)
    if formula is None:
        print("  no fluxes: this will not melt\n")
        return
    loss = sum(parts * materials[m][1] / 100
               for m, parts in ingredients.items())
    print(f"  loss on ignition {loss / total:.1%}")
    print("  unity formula")
    for group, members in (("fluxes", FLUXES), ("others", OTHERS)):
        print(f"    {group}:")
        for oxide in members:
            if oxide in formula:
                print(f"      {oxide:<6} {formula[oxide]:6.3f}")

    ratio, surface = surface_guess(formula)
    if ratio is not None:
        print(f"  SiO2:Al2O3 = {ratio:.2f}")
    print(f"  likely surface: {surface}")
    alkali = sum(formula.get(o, 0) for o in ("Na2O", "K2O", "Li2O"))
    print(f"  R2O:RO = {alkali:.2f}:{1 - alkali:.2f}")
    print(f"  expansion estimate {thermal_expansion(moles):.1f}")

    limits = LIMITS.get(cone)
    if limits is None:
        print(f"  no limit table for cone {cone}")
    else:
        for oxide, (low, high) in limits.items():
            value = formula.get(oxide, 0.0)
            if value < low:
                print(f"  ! {oxide} {value:.2f} is below {low:.2f}")
            elif value > high:
                print(f"  ! {oxide} {value:.2f} is above {high:.2f}")
    print()


def main():
    materials = {name: parse_analysis(text.split())
                 for name, text in BUILT_IN.items()}
    recipe = None
    count = 0

    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        head, rest = words[0], words[1:]
        try:
            if head == "material":
                if len(rest) < 2:
                    raise ValueError("material needs a name and an analysis")
                materials[rest[0]] = parse_analysis(rest[1:])
            elif head == "recipe":
                if recipe:
                    raise ValueError(f"recipe {recipe['name']} is still open")
                if len(rest) != 2:
                    raise ValueError("usage: recipe NAME CONE")
                recipe = {"name": rest[0], "cone": rest[1],
                          "parts": {}, "batch": None}
            elif recipe is None:
                raise ValueError(f"'{head}' outside a recipe")
            elif head == "end":
                if recipe["parts"]:
                    report(recipe["name"], recipe["cone"], recipe["parts"],
                           recipe["batch"], materials)
                    count += 1
                else:
                    print(f"recipe {recipe['name']} has no ingredients")
                recipe = None
            elif len(rest) != 1:
                raise ValueError(f"expected one value after {head}")
            elif head == "batch":
                recipe["batch"] = positive(rest[0])
            elif head not in materials:
                raise ValueError(f"unknown material {head}")
            else:
                parts = recipe["parts"]
                parts[head] = parts.get(head, 0.0) + positive(rest[0])
        except ValueError as error:
            print(f"line {number}: {error}")

    if recipe:
        print(f"recipe {recipe['name']} was not closed with 'end'")
    print(f"{count} recipe(s) calculated")


if __name__ == "__main__":
    main()
