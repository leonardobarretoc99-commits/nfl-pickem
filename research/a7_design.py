"""Score-only interventions. All arrays put the user first."""
import json
from types import SimpleNamespace as NS

import numpy as np
from pickem.domain import League
from pickem.opponents import sigmoid, logit
from .a56 import ROOT, counts

CACHE = ROOT / ".a7-v1"
# Regular examples use a hypothetical 16-game week. Playoff counts come from configuration.
SCHEDULE = {
    "early": (9, 16),
    "late": (17, 10),
    "grid5": (18, 5),
    "grid2": (18, 2),
    "three": (18, 3),
    "last": (18, 1),
    "wild": (19, 6),
    "pair": (21, 1),
    "tie": (18, 1),
    "semi": (21, 2),
    "final": (22, 1),
}


def read(name):
    return json.loads((CACHE / f"{name}.json").read_text())


def synthetic(d, name):
    week, k = SCHEDULE[name]
    regular = d["regular"]
    periods = [16] * regular + d["playoffs"]
    size = len(d["accuracy"])
    q = np.resize([0.78, 0.36, 0.65, 0.84, 0.44, 0.24, 0.62, 0.69, 0.51, 0.74], k)
    p = np.resize([0.505, 0.46, 0.52, 0.47, 0.51, 0.54, 0.48, 0.49, 0.5, 0.455], k)
    push = np.resize([0.02, 0, 0.025, 0, 0.03], k)
    offsets = np.linspace(-0.45, 0.45, size - 1)
    offsets[:4] = [0.58, 0.32, -0.65, -0.35]
    fav = sigmoid(logit(q[:, None]) + offsets)
    return dict(
        run=None,
        week=week,
        teams=[[f"F{j+1}", f"D{j+1}"] for j in range(k)],
        settled=periods[week - 1] - k,
        locked=0,
        pushes=0,
        prices=np.column_stack((p, 1 - p - push, push)).tolist(),
        national=q.tolist(),
        models={"M1": fav.tolist()},
        accuracy=np.resize([0.51, 0.52, 0.50, 0.49], size).tolist(),
        submitted=[0.99] * size,
        future=list(enumerate(periods[week:], week + 1)),
        **{key: d[key] for key in ("regular", "playoffs", "prizes", "final")},
    )


def setup(d, model="M1", stress=0):
    n = len(d["accuracy"])
    league = League(
        2030, 0, "study", 0, n, d["regular"], tuple(d["playoffs"]), 5, tuple(d["prizes"]), tuple(d["final"])
    )
    prices = np.array(d["prices"])
    prices[:, 0] += stress
    prices[:, 1] -= stress
    if prices.min() < 0 or not np.allclose(prices.sum(1), 1) or d["locked"]:
        raise ValueError("Invalid price or unresolved lock")
    f = np.array(d["models"][model])
    field = NS(submitted=np.array(d["submitted"]), accuracy=np.array(d["accuracy"]))
    k = len(prices)
    national = np.array(d["national"])
    cover = prices[:, 0] < prices[:, 1]
    bits = 1 << np.arange(k)
    refs = {
        "cover": int(cover @ bits),
        "public": int(np.where(national == 0.5, cover, national < 0.5) @ bits),
    }
    if d["run"] is not None:
        refs["archived"] = d["saved"]
    return NS(
        league=league,
        view=NS(week=d["week"]),
        order=list(range(n)),
        others=list(range(1, n)),
        own=0,
        wins=None,
        made=None,
        field=field,
        prices=prices,
        k=k,
        future=d["future"],
        models={model: f},
        fav=f,
        model=model,
        refs=refs,
        national=national,
        horizon=k + counts(league, d["week"], d["future"]),
    )


def state(d, name, weekly, season, kind="synthetic"):
    w, s = np.asarray(weekly), np.asarray(season)
    before = s - w
    if (
        w.shape != s.shape
        or len(w) != len(d["accuracy"])
        or not np.issubdtype(w.dtype, np.integer)
        or not np.issubdtype(s.dtype, np.integer)
        or min(w) < 0
        or max(w) > d["settled"]
        or min(before) < 0
        or max(before) > 16 * (d["week"] - 1)
    ):
        raise ValueError("Infeasible balance")
    if kind in ("historical", "modified") and not np.array_equal(w, d["weekly"]):
        raise ValueError("Archived grades are immutable")
    return dict(name=name, kind=kind, w=w.tolist(), s=s.tolist(), before=before.tolist())


def describe(x, left, prizes):
    v = np.asarray(x)
    g = v[0] - v[1:]
    ranks = sorted(g.tolist())
    paid = [j for j, p in enumerate(prizes, 1) if p > 0]
    cutoff = sorted(x, reverse=True)[len(paid) - 1] if paid else None
    return dict(
        points=x[0],
        rank=1 + int(sum(g < 0)),
        ahead=int(sum(g < 0)),
        ties=int(sum(g == 0)),
        gap=ranks[0],
        second=ranks[1],
        normalized=ranks[0] / left,
        near=[int(sum(abs(g) <= k)) for k in (1, 2, 3, 5)],
        cluster=int(sum(g <= ranks[0] + 2)),
        density=int(sum(abs(v[1:] - cutoff) <= 1)) if paid else None,
        catch=int(sum((g < 0) & (g >= -left))),
        threat=int(sum((g > 0) & (g <= left))),
        reachable=[j for j in paid if 1 + sum(g < -left) <= j <= 1 + sum(g <= left)],
        safe=bool(paid and sum(g <= left) < len(paid)),
        remaining=left,
    )


def historical(d, c, full):
    w, s = d["weekly"], d["season"]
    rows = [state(d, "actual", w, s, "historical")]
    if full:
        for gap in [
            8,
            1,
            0,
            -1,
            -2,
            -3,
            -5,
            -10,
            -(c.horizon // 2),
            -min(max(s[1:]) - w[0], c.horizon + 1),
        ]:
            rows.append(state(d, f"S{gap:+}", w, [max(s[1:]) + gap, *s[1:]], "modified"))
        if d["settled"]:
            for own in range(d["settled"] + 1):
                if own != w[0]:
                    rows.append(state(d, f"W{own-max(w[1:]):+}", [own, *w[1:]], s, "synthetic grades"))
    return rows


def controlled(d, c):
    w = d["weekly"]
    center = d["season"][0]
    n = len(w) - 1
    far = [-12 - j // 3 for j in range(n)]
    rows = []

    def add(name, head, order=None):
        offsets = head + far[: n - len(head)]
        season = np.full(n, center)
        season[np.arange(n) if order is None else order] += offsets
        rows.append(state(d, name, w, [center, *season], "modified"))

    for rank in [2, 3, 6, 11]:
        add(f"rank{rank}", [2] + [1] * (rank - 2))
    for gap in [1, 3, 6, 10]:
        add(f"gap{gap}", [gap])
    for name, tail in dict(
        cluster=[-1] * 6,
        spread=[-1, -3, -5, -7, -9, -11],
        ties=[0] * 6,
        tight=[2, 2, 1, 1, 0, 0],
        second=[14, 0, -1, -1, -2],
    ).items():
        add(name, [2, *tail] if name != "second" else tail)
    agree = np.where(c.national[:, None] >= 0.5, c.fav, 1 - c.fav).mean(axis=0)
    order = np.argsort(agree)
    for tag, ids in [("consensus", order[::-1]), ("contrary", order), ("mixed", np.roll(order, n // 2))]:
        add(tag, [2, 1, 0, -1, -2], ids)
    return rows


def invented(d, c, name):
    m = d["settled"]
    size = len(c.order)
    lead = max(0, m - 2)
    w = np.maximum(0, lead - 4 - np.arange(size) // 10)
    w[1:5] = [lead, max(0, lead - 1), max(0, lead - 2), max(0, lead - 2)]
    top = 7 * (d["week"] - 1)
    s = top - 9 - np.arange(size) // 3
    s[1:5] = [top - 2, top - 3, top, top - 2]
    grid = name.startswith("grid")
    wg = (
        [2, 0, -1, -3, -6]
        if grid
        else ([-1] if name == "tie" else [0] if not m else [0, -min(lead, c.k + 1)])
    )
    sg = (
        [3, 1, 0, -1, -4, -10, -c.horizon - 1]
        if grid
        else [c.horizon + 1 if c.horizon <= 3 else 4, 1, 0, -1, -2, -c.horizon, -c.horizon - 1]
    )
    rows = []
    for a in dict.fromkeys(wg):
        for b in dict.fromkeys(sg):
            w[0] = lead + a
            s[0] = top + b
            if s[0] >= w[0] and s[0] <= 16 * (d["week"] - 1) + w[0]:
                rows.append(state(d, f"{a:+}/{b:+}", w, s))
    if name == "tie":
        return rows
    # Contested second. Cap the lead at 30 on long schedules.
    w[0] = lead
    s[0] = top
    s[3] = top + min(c.horizon + 1, 30)
    s[1] = top
    rows.append(state(d, "second", w, s))
    return rows
