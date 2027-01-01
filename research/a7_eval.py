"""Held-out paired A7 comparisons and position diagnostics."""
from time import perf_counter as clock
import numpy as np
from pickem.opponent_relevance import payout
from .a5 import hits
from .a56 import finish, moments, rss
from .a7_design import describe, read
from .a7_search import draw, world

METRICS = ["W", "S", "T", "W1", "S1", "W2", "S2", "Wpaid", "Spaid", "Wpositive", "Spositive"]


def relevance(x, a, awards):
    if not any(awards):
        return np.zeros(x.shape[1] - 1)
    diff = x[:, 1:] - (x[:, 0] + a)[:, None]
    up, tie = diff > 0, diff == 0
    lo = 1 + up.sum(1)[:, None]
    hi = lo + tie.sum(1)[:, None]
    return (payout(lo - up, hi - up - tie, awards) > payout(lo, hi, awards) + 1e-9).mean(0)


def diagnostics(c, r, bank, masks):
    y, w, s, _ = bank
    a = hits(y, [c.refs["cover"]])[0]
    group = np.zeros(len(c.others), bool)
    for k, x, left, awards in [
        ("w", w, c.k, c.league.payout(c.view.week)),
        ("s", s, c.horizon, c.league.final),
    ]:
        pos = describe(r[k], left, awards)
        prob = relevance(x + r[k], a, awards)
        rivals = prob >= 0.025
        group |= rivals
        pos.update(
            relevance=prob.tolist(),
            relevant=int(rivals.sum()),
            top5=float(np.sort(prob)[-5:].sum() / prob.sum()) if prob.sum() else None,
        )
        r[k + "pos"] = pos
    nearby = np.zeros_like(group)
    leaders = []
    for k in ("w", "s"):
        v = np.array(r[k][1:])
        leaders.append(v == v.max())
        nearby |= abs(v - r[k][0]) <= 2
    sub = c.field.submitted[1:]
    output = {}
    for m in masks:
        dog = ((m >> np.arange(c.k)) & 1).astype(bool)
        p = c.prices[np.arange(c.k), dog.astype(int)]
        q = np.where(dog, 1 - c.national, c.national)
        match = np.where(dog[:, None], 1 - c.fav, c.fav)
        league = np.average(match, axis=1, weights=sub)

        def agree(mask):
            return float((match[:, mask] * sub[mask]).mean()) if mask.any() else None

        output[str(m)] = dict(
            points=float(p.sum()),
            variance=float((p * (1 - p)).sum()),
            cover=float(p.mean()),
            public=float(q.mean()),
            league=float(league.mean()),
            low=int(sum(q < 0.3)),
            lowLeague=int(sum(league < 0.3)),
            dogs=int(dog.sum()),
            favorites=int(c.k - dog.sum()),
            Wmatch=agree(leaders[0]),
            Smatch=agree(leaders[1]),
            group=agree(group),
            near=agree(nearby),
        )
    r["style"] = output


def scores(sc, masks):
    ix = np.arange(len(sc.outcomes)), hits(sc.outcomes, masks)
    w, s = [sc.objective_table(g)[ix] for g in ("weekly", "season")]
    return np.stack(
        (
            w,
            s,
            w + s + sc.future_weekly,
            sc.weekly_first[ix],
            sc.season_first[ix],
            sc.weekly_second[ix],
            sc.season_second[ix],
            sc.paid_rank(None, "weekly")[ix],
            sc.paid_rank(None, "season")[ix],
            w > 0,
            s > 0,
        ),
        axis=-1,
    ).transpose(1, 0, 2)


def risk(r, bank, t):
    y, w, s, _ = bank
    h = hits(y, [t])[0].astype(int)
    for k, x in (("w", w), ("s", s)):
        j = int(np.argmax(r[k][1:])) + 1
        diff = h + x[:, 0] - x[:, j]
        freq = r.setdefault(k + "dist", {})
        keys, counts = np.unique(diff, return_counts=True)
        for a, b in zip(keys, counts):
            freq[str(a)] = freq.get(str(a), 0) + int(b)


def conditional(r, sc, t, ref):
    """Compare two fixed slates that differ at one game, conditional on its outcome."""
    if t == ref:
        return
    j = ((t ^ ref) & -(t ^ ref)).bit_length() - 1
    m = t & ~(1 << j)
    vals = scores(sc, [m, m | (1 << j)])[:, :, :3]
    for y in range(3):
        v = vals[sc.outcomes[:, j] == y]
        if len(v):
            diff = v[:, 0] - v[:, 1]
            sums = np.r_[len(v), v[:, 0].sum(0), v[:, 1].sum(0), (diff ** 2).sum(0)]
            row = r.setdefault("case", dict(index=j, favorite=m, outcomes={}))["outcomes"]
            row[str(y)] = (sums + row.get(str(y), 0)).tolist()


def evaluate(task, d, c, rows, law, key, trained):
    start = clock()
    family, setting, rep, subset = task
    source = {r["name"]: fit["selected"]["total"] for r, fit in zip(rows, trained["fits"])}
    base = read(f"fit-{family}-legacy-0")
    prior = dict(zip(base["labels"], base["fits"]))
    accum = []
    for r, fit in zip(rows, trained["fits"]):
        m = fit["selected"]
        r["picks"] = {**c.refs, **m, "baseline": prior[r["name"]]["selected"]["total"]}
        masks = sorted(
            set(source.values())
            | set(r["picks"].values())
            | set(fit.get("efficient", []))
            | ({x["selected"]["total"] for x in prior.values()} if rep else set())
        )
        r["masks"] = masks
        accum.append([0, 0])
    nblocks = 20 if rep else 10
    for block in range(nblocks):
        bank = draw(c, 10000, key + [3, block], law)
        for r, buf in zip(rows, accum):
            if block == 0:
                diagnostics(c, r, bank, r["masks"])
            sc = world(c, bank, r)
            v = scores(sc, r["masks"])
            a, b = moments(v)
            buf[0] += a
            buf[1] += b
            t = r["picks"]["total"]
            risk(r, bank, t)
            if family in ("H17", "H18", "grid2", "grid5", "final"):
                conditional(r, sc, t, next(iter(source.values())))
            del sc, v
        del bank
    for r, (a, b) in zip(rows, accum):
        r["eval"] = finish(r.pop("masks"), a, b, 10000 * nblocks)
    return dict(task=task, source=source, rows=rows, seconds=clock() - start, peak=rss())
