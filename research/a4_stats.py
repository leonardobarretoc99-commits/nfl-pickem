"""Paired A4 treatment effects, with equal weight per decision."""
from math import sqrt
from statistics import mean, median
import numpy as np

from .a4_engine import GOALS
from .a4_design import MODELS

METRICS = (*GOALS, "weekly_first", "season_first", "weekly_paid", "season_paid", "points")
REFERENCES = ("highest cover", "national majority", "selective contrarian", "saved picks", "random")
CORE = (*MODELS, "O2", "O4", *REFERENCES)
THRESHOLDS = (1, 5, 10, 20, 50)


def contrast(case, goal, terms, world="O4", metric=None):
    """One contrast on a fixed case. Average over matched replications before computing MCSE."""
    data = case["worlds"][world]
    masks = data["masks"]
    picks = case["picks"][goal]
    k = GOALS.index(metric or goal)
    cov = np.asarray(data["cov"][k])
    weights = np.zeros((len(next(iter(picks.values()))), len(masks)))
    for name, coef in terms.items():
        for rep, m in enumerate(picks[name]):
            weights[rep, masks.index(m)] += coef
    vec = weights.mean(axis=0)
    reps = weights @ np.array(data["means"][k])
    se = sqrt(max(0, float(vec @ cov @ vec)))
    delta = float(reps.mean())
    return dict(
        delta=delta,
        se=se,
        lo=delta - 1.96 * se,
        hi=delta + 1.96 * se,
        seed_sd=float(reps.std(ddof=1)),
        reps=reps.tolist(),
    )


def diff(case, goal, a, b, world="O4", metric=None):
    return contrast(case, goal, {a: 1, b: -1} if a != b else {}, world, metric)


def pool(rows):
    d = [r["delta"] for r in rows]
    # Independent case RNG streams, regardless of overlap in the historical games.
    err = sqrt(sum(r["se"] ** 2 for r in rows)) / len(rows)
    mu = mean(d)
    return dict(
        mean=mu,
        median=median(d),
        lo=mu - 1.96 * err,
        hi=mu + 1.96 * err,
        min=min(d),
        max=max(d),
        seed_sd=mean(r["seed_sd"] for r in rows),
        wins=[sum(v > x for v in d) for x in THRESHOLDS],
        losses=[sum(v < -x for v in d) for x in THRESHOLDS],
        ruled_out=[sum(r["hi"] < x for r in rows) for x in THRESHOLDS],
        n=len(rows),
    )


def levels(case, g, m, world="O4"):
    row = case["worlds"][world]
    return np.array(row["means"])[:, [row["masks"].index(x) for x in case["picks"][g][m]]].mean(axis=1)


def flips(case, g, m, base="M2"):
    row = case["picks"][g]
    return [(a ^ b).bit_count() for a, b in zip(row[m], row[base])]


def average(names):
    return {m: 1 / len(names) for m in names}


def families():
    for percent in (0, 10, 25, 50, 75, 100):
        names = [f"reveal{percent}.{r}" for r in range(3)]
        yield str(percent) + "%", (["M2"] if not percent else ["O4"] if percent == 100 else names)
    for pct in (60, 75, 90):
        yield "signal " + str(pct), [f"signal{pct}.{r}" for r in range(3)]


def factorial(m):
    a, b, c, d = "equalN0", "N0", "equal" + m, m
    return {
        "market at N0": {b: 1, a: -1},
        "market at individual": {d: 1, c: -1},
        "individual at equal": {c: 1, a: -1},
        "individual at market": {d: 1, b: -1},
        "interaction": {d: 1, b: -1, c: -1, a: 1},
    }


def comparisons():
    for a, b in [
        ("M1", "N0"),
        ("M2", "N0"),
        ("M2", "M1"),
        ("M5", "M2"),
        ("Shift", "M1"),
        ("M2", "Shift"),
        ("O1", "N0"),
        ("M2", "O1"),
        ("O2", "M2"),
    ]:
        yield a, b
    for m in CORE:
        if m != "O4":
            yield "O4", m


def classification(delta):
    return (
        "negligible"
        if abs(delta) < 1
        else "marginal"
        if abs(delta) < 5
        else "interesting"
        if abs(delta) <= 20
        else "potentially material"
    )


def ci(d):
    return f'{d.get("mean",d.get("delta")):+.2f} [{d["lo"]:+.2f}, {d["hi"]:+.2f}]'


def effect(cases, g, a, b, world="O4", metric=None):
    return pool([diff(c, g, a, b, world, metric) for c in cases])
