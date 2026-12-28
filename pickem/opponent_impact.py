"""Paired optimizer comparisons with fixed NFL inputs and shared random draws."""
import numpy as np

from .decision import baselines, future_periods, search_simulations
from .opponent_forecast import CHALLENGER, LEGACY
from .opponent_relevance import THRESHOLDS, relevance
from .opponents import logit, sigmoid
from .simulate import optimize, paired, simulate


def aggregate_shift(field, previous, updated, own):
    opponents = np.array([pid != own for pid in field.pids])
    weights = field.submitted[opponents]
    output = {}
    for key, p in previous.items():
        target = np.average(updated[key][opponents], weights=weights)
        z = logit(p)
        lo, hi = -20.0, 20.0
        for _ in range(32):
            shift = (lo + hi) / 2
            if np.average(sigmoid(z[opponents] + shift), weights=weights) < target:
                lo = shift
            else:
                hi = shift
        output[key] = sigmoid(z + (lo + hi) / 2)
    return output


def compare(store, view, pending, edit, prices, field, forecast, *, objective="total",
            search="auto", optimization_simulations=None, n=12000, seeds=(9345, 9347, 9349),
            relevance_threshold=0.05):
    league = store.league
    own = league.my_pick_set
    future = list(future_periods(store, view))
    count = search_simulations(len(edit), objective, search,
                               6000 if optimization_simulations is None else optimization_simulations)
    legacy = forecast.selections(LEGACY, field)
    challenger = forecast.selections(CHALLENGER, field)
    shifted = aggregate_shift(field, legacy, challenger, own)
    models = {LEGACY: legacy, "aggregate shift only": shifted, CHALLENGER: challenger}
    reference = baselines(edit, prices, field, own)["highest cover"]
    results = []
    for seed in seeds:
        def sample(selections, draws, draw_seed, capture=None):
            return simulate(league, view, pending, prices, field, future, draws, draw_seed,
                            selections=selections, capture=capture)

        def select(selections):
            starts = baselines(edit, prices, field, own, selections)
            if objective == "accuracy":
                return starts["highest cover"]
            draws = sample(selections, count, seed)
            return optimize(draws, objective, list(starts.values()), search=search)[0]

        capture = {}
        pilot = sample(legacy, n, seed + 200_000, capture)
        remaining = {"weekly": len(pending), "season": len(pending) + sum(games for _, games in future)}
        relevance_data = relevance(league, view, field, pilot, capture, reference,
                                   tuple(sorted({*THRESHOLDS, relevance_threshold})), remaining=remaining)
        masks = {name: select(selections) for name, selections in models.items()}
        approximations = {}
        simplified_masks = {}
        for threshold in THRESHOLDS:
            keep = {pid for scope in relevance_data.values() for pid in scope["thresholds"][threshold]["relevant"]}
            keep.add(own)
            omit = np.array([pid not in keep for pid in field.pids])
            label = f"simplified {threshold:.0%}"
            membership = frozenset(keep)
            if not omit.any():
                simplified_masks[membership] = masks[CHALLENGER]
            elif membership not in simplified_masks:
                approx = {key: p.copy() for key, p in challenger.items()}
                for p in approx.values():
                    # Preserve the expected size of the favorite camp among omitted entries.
                    p[omit] = np.average(p[omit], weights=field.submitted[omit])
                simplified_masks[membership] = select(approx)
            masks[label] = simplified_masks[membership]
            approximations[label] = int(omit.sum())

        matrices, beat = {}, {}
        for evaluator in (LEGACY, CHALLENGER):
            captured = {}
            holdout = sample(models[evaluator], n, seed + 1, captured)
            pair = {label: holdout.hits(mask) for label, mask in masks.items()}
            summary = {label: {**holdout.summarize(hits),
                               "delta_vs_legacy": paired(holdout.values(hits, objective),
                                                         holdout.values(pair[LEGACY], objective))}
                       for label, hits in pair.items()}
            matrices[evaluator] = summary
            tracked = {pid for scope in relevance_data.values() for pid in scope["thresholds"][relevance_threshold]["relevant"]}
            ix = field.pids.index(own)
            for scope in relevance_data:
                scores = captured[scope]
                beat[evaluator, scope] = {
                    pid: [float(np.mean(scores[:, ix] + pair[label] > scores[:, field.pids.index(pid)]))
                          for label in (LEGACY, CHALLENGER)]
                    for pid in tracked
                }
        differences = []
        for i, game in enumerate(edit):
            bit = 1 << i
            if not (masks[LEGACY] ^ masks[CHALLENGER]) & bit:
                continue
            chief = set(beat.get((CHALLENGER, "season"), {})) | set(beat.get((CHALLENGER, "weekly"), {}))
            p = challenger[game.key]
            delta = p - shifted[game.key]
            ix = [i for i, pid in enumerate(field.pids) if pid in chief]
            largest = sorted(ix, key=lambda i: abs(delta[i]), reverse=True)[:2]
            contributions = []
            # Revert one rival/game at a time and estimate the effect on the changed pick's
            # advantage while holding the rest of the challenger slate fixed.
            if seed == seeds[0] and largest:
                mask = masks[CHALLENGER]
                opposite = mask ^ bit
                main = holdout.values(holdout.hits(mask), objective) - holdout.values(holdout.hits(opposite), objective)
                for j in largest:
                    reverted = {**challenger, game.key: p.copy()}
                    reverted[game.key][j] = shifted[game.key][j]
                    alt = sample(reverted, n, seed + 1)
                    ablated = alt.values(alt.hits(mask), objective) - alt.values(alt.hits(opposite), objective)
                    contributions.append({"pid": field.pids[j], "conditional_probability_change": float(delta[j]),
                                          "marginal_value_effect": paired(main, ablated)})
            differences.append({
                "game": game.key,
                "legacy": game.underdog if masks[LEGACY] & bit else game.favorite,
                "challenger": game.underdog if masks[CHALLENGER] & bit else game.favorite,
                "aggregate_ablation_agrees": bool(masks["aggregate shift only"] & bit) == bool(masks[CHALLENGER] & bit),
                "rivals": contributions,
            })
        results.append({"seed": seed, "differences": differences, "evaluations": matrices, "relevance": relevance_data,
                        "beat_probabilities": beat, "simplified_counts": approximations, "masks": masks})
    stability = {}
    for scope, data in results[0]["relevance"].items():
        stability[scope] = {}
        for threshold in THRESHOLDS:
            groups = [set(result["relevance"][scope]["thresholds"][threshold]["relevant"]) for result in results]
            both = set.intersection(*groups)
            either = set.union(*groups)
            stability[scope][threshold] = {"intersection": len(both), "union": len(either),
                                           "jaccard": len(both) / len(either) if either else 1.0}
    return {"results": results, "stability": stability, "objective": objective, "search": search,
            "search_draws": count, "evaluation_draws": n, "future_periods": future}
