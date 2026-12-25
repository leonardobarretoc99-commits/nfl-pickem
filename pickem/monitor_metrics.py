"""Matched conditional selection scores and submission-aware game totals."""
from collections import defaultdict
from math import log, sqrt
from statistics import fmean

import numpy as np

from .evaluate import block_bootstrap
from .monitoring import MODELS, CHALLENGER
from .opponent_evaluation import binary, independent_count, log_loss


def group(rows, key):
    result = defaultdict(list)
    for r in rows:
        result[key(r)].append(r)
    return result


def ratio(a, b):
    return a / b if b and a is not None else None


def mean(values):
    values = [x for x in values if x is not None]
    return fmean(values) if values else None


def improvement(value, reference, loss=False):
    if value is None or reference is None:
        return None
    if loss:
        return 1 - value / reference if reference else None
    return value - reference


def confusion(rows, model=CHALLENGER, home=False):
    matrix = [[0, 0], [0, 0]]
    for r in rows:
        if not r.actual or (home and not r.home):
            continue
        pred = int(r.probabilities[model] >= 0.5)
        y = r.y
        if home:
            pred, y = r.orient(pred), r.orient(y)
        matrix[1 - pred][1 - y] += 1
    classes = []
    for i in range(2):
        hits, predicted = matrix[i][i], sum(matrix[i])
        actual = hits + matrix[1 - i][i]
        classes.append(
            (
                actual,
                predicted,
                ratio(hits, predicted),
                ratio(hits, actual),
                ratio(2 * hits, predicted + actual),
            )
        )
    balanced = mean(c[3] for c in classes) if all(c[0] for c in classes) else None
    return matrix, classes, balanced


def score(rows, model=CHALLENGER):
    rows = [r for r in rows if r.actual and r.probabilities.get(model) is not None]
    ps = [r.probabilities[model] for r in rows]
    result = binary(ps, [r.y for r in rows])
    confident = [(p >= 0.5) == r.y for p, r in zip(ps, rows) if max(p, 1 - p) >= 0.7]
    result.update(high_n=len(confident), high=mean(confident))
    for home, labels in ((False, ("Favorite", "Underdog")), (True, ("Home", "Away"))):
        matrix, classes, balanced = confusion(rows, model, home)
        result["home_balanced" if home else "balanced"] = balanced
        for label, stats in zip(labels, classes):
            result[label] = stats
    return result


def distribution(rows):
    games = []
    for _, block in group(rows, lambda r: (r.week, r.key)).items():
        if not all(
            r.matched and r.submission is not None and r.status in ("blank", "revealed") for r in block
        ):
            continue
        n = sum(r.actual is not None for r in block)
        count = sum(r.y or 0 for r in block)
        denom = sum(r.submission for r in block)
        game = dict(row=block[0], n=n, actual=ratio(count, n))
        for m in MODELS:
            probs = [r.probabilities[m] * r.submission for r in block]
            predicted = ratio(sum(probs), denom)
            err = improvement(predicted, game["actual"])
            pmf = independent_count(probs)
            lo, hi = np.searchsorted(np.cumsum(pmf), (0.05, 0.95))
            game[m] = dict(
                predicted=predicted,
                signed=err,
                mae=abs(err) if err is not None else None,
                equivalent=abs(err) * n if err is not None else None,
                count_loss=-log(max(1e-12, pmf[count])),
                interval=int(lo <= count <= hi),
            )
        games.append(game)
    return games


def aggregate(games, m):
    summary = {
        k: mean(g[m][k] for g in games) for k in ("mae", "signed", "equivalent", "count_loss", "interval")
    }
    mse = mean(g[m]["mae"] ** 2 for g in games if g[m]["mae"] is not None)
    summary["rmse"] = sqrt(mse) if mse is not None else None
    return summary


def uncertainty(rows, benchmark):
    """Paired gain in accuracy and reduction in losses. Preserve games within two-week blocks."""
    blocks = list(group(range(len(rows)), lambda i: (rows[i].week - 1) // 2).values())
    if len(blocks) < 4:
        return None
    y = np.array([r.y for r in rows])
    p = np.array([r.p for r in rows])
    b = np.array([r.probabilities[benchmark] for r in rows])
    delta = np.column_stack(
        (
            ((p >= 0.5) == y).astype(float) - ((b >= 0.5) == y),
            (b - y) ** 2 - (p - y) ** 2,
            log_loss(b, y) - log_loss(p, y),
        )
    )
    return block_bootstrap(delta, blocks)


def team_rows(history, rows, pids):
    from .monitoring import NEUTRAL

    totals = defaultdict(lambda: [0, 0])
    for (pid, team), (hits, n) in history.teams.items():
        if pid in pids and n:
            totals[team][0] += hits
            totals[team][1] += n
    controls = defaultdict(list)
    for r in rows:
        p = r.probabilities.get(NEUTRAL)
        if p is not None:
            controls[r.favorite].append((p, r.y))
            controls[r.dog].append((1 - p, 1 - r.y))
    result = []
    for team, (hits, n) in sorted(totals.items()):
        pairs = controls[team]
        expected = sum(p for p, _ in pairs) if pairs else None
        observed = sum(y for _, y in pairs) if pairs else None
        residual = observed - expected if pairs else None
        result.append(
            dict(
                team=team,
                n=n,
                hits=hits,
                rate=hits / n,
                matched=len(pairs),
                expected=expected,
                observed=observed,
                residual=residual,
                shrunk=residual / (len(pairs) + 24) if pairs else None,
            )
        )
    return result


SPREAD = ("0–3", "3.5–6.5", "7–10", "10.5+")
HOME = (
    "< −10",
    "−10 to −7",
    "−6.5 to −3.5",
    "−3 to −0.5",
    "0",
    "+0.5 to +3",
    "+3.5 to +6.5",
    "+7 to +10",
    "> +10",
)
BANDS = tuple(f"{i}–{i+10}%" for i in range(0, 100, 10))


def spread_bin(x):
    if x is not None:
        return sum(abs(x) > cut for cut in (3, 6.5, 10))


def home_bin(x):
    if x is not None:
        return 4 if x == 0 else 4 + (1 if x > 0 else -1) * (1 + spread_bin(x))


def band(p):
    if p is not None:
        return min(int(round(p * 10, 12)), 9)


def segments(r):
    yield "Spread magnitude", spread_bin(r.spread)
    national = r.probabilities["national"]
    yield "Majority strength", band(max(national, 1 - national)) - 5
    rank, gap = r.features.get("rank"), r.features.get("relative")
    if rank:
        yield "Rank at cutoff", sum(rank > x for x in (5, 15, 30, 48))
    if gap is not None:
        yield "Points vs operator", int(gap >= 0) + int(gap > 0)
    pilot = r.evidence.get("pilot", {}).get("season")
    if pilot is not None:
        yield "Pre-lock season pilot", int(r.pid in pilot)
    threshold = r.evidence.get("market_threshold")
    if threshold is not None and r.home_spread is not None:
        delta = -threshold - r.home_spread
        yield "Home line discrepancy", int(delta >= 0) + int(delta > 0)
        yield "Absolute discrepancy", int(abs(delta) >= 1) + int(abs(delta) >= 3)
        yield "Market and Yahoo favorite", (
            2 if not threshold or not r.home_spread else int(threshold * r.home_spread < 0)
        )
    cover = r.evidence.get("cover")
    if cover and sum(cover[:2]):
        fair = cover[0] / sum(cover[:2])
        imbalance = abs(fair - 0.5)
        yield "Cover edge", int(imbalance >= 0.03) + int(imbalance >= 0.06)
        if fair != 0.5 and national != 0.5:
            yield "National and ATS side", int((fair > 0.5) == (national > 0.5))


SEGMENTS = {
    "Spread magnitude": SPREAD,
    "Majority strength": BANDS[5:],
    "Rank at cutoff": ("Top 5", "6–15", "16–30", "31–48", "49+"),
    "Points vs operator": ("Behind", "Tied", "Ahead"),
    "Pre-lock season pilot": ("Below 5%", "At least 5%"),
    "Home line discrepancy": ("Market lower", "Equal", "Market higher"),
    "Absolute discrepancy": ("<1", "1 to <3", "3+"),
    "Market and Yahoo favorite": ("Disagree", "Agree", "Pick’em"),
    "Cover edge": ("<3 pp", "3 to <6 pp", "6+ pp"),
    "National and ATS side": ("Disagree", "Agree"),
}
