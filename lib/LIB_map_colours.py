"""
LIB_map_colours.py

Colour a map so that no two provinces sharing a border share a colour.

Any flat map can be done in four colours; :func:`colour_map` searches for a
way in the number it is given, and says so if there is none.  Provinces that
only meet at a corner (Nunavut and Saskatchewan) may share a colour if they
must, and are kept apart where that costs nothing.

Pure (no Qt).
"""

from itertools import combinations

#: A shared border shorter than this many corridor widths is a corner.
CORNER_WIDTHS = 3.0
#: Across a corner two provinces lie further apart than across a border.
CORNER_REACH = 1.5
#: Steps the search may take: plenty for a country, and a stop for a graph
#: that would run for ever.  The best colouring found by then is used.
MAX_STEPS = 200_000


def neighbours(shapes: dict, reach_m: float) -> tuple:
    """
    The pairs of ``shapes`` (name -> geometry) that share a border, and those
    that only meet at a corner: two sets of ``frozenset`` pairs.

    ``reach_m`` is how far apart two sides of one border lie: the width of the
    corridor carved between them.
    """
    borders, corners = set(), set()
    for a, b in combinations(shapes, 2):
        apart = shapes[a].distance(shapes[b])
        if apart > CORNER_REACH * reach_m:
            continue
        shared = 0.0 if apart > reach_m else shapes[b].boundary.intersection(
            shapes[a].buffer(reach_m)).length
        (borders if shared > CORNER_WIDTHS * reach_m else corners).add(
            frozenset((a, b)))
    return borders, corners


def colour_map(names, borders, corners=(), colours: int = 4) -> dict | None:
    """
    A colour (0 to ``colours`` - 1) for each of ``names``, or None if there is
    no way to do it.

    No pair in ``borders`` shares one.  As few pairs in ``corners`` as can be
    do, and the colours are used about equally.  The same map always comes
    out the same.
    """
    names = list(names)
    hard = {n: set() for n in names}
    soft = {n: set() for n in names}
    for pairs, links in ((borders, hard), (corners, soft)):
        for a, b in map(tuple, pairs):
            links[a].add(b)
            links[b].add(a)
    # The most hemmed in first, each next to one already coloured if possible.
    order, left = [], list(names)
    while left:
        pick = max(left, key=lambda n: (len(hard[n] & set(order)),
                                        len(hard[n]), -names.index(n)))
        order.append(pick)
        left.remove(pick)

    best = {"cost": None, "answer": None}
    chosen, used = {}, [0] * colours
    steps = 0

    def search(index, cost):
        nonlocal steps
        steps += 1
        if best["cost"] is not None and (cost >= best["cost"]
                                         or steps > MAX_STEPS):
            return
        if index == len(order):
            best.update(cost=cost, answer=dict(chosen))
            return
        name = order[index]
        taken = {chosen[n] for n in hard[name] if n in chosen}
        # One unused colour is as good as another: trying each would only
        # find the same map again.
        fresh = next((c for c in range(colours) if not used[c]), None)
        options = [c for c in range(colours) if c not in taken
                   and (used[c] or c == fresh)]
        clash = {c: sum(chosen.get(n) == c for n in soft[name])
                 for c in options}
        for c in sorted(options, key=lambda c: (clash[c], used[c], c)):
            chosen[name] = c
            used[c] += 1
            search(index + 1, cost + clash[c])
            used[c] -= 1
            del chosen[name]
            if best["cost"] == 0:
                return

    search(0, 0)
    return best["answer"]


__all__ = ["colour_map", "neighbours"]
