"""Future law sensitivity. Same current game draws in every environment."""
import numpy as np
from pickem.simulate import tie_range
from pickem.opponent_relevance import payout
from .a56 import (
    load,
    seed,
    current,
    scenarios,
    clock,
    rss,
    CACHE,
    cached,
    read,
    save,
    parallel,
    GOALS,
    measure,
    moments,
    finish,
)
from .a4_engine import exhaustive

WORLDS = ("F0", "F1", "F2", "F3", "F4", "F5", "F6")
REPS = 2


def skills(c, n, rng, world):
    a, b = c.wins, c.made
    p = c.field.accuracy.copy()
    if world == "F1":
        p[:] = 0.5
    elif world == "F2":
        p = (a + 180) / (b + 360)
    elif world == "F3":
        p = rng.beta(a + 45, b - a + 45, size=(n, len(a)))
    elif world == "F4":
        p[c.own] += 0.02
    return p[..., c.order].clip(0.4, 0.65)


def loading(c, w, count, world):
    if world == "F5":
        return 0.57
    if world == "F6":
        if w > c.league.regular_weeks:
            return 0.55
        return 0.30 if count < 16 else 0.42
    return 0.38


def future(c, n, key, worlds=WORLDS):
    """Marginalize the follow/private draw conditional on the shared signal being correct."""
    rng = np.random.default_rng(key + [2])
    skill = {m: skills(c, n, np.random.default_rng(key + [3]), m) for m in worlds}
    sub = c.field.submitted[c.order].copy()
    sub[0] = 1
    total = {m: np.zeros((n, len(sub)), dtype="i2") for m in worlds}
    later = {m: np.zeros(n) for m in worlds}
    for w, count in c.future:
        weekly = {m: np.zeros_like(total[m]) for m in worlds}
        q = {m: loading(c, w, count, m) for m in worlds}
        for _ in range(count):
            outcome = rng.integers(2, size=(n, 1))
            push = rng.random((n, 1)) < 0.025
            signal = np.where(rng.random((n, 1)) < 0.55, outcome, 1 - outcome)
            correct = (signal == outcome) - 0.55
            u = rng.random((n, len(sub)))
            u[push[:, 0]] = 2
            for m in worlds:
                weekly[m] += u < (skill[m] + q[m] * correct) * sub
        for m in worlds:
            total[m] += weekly[m]
            if w <= c.league.regular_weeks:
                later[m] += payout(*tie_range(weekly[m], 0), c.league.weekly)
    return {m: (total[m], later[m]) for m in worlds}


def draw(c, n, key, worlds=WORLDS, model="M1"):
    y, p = current(c, n, key, model)
    weekly = np.broadcast_to(c.base, (n, len(c.order))).copy()
    weekly[:, 1:] += (p == y[:, :, None]).sum(axis=1, dtype="i2")
    del p
    for name, (scores, later) in future(c, n, key, worlds).items():
        season = weekly + c.before + scores
        yield name, scenarios(c, y, weekly, season, later), season


def pilot():
    from .a5_exact import examples
    from .a4_pilot import released
    from tempfile import TemporaryDirectory

    CACHE.mkdir(mode=0o700, exist_ok=True)
    ex = examples()
    print(ex, flush=True)
    assert all(d["result"]["S2"][0] >= d["result"]["S0"][0] - 1e-12 for d in ex)
    assert np.isclose(ex[1]["result"]["S1"][0], 0.79) and np.isclose(ex[2]["result"]["S2"][0], 0.74)
    c = load(4)
    t = clock()
    rows = list(draw(c, 2000, seed(c.id, "pilot")))
    generation = clock() - t
    s = rows[0][1]
    start = clock()
    fast = exhaustive(s)
    scoring = clock() - start
    with TemporaryDirectory() as path:
        fn = released(path)
        for goal in GOALS:
            order, count = fn(s, goal, 10)
            assert count == 1 << len(c.games)
            np.testing.assert_allclose(list(fast[goal].items()), order, rtol=1e-10)
    data = dict(seconds=generation, scoring=scoring, peak=rss(), exact=ex)
    save(CACHE / "pilot.json", data)
    print(data, flush=True)


def fit(c, rep, worlds=WORLDS, model="M1"):
    start = clock()
    pools = {w: exhaustive(sc) for w, sc, _ in draw(c, 20000, seed(c.id, "search", rep), worlds, model)}
    search = clock() - start
    masks = {g: sorted({m for p in pools.values() for m in p[g]}) for g in GOALS}
    scores = {w: {g: np.zeros(len(masks[g])) for g in GOALS} for w in worlds}
    for block in range(5):
        for w, sc, _ in draw(c, 10000, seed(c.id, "validation", rep, block), worlds, model):
            for g, ids in masks.items():
                table = sc.objective_table(g)
                keys = np.arange(len(sc.outcomes))
                scores[w][g] += np.array([table[keys, sc.hits(m)].mean() for m in ids]) / 5
    selected = {}
    for g, ids in masks.items():
        selected[g] = {}
        for w in worlds:
            best = min(pools[w][g], key=lambda m: (-scores[w][g][ids.index(m)], m))
            selected[g][w] = best
        selected[g]["Mean"] = ids[np.mean([scores[w][g] for w in worlds], axis=0).argmax()]
    return dict(
        selected=selected,
        pools=pools,
        masks=masks,
        validation={w: {g: v.tolist() for g, v in row.items()} for w, row in scores.items()},
        search=search,
        seconds=clock() - start,
        peak=rss(),
    )


def removal(season, hits, awards):
    own = season[:, :1] + hits[:, None]
    above = season[:, 1:] > own
    tied = season[:, 1:] == own
    lo = 1 + above.sum(axis=1, keepdims=True)
    hi = lo + tied.sum(axis=1, keepdims=True)
    return (payout(lo - above, hi - above - tied, awards) - payout(lo, hi, awards) > 1e-9).mean(axis=0)


def evaluate(c, fits, worlds=WORLDS, model="M1"):
    start = clock()
    rows = {}
    ids = sorted({m for r in fits for by in r["selected"].values() for m in by.values()})
    names = list(fits[0]["selected"]["total"])
    for block in range(10):
        for w, sc, season in draw(c, 10000, seed(c.id, "final", block=block), worlds, model):
            row = rows.setdefault(w, dict(relevance=0))
            hits = np.array([sc.hits(m) for m in ids])
            values = measure(sc, hits).transpose(1, 0, 2)
            row["relevance"] += (
                removal(season, hits[ids.index(fits[0]["selected"]["total"]["F0"])], c.league.final) / 10
            )
            for g in GOALS:
                ix = [[ids.index(r["selected"][g][name]) for r in fits] for name in names]
                # Average across optimization seeds within each path to preserve pairing.
                v = values[:, ix, :]
                a, b = moments(v.mean(axis=2))
                dest = row.setdefault(g, [0, 0, 0])
                dest[0] += a
                dest[1] += b
                dest[2] += v.mean(axis=0) / 10
    for w, row in rows.items():
        row["relevance"] = row["relevance"].tolist()
        for g in GOALS:
            a, b, byrep = row[g]
            row[g] = dict(**finish(names, a, b, 100000), byrep=byrep.tolist())
    return dict(worlds=rows, seconds=clock() - start, peak=rss())


def run(i):
    from .a4 import metadata

    start = clock()
    c = load(i)
    folder = CACHE / str(i)
    folder.mkdir(exist_ok=True, mode=0o700)
    data = {}
    for model, worlds in [("M1", WORLDS)] + ([("M2", ("F0", "F1", "F3"))] if i in (4, 17) else []):
        fits = []
        for r in range(REPS):
            fits.append(cached(folder / f"{model}-fit{r}.json", lambda: fit(c, r, worlds, model)))
            print(i, model, r, round(fits[-1]["seconds"], 1), rss(), flush=True)
        ev = cached(folder / f"{model}-eval.json", lambda: evaluate(c, fits, worlds, model))
        data[model] = dict(
            choices=[f["selected"] for f in fits], fit_seconds=[f["seconds"] for f in fits], **ev
        )
    if i < 1000:
        meta = dict(
            **metadata(c),
            observed=c.observed,
            keys=[g.key for g in c.games],
            schedule_at=c.view.schedule["observed_at"],
        )
    else:
        meta = dict(id=i, week=c.view.week)
    save(
        folder / "a6.json",
        dict(
            **meta,
            periods=c.future,
            locks=[t.isoformat() for t in c.times],
            wall=clock() - start,
            results=data,
            peak=rss(),
        ),
    )
    print(i, "final", round(clock() - start, 1), rss(), flush=True)


def main():
    import sys

    if "--pilot" in sys.argv:
        pilot()
        return
    from .a56 import inputs, inventory

    start = clock()
    with inputs("default") as (_, s, _):
        rows, excluded = inventory(s)
    ids = sorted(rows) + [1000, 1002, 1003, 1005]
    parallel(run, ids)
    save(
        CACHE / "index.json",
        dict(ids=ids, excluded=excluded, pilot=read("pilot.json"), seconds=clock() - start),
    )


if __name__ == "__main__":
    main()
