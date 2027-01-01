"""Discrete score forecasts downstream of the immutable ATS decision."""
import numpy as np

BANDWIDTH = (5.0, 3.0)
MIN_ESS = 400


def exposure(league, week, own, capture, hits, objective, bank=None):
    """Price the range of awards reachable within each unresolved rank block."""
    weekly = capture["weekly"].copy()
    weekly[:, own] += hits

    def span(scores, awards, secondary=False):
        equal = scores == scores[:, [own]]
        ahead = scores > scores[:, [own]]
        if secondary:
            ahead |= equal & (weekly > weekly[:, [own]])
            equal &= weekly == weekly[:, [own]]
        first = ahead.sum(axis=1)
        last = first + equal.sum(axis=1) - 1
        cash = np.zeros(scores.shape[1])
        cash[: len(awards)] = awards
        return cash[first] - cash[last], first, last

    w = span(weekly, league.payout(week))
    final = week == league.periods
    if final:
        season = capture["season"].copy()
        season[:, own] += hits
        s = span(season, league.final, True)
    else:
        s = (np.zeros(len(hits)),) * 3
    weight = w[0] + s[0]
    if objective.startswith("weighted:"):
        weight = float(objective.split(":")[1]) * w[0] + s[0]
    elif objective == "accuracy":
        weight = np.zeros(len(hits))
    elif objective.startswith(("weekly", "season")):
        block, awards = (w, league.payout(week)) if objective.startswith("weekly") else (s, league.final)
        weight = block[0]
        if "-" in objective:
            boundary = 1 if objective.endswith("first") else sum(x > 0 for x in awards)
            weight = ((block[1] < boundary) & (block[2] >= boundary)).astype(float)
    if bank is not None:
        bank.tie_weights = weight
        bank.tie_outcomes = capture["outcomes"]
    mass = weight.sum()
    return dict(
        weekly=float((w[0] > 0).mean()),
        season=float((s[0] > 0).mean()) if final else None,
        n=int(np.count_nonzero(weight)),
        draws=len(hits),
        objective=objective,
        ess=float(mass ** 2 / np.sum(weight ** 2)) if mass else 0.0,
        exposure=float((w[0] + s[0]).mean()),
        weight=float(weight.mean()),
        shares={
            k: (np.bincount(y, weights=weight, minlength=3) / mass).tolist()
            for k, y in capture["outcomes"].items()
        }
        if mass
        else {},
    )


def mix(base, strata, target):
    sums = np.bincount(strata, weights=base, minlength=3)
    target = np.asarray(target, float)
    if np.any((sums <= 0) & (target > 0)) or np.any(target < 0) or abs(target.sum() - 1) > 1e-9:
        raise ValueError("Unsupported ATS probabilities")
    return base * np.divide(target, sums, out=np.zeros(3), where=sums > 0)[strata]


def distribution(history, line, total, over, yahoo, ats, bandwidth=BANDWIDTH):
    """History rows are home points, away points, home threshold and total."""
    x = np.asarray(history, float)
    if len(x) < 100 or not np.isfinite(x).all() or (x[:, :2] < 0).any() or (x[:, :2] % 1).any():
        raise ValueError("Insufficient complete history")
    h, a = x[:, :2].astype(int).T
    strata = np.where(h - a > yahoo, 0, np.where(h - a < yahoo, 1, 2))
    distance = ((x[:, 2:] - [line, total]) / bandwidth) ** 2
    kernel = np.exp(-0.5 * distance.sum(axis=1))
    # Within each ATS stratum tilt only the over/under buckets. Push has zero moment.
    bucket = np.sign(h + a - total).astype(int) + 1
    joint = np.bincount(3 * strata + bucket, weights=kernel, minlength=9).reshape(3, 3)
    moment = np.array([-over, 0.0, 1 - over])
    lo, hi = -40.0, 40.0
    for _ in range(42):
        mid = (lo + hi) / 2
        factor = np.exp(mid * moment)
        tilted = joint * factor
        residual = np.asarray(ats) @ ((tilted @ moment) / np.maximum(tilted.sum(axis=1), 1e-200))
        if residual > 0:
            hi = mid
        else:
            lo = mid
    p = mix(kernel * factor[bucket], strata, ats)
    settled = p[bucket != 1].sum()
    if not settled or abs(p[bucket == 2].sum() / settled - over) > 1e-8:
        raise ValueError("Incompatible totals support")
    return h, a, strata, p


def medians(x, p):
    cdf = np.cumsum(np.bincount(x, weights=p))
    return np.searchsorted(cdf, [0.5 - 1e-12, 0.5 + 1e-12]).tolist()


def optimum(h, a, p):
    low, high = medians(h + a, p)
    left, right = medians(h, p)

    def loss(pair):
        u, v = pair
        return round(float(p @ abs(h - u)), 11), round(float(p @ abs(a - v)), 11), pair

    return min(
        ((u, t - u) for t in range(low, high + 1) for u in range(min(t, left), min(t, right) + 1)), key=loss
    )


def baseline(line, total):
    t = round(total)
    u = max(0, min(t, round((total + line) / 2)))
    return u, t - u


def forecast(history, line, total, over, yahoo, ats, pick, shares=None, ess=0, charts=True):
    """All probabilities are in home/away/push order. Pick is 0 for home."""
    h, a, strata, p = distribution(history, line, total, over, yahoo, ats)
    models = dict(B1=p, B2=mix(p, strata, np.eye(3)[pick]))
    if shares is not None and ess >= MIN_ESS:
        models["B3"] = mix(p, strata, shares)
    use = "B3" if "B3" in models else "B1"
    evaluation = models[use]
    scores = dict(B0=baseline(line, total))
    stats, plots = {}, {}
    t = h + a
    width = int(max(h.max(), a.max())) + 1
    for name, q in models.items():
        u, v = scores[name] = optimum(h, a, q)
        stats[name] = [
            float(q @ t),
            u + v,
            float(q @ h),
            float(q @ a),
            float(q @ (h - a)),
            float(q[strata == pick].sum()),
        ]
        if charts:
            grid = np.bincount(h * width + a, weights=q)
            plots[name] = [[int(i // width), int(i % width), float(grid[i])] for i in np.flatnonzero(grid)]
    u, v = scores[use]
    errors = abs(t - u - v)
    return dict(
        use=use,
        scores=scores,
        stats=stats,
        plots=plots,
        reason="Objective-weighted ties" if use == "B3" else "Fallback · insufficient eligible tie draws",
        mae={k: float(evaluation @ abs(t - sum(pair))) for k, pair in scores.items()},
        within=[float(evaluation[errors <= d].sum()) for d in (0, 1, 3, 7)],
        grade="push" if u - v == yahoo else "cover" if (u - v > yahoo) == (pick == 0) else "loss",
    )
