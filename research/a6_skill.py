"""Chronological ATS diagnostics. Distinguish retrospective order and genuine pregame data."""
import json
import numpy as np
from .a56 import CACHE, save, records, historical_views, inputs, inventory


def eb_prior(a, n):
    # Method-of-moments symmetric beta-binomial around a conditional 50% rate.
    ok = n > 1
    if not ok.any():
        return 100000.0
    inv = 1 / n[ok]
    rho = np.mean(4 * (a[ok] / n[ok] - 0.5) ** 2 - inv) / np.mean(1 - inv)
    return float(np.clip(1 / max(0.00001, rho) - 1, 20, 100000))


def estimates(wins, n):
    return {
        label: ((wins + 0.5 * k) / (n + k)).clip(0.40, 0.65)
        for label, k in [("F0", 90), ("F2", 360), ("EB", eb_prior(wins, n))]
    } | {"F1": np.full(len(n), 0.5)}


def scores(y, p):
    return [float(np.mean((y - p) ** 2)), float(-np.log(np.where(y, p, 1 - p)).mean())]


def analyze():
    with inputs("default") as (profile, s, _):
        views = list(historical_views(s, profile.league.periods + 1))
        ids = sorted(set.intersection(*(set(v.people) for v in views)) - {profile.league.my_pick_set})
        prior = []
        results = []
        by_week = {}
        for r in inventory(s)[0].values():
            by_week.setdefault(r["week"], r)
        for v in views:
            if not prior:
                prior.append(v)
                continue
            r = by_week.get(v.week)
            prices = {}
            if r:
                t = r["decision_at"]
                train = list(historical_views(s, v.week, t, available_by=t))
                for key, raw in s.query(
                    "SELECT game_key,report_json FROM model_games WHERE run_id=?", (r["id"],)
                ):
                    prices[key] = json.loads(raw)
            else:
                train = prior
            wins, n = records(train, ids)
            est = estimates(wins, n)
            actual = []
            residuals = []
            blank = push = 0
            for g in v.games:
                if g.status == "push":
                    push += 1
                    continue
                if g.status != "graded":
                    continue
                for j, pid in enumerate(ids):
                    cell = g.cells.get(pid)
                    if not cell or not cell["team"]:
                        blank += 1
                        continue
                    y = int(cell["mark"] == "correct")
                    actual.append([j, y])
                    if g.key in prices:
                        price = prices[g.key]
                        if (price["favorite"], price["underdog"], price["spread"]) != (
                            g.favorite,
                            g.underdog,
                            g.spread,
                        ):
                            continue
                        f, d, _ = price["probabilities"]
                        residuals.append([j, y, (f if cell["team"] == g.favorite else d) / (f + d)])
            ix, y = np.array(actual).T
            fitted = {m: scores(y, p[ix]) for m, p in est.items()}
            adjusted = None
            if residuals:
                j, y, p = np.array(residuals).T
                expected = est["F0"][j.astype(int)]
                tilted = (p * expected) / (p * expected + (1 - p) * (1 - expected))
                adjusted = dict(
                    n=len(p),
                    observed=float(y.mean()),
                    market=float(p.mean()),
                    scores=scores(y, p),
                    tilted=scores(y, tilted),
                    high=float((y - p)[expected >= 0.5].mean()) if (expected >= 0.5).any() else None,
                    low=float((y - p)[expected < 0.5].mean()) if (expected < 0.5).any() else None,
                )
            results.append(
                dict(
                    week=v.week,
                    n=len(actual),
                    miss=blank,
                    push=push,
                    eb=eb_prior(wins, n),
                    scores=fitted,
                    adjusted=adjusted,
                )
            )
            prior.append(v)
        left, right = views[: len(views) // 2], views[len(views) // 2 :]
        rates = []
        for group in [left, right]:
            w, n = records(group, ids)
            rates.append((w + 0.5) / (n + 1))
        return dict(
            rows=results, people=len(ids), split=left[-1].week, correlation=float(np.corrcoef(rates)[0, 1])
        )


if __name__ == "__main__":
    result = analyze()
    save(CACHE / "skill.json", result)
    print(result["correlation"], [(d["week"], d["n"], d["eb"]) for d in result["rows"]])
