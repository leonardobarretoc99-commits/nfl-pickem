"""A4 radial Walsh scorer and A7 discrete upper envelope."""
from functools import lru_cache
from math import comb
import numpy as np
from .simulate import exhaustive_scores, resolve_search

DOG = 1
GOALS = ("weekly", "season", "total")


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


def surface(sc):
    """Weekly and season objectives. Sum radial cross-correlations on the Boolean cube."""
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
        return np.array([exhaustive_scores(sc, g) for g in GOALS[:2]])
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
    return scores


def pareto(values):
    """Retain equal-coordinate ties. Hull keeps collinear supported points."""
    a = np.asarray(values)
    order = np.lexsort((-a[:, 1], -a[:, 0]))
    front = []
    best = -np.inf
    for i in order:
        if a[i, 1] > best or (front and np.array_equal(a[i], a[front[-1]])):
            best = a[i, 1]
            front.append(int(i))
    front.reverse()
    hull = []
    for i in front:
        if hull and np.array_equal(a[i], a[hull[-1]]):
            continue
        while len(hull) > 1:
            dx, dy = a[hull[-1]] - a[hull[-2]]
            ex, ey = a[i] - a[hull[-1]]
            if dx * ey <= dy * ex:
                break
            hull.pop()
        hull.append(i)
    return front, hull
