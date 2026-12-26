"""Sets of packets as boxes (sources, targets, services)."""
import sets


def overlaps(a, b):
    return all(sets.intersect(x, y) for x, y in zip(a, b))


def subtract(box, other):
    """Disjoint boxes holding the packets of box that are not in other."""
    if not overlaps(box, other):
        return [box]
    pieces = []
    common = []
    for axis in range(len(box)):
        outside = sets.subtract(box[axis], other[axis])
        if outside:
            pieces.append((*common, outside, *box[axis + 1:]))
        common.append(sets.intersect(box[axis], other[axis]))
    return pieces
