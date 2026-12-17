"""Expanding-week research and shared scoring for chronological and prospective forecasts."""
from collections import defaultdict
from time import perf_counter

import numpy as np

from .evaluate import block_bootstrap, field_count_pmf
from .opponent_features import dataset
from .opponent_models import SPECS, predictions

BASELINES = ("national", "historical-frequency", "legacy")


def calibration(p, y, bins=5):
    objects = []
    for i in range(bins):
        select = (p >= i / bins) & (p <= 1 if i == bins - 1 else p < (i + 1) / bins)
        if select.any():
            objects.append({"n": int(select.sum()), "predicted": float(p[select].mean()),
                            "actual": float(y[select].mean())})
    return objects


def log_loss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -np.where(y, np.log(p), np.log1p(-p))


def binary(p, y):
    if not len(p):
        return {"n": 0}
    p, y = np.asarray(p), np.asarray(y)
    return {"n": len(y), "log_loss": float(log_loss(p, y).mean()), "brier": float(np.mean((p - y) ** 2)),
            "accuracy": float(np.mean((p >= 0.5) == y)), "calibration": calibration(p, y)}


def independent_count(p):
    result = np.array([1.0])
    for prob in p:
        result = np.convolve(result, (1 - prob, prob))
    return result


def metrics(records, names, *, breakouts=False):
    if not records:
        return {"games": 0, "weeks": 0}
    names = [name for name in names if all(name in p for _, rows in records for p in rows.values())]
    individuals, summaries, dependent = {}, {}, defaultdict(list)
    aggregate_losses = {}
    relevant_pairs = []
    targets = [(ex, pid, y, block[pid]) for ex, block in records for pid, y in ex.outcome.items() if pid in block]
    week_indices = defaultdict(list)
    compared = [item for item in targets if item[2] is not None]
    ys = np.array([y for _, _, y, _ in compared])
    for i, (ex, _, _, _) in enumerate(compared):
        week_indices[ex.week].append(i)
    for name in names:
        ps = np.array([p[name] for _, _, _, p in compared])
        result = binary(ps, ys)
        if len(ps) and "legacy" in names:
            legacy = np.array([p["legacy"] for _, _, _, p in compared])
            result["log_loss_difference_95_by_week"] = block_bootstrap(
                (log_loss(ps, ys) - log_loss(legacy, ys))[:, None], list(week_indices.values()))
        individuals[name] = result
        games = []
        conditional_loss = []
        for ex, block in records:
            known = [pid for pid in ex.outcome if pid in block]
            submitted = [pid for pid in known if ex.outcome[pid] is not None]
            if not known:
                continue
            p = np.array([block[pid][name] for pid in known])
            s = np.array([block[pid]["submission"] for pid in known])
            actual = sum(ex.outcome[pid] for pid in submitted)
            pmf = independent_count(p * s)
            lo, hi = np.searchsorted(np.cumsum(pmf), (0.05, 0.95))
            if submitted:
                cf = np.array([block[pid][name] for pid in submitted])
                independent = independent_count(cf)
                conditional_loss.append(-np.log(max(1e-12, independent[actual])))
                if name == "legacy":
                    shared = field_count_pmf(cf, 0.45)
                    k = np.arange(len(submitted) + 1)
                    disagreements = k * (len(submitted) - k)
                    pairs = len(submitted) * (len(submitted) - 1) / 2
                    observed_disagreement = float(disagreements[actual])
                    independent_disagreement = float(independent @ disagreements)
                    shared_disagreement = float(shared @ disagreements)
                    dependent[ex.week].append([
                        conditional_loss[-1], -np.log(max(1e-12, shared[actual])),
                        observed_disagreement, independent_disagreement, shared_disagreement, pairs,
                    ])
                    active = ex.other.get("relevant")
                    rivals = ({pid for group in active.values() for pid in group} if active else
                              {pid for pid in submitted if ex.people[pid].get("relative", -1) >= 0})
                    background = [pid for pid in submitted if pid not in rivals]
                    if 0 < len(rivals.intersection(submitted)) and pairs:
                        background_favorites = sum(ex.outcome[pid] for pid in background)
                        bp = np.array([block[pid][name] for pid in background])
                        size = len(bp)
                        grid = np.arange(size + 1)
                        between = grid * (size - grid)
                        # Subtract pairs with neither endpoint strategically relevant.
                        relevant_pairs.append([
                            observed_disagreement - between[background_favorites],
                            independent_disagreement - independent_count(bp) @ between,
                            shared_disagreement - field_count_pmf(bp, 0.45) @ between if size else shared_disagreement,
                            pairs - size * (size - 1) / 2,
                        ])
            games.append((ex.week, float(np.average(p, weights=s)), actual / len(submitted) if submitted else None,
                          int(actual), len(known), len(submitted), -np.log(max(1e-12, pmf[actual])),
                          lo <= actual <= hi, (hi - lo) / len(known),
                          float(np.dot(np.arange(len(pmf)), pmf)), int(lo), int(hi)))
        if not games:
            continue
        actual = np.asarray([g[2] for g in games if g[2] is not None])
        predicted = np.asarray([g[1] for g in games if g[2] is not None])
        error = (predicted - actual) * 100
        aggregate_losses[name] = np.array([[g[6]] for g in games])
        summaries[name] = {
            "games": len(games), "mae_pp": float(np.mean(abs(error))) if len(error) else None,
            "rmse_pp": float(np.sqrt(np.mean(error ** 2))) if len(error) else None,
            "bias_pp": float(error.mean()) if len(error) else None,
            "calibration": calibration(predicted, actual),
            "count_log_loss": float(np.mean([g[6] for g in games])),
            "conditional_count_log_loss": float(np.mean(conditional_loss)) if conditional_loss else None,
            "coverage_90": float(np.mean([g[7] for g in games])),
            "width_90_pp": 100 * float(np.mean([g[8] for g in games])),
            "recent_counts": [{"week": g[0], "expected": g[9], "actual": g[3], "roster": g[4],
                               "submitted": g[5], "interval": [g[10], g[11]]} for g in games[-8:]],
        }
    if "legacy" in aggregate_losses:
        group_games = defaultdict(list)
        scoreable = (ex for ex, block in records if any(pid in block for pid in ex.outcome))
        for i, ex in enumerate(scoreable):
            group_games[ex.week].append(i)
        for name, losses in aggregate_losses.items():
            if len(losses) == sum(map(len, group_games.values())):
                summaries[name]["count_log_loss_difference_95_by_week"] = block_bootstrap(
                    losses - aggregate_losses["legacy"], list(group_games.values()))
    output = {
        "games": len(records), "weeks": len({ex.week for ex, _ in records}),
        "individual": individuals, "aggregate": summaries,
        "submission": binary([p["submission"] for _, _, _, p in targets],
                             [y is not None for _, _, y, _ in targets]),
    }
    if dependent:
        averages = np.sum([row for games in dependent.values() for row in games], axis=0)
        count = sum(map(len, dependent.values()))
        output["dependence"] = {
            "games": count, "weeks": len(dependent),
            "conditional_count_log_loss": (averages[:2] / count).tolist(),
            "disagreement_actual_independent_shared": (averages[2:5] / max(1, averages[5])).tolist(),
            "weeks_independence_better": sum(bool(np.sum(games, axis=0)[0] < np.sum(games, axis=0)[1])
                                             for games in dependent.values()),
        }
        if relevant_pairs:
            totals = np.sum(relevant_pairs, axis=0)
            output["dependence"]["relevant_pair_disagreement"] = (totals[:3] / totals[3]).tolist()
    if breakouts and compared:
        groups = defaultdict(list)
        for ex, pid, y, p in compared:
            spread = ex.game.spread
            groups["spread", "Off" if spread is None else "0–3" if spread <= 3 else "3.5–6" if spread <= 6
                   else "6.5+"].append((p, y))
            groups["popularity", "missing" if ex.public is None else "<40%" if ex.public < .4 else
                   "40–60%" if ex.public <= .6 else ">60%"].append((p, y))
            groups["season", "weeks 1–9" if ex.week <= 9 else "weeks 10+"].append((p, y))
            groups["position", "at or above user" if ex.people[pid].get("relative", -1) >= 0
                   else "below or unknown"].append((p, y))
            for scope, active in ex.other.get("relevant", {}).items():
                groups[f"{scope} prize relevance", "relevant" if pid in active else "other"].append((p, y))
            groups["opponent", pid].append((p, y))
        score = lambda group: {name: binary([p[name] for p, _ in group], [y for _, y in group]) for name in names}
        output["breakouts"] = defaultdict(dict)
        # Participant rows stay local. Sorting by ID, then numbering, avoids disclosing identifiers.
        anonymous = {pid: i for i, pid in enumerate(sorted({pid for _, pid, _, _ in compared}), 1)}
        for (group, label), items in groups.items():
            label = "Opponent " + str(anonymous[label]) if group == "opponent" else label
            output["breakouts"][group][label] = score(items)
    return output


def research(store, through, mode):
    started = perf_counter()
    examples, eligible = dataset(store, through, mode)
    own = store.league.my_pick_set
    weeks = sorted({ex.week for ex in examples})
    names = (*BASELINES, *SPECS)
    records = []
    for week in weeks[2:]:
        test = [ex for ex in examples if ex.week == week]
        boundary = min(ex.cutoff for ex in test) if mode == "strict" else None
        earlier = [ex for ex in examples if ex.week < week
                   and (boundary is None or ex.label_at and ex.label_at <= boundary)]
        if len({ex.week for ex in earlier}) < 2:
            continue
        blocks, _ = predictions(earlier, test, own, SPECS)
        records.extend(zip(test, blocks, strict=True))
    scored_weeks = sorted({ex.week for ex, _ in records})
    holdout = set(scored_weeks[-max(3, len(scored_weeks) // 3):]) if len(scored_weeks) >= 6 else set()
    tune = [(ex, p) for ex, p in records if ex.week not in holdout]
    test = [(ex, p) for ex, p in records if ex.week in holdout]
    tuning = metrics(tune, names)
    winner = None
    if tuning["games"]:
        winner = min((name for name in SPECS if name.startswith("pooled")),
                     key=lambda name: tuning["individual"][name].get("log_loss", np.inf))
    return {
        "mode": mode, "eligible_revealed_games": eligible, "feature_games": len(examples),
        "public_games": sum(ex.public is not None for ex in examples),
        "priced_games": sum(ex.other["cover"] is not None for ex in examples),
        "feature_weeks": weeks, "scored_weeks": scored_weeks, "holdout_weeks": sorted(holdout),
        "training_spec_selected_on_tuning_only": winner, "tuning": tuning,
        "holdout": metrics(test, names, breakouts=True),
        "common_national": metrics([(ex, p) for ex, p in records if ex.public is not None], names),
        "all_scored": metrics(records, names, breakouts=True),
        "seconds": perf_counter() - started,
    }
