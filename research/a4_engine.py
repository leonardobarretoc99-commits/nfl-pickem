"""A4 only. Shared simulations, exact exhaustive scoring and count conditioning."""
from dataclasses import dataclass
from functools import lru_cache
from math import comb
import numpy as np

from pickem.simulate import Scenarios, rank_prob, simulate, resolve_search

GOALS = ("weekly", "season", "total")
UNKNOWN, BLANK, FAV, DOG = -2, -1, 0, 1


@dataclass
class Policy:
    favorite: np.ndarray  # game x opponent, conditional on submission
    submit: np.ndarray
    counts: tuple = ()  # (favorite, blank) or None for each game
    equal: bool = False


def condition(favorite, submit, counts, uniforms):
    """Independent categorical draws conditional on two totals. No roster labels."""
    f, b = counts
    n = len(favorite)
    if min(f, b, n - f - b) < 0:
        raise ValueError("Invalid counts")
    weights = np.column_stack((favorite * submit, (1 - favorite) * submit, 1 - submit))
    suffix = np.zeros((n + 1, f + 1, b + 1))
    suffix[n, 0, 0] = 1.0
    for i in reversed(range(n)):
        x, y, z = weights[i]
        suffix[i] = y * suffix[i + 1]
        suffix[i, 1:] += x * suffix[i + 1, :-1]
        suffix[i, :, 1:] += z * suffix[i + 1, :, :-1]
    if not suffix[0, f, b] > 0:
        raise ValueError("Count event has zero probability")
    left = np.full(len(uniforms), f)
    missing = np.full(len(uniforms), b)
    result = np.empty(uniforms.shape, dtype=np.int8)
    for i, (x, y, _) in enumerate(weights):
        u = uniforms[:, i] * suffix[i, left, missing]
        a = x * suffix[i + 1, left - 1, missing] * (left > 0)
        d = y * suffix[i + 1, left, missing]
        fav = u < a
        blank = (u >= a + d) & (missing > 0)
        result[:, i] = np.where(blank, BLANK, ~fav)
        left -= fav
        missing -= blank
    if left.any() or missing.any():
        raise ArithmeticError("Count mismatch")
    return result


def stream(case, stage, rep=0, block=0, component=0):
    return [
        404,
        case,
        ("pilot", "search", "validation", "final", "design").index(stage),
        rep,
        block,
        component,
    ]


def nfl(prices, events, equal):
    favorite, dog, push = prices.T
    if equal:
        favorite = dog = (1 - push) / 2
    return np.where(events < favorite, FAV, np.where(events < favorite + dog, DOG, 2)).astype("i1")


def ranks(scores, width):
    """Production lookup via a histogram of opponent score gaps. User is column zero."""
    n = len(scores)
    diff = (scores[:, 1:] - scores[:, :1]).clip(-1, width + 1)
    keys = diff + 1 + np.arange(n)[:, None] * (width + 3)
    freq = np.bincount(keys.ravel(), minlength=n * (width + 3)).reshape(n, -1)
    above = freq[:, ::-1].cumsum(axis=1)[:, ::-1]
    return 1 + above[:, 2:], 1 + above[:, 1:-1]


class Paths:
    """Production future simulator once per block, independent current random numbers."""

    def __init__(self, case, n, seed):
        self.case = case
        cap = {}
        tail = simulate(case.league, case.view, [], {}, case.field, case.future, n, seed + [0], capture=cap)
        order = [case.own, *case.others]
        self.scores = [cap[g][:, order].copy() for g in GOALS[:2]]
        self.tail = tail
        shape = (len(case.prices), n, len(case.others))
        rng = np.random.default_rng(seed + [1])
        events = rng.random((n, shape[0]))
        self.events = [nfl(case.prices, events, k) for k in (False, True)]
        self.u = rng.random(shape)
        self.v = rng.random(shape)

    def draw(self, policy):
        outcomes = self.events[policy.equal]
        n, width = outcomes.shape
        won = np.zeros((n, len(self.case.others)), dtype=np.int16)
        for j, event in enumerate(outcomes.T):
            p, s = policy.favorite[j], policy.submit[j]
            if policy.counts and policy.counts[j] is not None:
                picks = condition(p, s, policy.counts[j], self.u[j])
                won += picks == event[:, None]
            else:
                won += ((self.u[j] >= p) == event[:, None]) & (self.v[j] < s)
        limits = []
        for base in self.scores:
            scores = base.copy()
            scores[:, 1:] += won
            limits.extend(ranks(scores, width))
        a, b, c, d = limits
        t = self.tail
        return Scenarios(
            outcomes,
            t.invested,
            rank_prob(a, b, 1),
            rank_prob(a, b, 2),
            rank_prob(c, d, 1),
            rank_prob(c, d, 2),
            *limits,
            t.future_weekly,
            t.weekly_payout,
            t.season_payout
        )


@lru_cache(None)
def kernels(width):
    # Walsh transform of 1{distance == width - hits}, indexed by frequency weight.
    rows = []
    for k in range(width + 1):
        rows.append(
            [
                sum(
                    (-1) ** i * comb(k, i) * comb(width - k, r - i)
                    for i in range(max(0, r - width + k), min(k, r) + 1)
                )
                for r in reversed(range(width + 1))
            ]
        )
    return np.array(rows) / (1 << width), np.array([i.bit_count() for i in range(1 << width)])


def walsh(a):
    """Unnormalized transform along the last axis."""
    stride = 1
    while stride < a.shape[-1]:
        pairs = a.reshape(-1, 2, stride)
        x = pairs[:, 0].copy()
        pairs[:, 0] += pairs[:, 1]
        pairs[:, 1] *= -1
        pairs[:, 1] += x
        stride *= 2


def exhaustive(sc):
    """All three payout objectives. Sum radial cross-correlations on the Boolean cube."""
    n, w = sc.outcomes.shape
    resolve_search(w, n, "exhaustive")
    # A push never earns a hit. Split it into two artificial opposite outcomes
    # with payoffs g satisfying g(h) + g(h+1) = original(h) for either choice.
    bits = 1 << np.arange(w)
    masks = (sc.outcomes == DOG) @ bits
    pushes = (sc.outcomes == 2) @ bits
    tables = np.stack([sc.objective_table(g) for g in GOALS[:2]], axis=1)
    if np.sum(np.exp2((sc.outcomes == 2).sum(axis=1))) > 250000:
        # Pathological push rates. Keep the same memory bound as A3.
        from .a3 import rank

        return {g: dict(rank(sc, g, 10)["top"]) for g in GOALS}
    while pushes.any():
        ix = np.flatnonzero(pushes)
        bit = pushes[ix] & -pushes[ix]
        pushes[ix] -= bit
        g = tables[ix]
        g[:, :, 1:] = g[:, :, :-1]
        g[:, :, 0] = 0
        for h in range(2, w + 1):
            g[:, :, h] -= g[:, :, h - 1]
        tables[ix] = g
        tables = np.concatenate((tables, g))
        masks = np.concatenate((masks, masks[ix] | bit))
        pushes = np.concatenate((pushes, pushes[ix]))
    kernel, weights = kernels(w)
    data = np.zeros((2, w + 1, 1 << w))
    for i in range(2):
        for h in range(w + 1):
            data[i, h] = np.bincount(masks, weights=tables[:, i, h], minlength=1 << w)
    walsh(data)
    scores = np.einsum("ihm,mh->im", data, kernel[weights])
    walsh(scores)
    scores /= n
    total = scores.sum(axis=0) + sc.future_weekly.mean()
    return {
        goal: {int(m): float(v[m]) for m in np.argsort(-v.round(9), kind="stable")[:10]}
        for goal, v in zip(GOALS, (*scores, total))
    }
