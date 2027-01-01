"""Small finite trees. One fixed rival, no pushes and one unit split on ties."""
from itertools import product
from functools import lru_cache


def solve(prob, deadlines, settled, gap=0):
    """Rival always takes side 0. gap is the user's initial score minus the rival's."""
    n = len(prob)
    worlds = list(product((0, 1), repeat=n))
    weights = []
    for outcomes in worlds:
        w = 1.0
        for y, p in zip(outcomes, prob):
            w *= p if y == 0 else 1 - p
        weights.append(w)
    stages = sorted(set(deadlines))

    def payoff(x, y):
        lead = gap + sum(int(a == v) - int(v == 0) for a, v in zip(x, y))
        return 0.5 if lead == 0 else float(lead > 0)

    @lru_cache(None)
    def visit(policy, k, prefix, ids):
        if k == len(stages):
            return sum(weights[j] * payoff(prefix, worlds[j]) for j in ids), ()
        d = stages[k]
        count = deadlines.count(d)

        def fixed(x):
            return sum(weights[j] * payoff(prefix + x, worlds[j]) for j in ids)

        if policy == "S2":
            actions = product((0, 1), repeat=count)
        else:
            x = max(product((0, 1), repeat=n - len(prefix)), key=fixed)
            if policy == "S0":
                return fixed(x), x[:count]
            actions = [x[:count]]
        groups = {}
        for j in ids:
            known = tuple(
                worlds[j][h] for h, t in enumerate(settled) if k + 1 < len(stages) and t <= stages[k + 1]
            )
            groups.setdefault(known, []).append(j)
        values = []
        for a in actions:
            value = sum(visit(policy, k + 1, prefix + a, tuple(group))[0] for group in groups.values())
            values.append((value, a))
        return max(values, key=lambda item: round(item[0], 12))

    return {s: visit(s, 0, (), tuple(range(len(worlds)))) for s in ("S0", "S1", "S2")}


def examples():
    setups = [
        ("single", [0.6], [0], [1], 0),
        ("rolling", [0.3, 0.4], [0, 2], [1, 3], 0),
        ("anticipation", [0.4, 0.3], [0, 2], [1, 3], 0),
        ("overlap", [0.3, 0.4], [0, 1], [2, 3], 0),
        ("simultaneous", [0.4, 0.6], [0, 0], [1, 2], -1),
        ("unreachable", [0.4, 0.6, 0.4], [0, 2, 4], [1, 3, 5], -4),
        ("three", [0.4, 0.6, 0.4], [0, 1, 3], [2, 2, 4], -1),
    ]
    return [
        dict(name=name, p=p, lock=d, settle=t, gap=g, result=solve(p, d, t, g))
        for name, p, d, t, g in setups
    ]
