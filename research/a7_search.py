"""A7 common paths, objective shortlists and discrete trade-off sets."""
from tempfile import TemporaryDirectory
from time import perf_counter as clock

import numpy as np
from pickem.simulate import PROBABILITIES
from .a4_engine import exhaustive, GOALS
from .a5 import hits
from .a56 import current, scenarios, rss, save
from .a6 import future
from .a7_design import CACHE, read, setup, historical


def draw(c, n, key, law="F0"):
    if law not in ("F0", "F1", "F5"):
        raise ValueError("This study uses fixed skill inputs")
    y, p = current(c, n, key, c.model)
    weekly = np.zeros((n, len(c.order)), dtype="i2")
    weekly[:, 1:] = (p == y[:, :, None]).sum(1, dtype="i2")
    del p
    tail, later = future(c, n, key, (law,))[law]
    return y, weekly, weekly + tail, later


def world(c, bank, r):
    y, w, s, l = bank
    return scenarios(c, y, w + np.asarray(r["w"], dtype="i2"), s + np.asarray(r["s"], dtype="i2"), l)


def packed(sc, goals):
    """Bounded direct means for *all* masks in small frontier states."""
    n, k = sc.outcomes.shape
    tables = [sc.objective_table(g) for g in goals]
    out = np.empty((1 << k, len(goals)))
    for j in range(0, len(out), 64):
        ids = np.arange(j, min(j + 64, len(out)))
        ix = (np.arange(n), hits(sc.outcomes, ids))
        for i, t in enumerate(tables):
            out[ids, i] = t[ix].mean(1)
    return out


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


def discover(sc, front=False):
    pools = {g: list(v) for g, v in exhaustive(sc).items()}
    result = dict(pools=pools)
    if front:
        a = packed(sc, (*GOALS[:2], *PROBABILITIES))
        for j, g in enumerate(PROBABILITIES, 2):
            pools[g] = np.argsort(-a[:, j], kind="stable")[:10].tolist()
        f, h = pareto(a[:, :2])
        near = set()
        for weight in (0.1, 0.5, 1, 2, 10):
            scores = (a[:, 0] * weight + a[:, 1]) / (1 + weight)
            near.update(int(i) for i in np.argsort(-scores)[:20] if scores.max() - scores[i] <= 5)
        result.update(discovery=a[:, :2].tolist(), front=f, hull=h, near=sorted(near - set(f)))
    result["ids"] = sorted(set().union(*pools.values(), result.get("front", []), result.get("near", [])))
    return result


def validation(sc, fit):
    goals = list(fit["pools"])
    out = np.empty((len(fit["ids"]), len(goals)))
    for i in range(0, len(out), 32):
        ix = np.arange(len(sc.outcomes)), hits(sc.outcomes, fit["ids"][i : i + 32])
        for j, g in enumerate(goals):
            out[i : i + 32, j] = sc.objective_table(g)[ix].mean(1)
    return out


def choose(fit, v):
    ids = fit["ids"]
    fit["validation"] = v.tolist()
    fit["selected"] = {
        g: min(pool, key=lambda i: (-v[ids.index(i), j], i))
        for j, (g, pool) in enumerate(fit["pools"].items())
    }
    if "front" in fit:
        f, h = pareto(v[:, :2])
        fit["efficient"] = [ids[i] for i in f]
        fit["supported"] = [ids[i] for i in h]
        fit["breaks"] = [float((v[i, 1] - v[j, 1]) / (v[j, 0] - v[i, 0])) for i, j in zip(h, h[1:])]
    return fit


def pilot():
    d = read("input-17")
    c = setup(d)
    r = historical(d, c, False)[0]
    start = clock()
    sc = world(c, draw(c, 20000, [707, 0, 0]), r)
    gen = clock()
    fit = discover(sc)
    search = clock()
    v = validation(world(c, draw(c, 10000, [707, 0, 1]), r), fit)
    valid = clock()
    from .a4_pilot import released

    with TemporaryDirectory() as tmp:
        ref = released(tmp)
        goals = (*GOALS, *PROBABILITIES)
        small = world(c, draw(c, 2000, [707, 0, 2]), r)
        values = packed(small, goals)
        for j, g in enumerate(goals):
            scores = ref.__globals__["exhaustive_scores"](small, g)
            np.testing.assert_allclose(scores, values[:, j], atol=1e-9, rtol=0)
        for g in GOALS:
            order, _ = ref(sc, g, 10)
            np.testing.assert_allclose(list(exhaustive(sc)[g].items()), order, atol=1e-8, rtol=0)
    start_io = clock()
    save(CACHE / "pilot-fit.json", choose(fit, v))
    stats = dict(
        generation=gen - start,
        walsh=search - gen,
        validation10k=valid - search,
        checkpoint=clock() - start_io,
        peak=rss(),
        seconds=clock() - start,
    )
    save(CACHE / "pilot.json", stats)
    print(stats)


if __name__ == "__main__":
    pilot()
