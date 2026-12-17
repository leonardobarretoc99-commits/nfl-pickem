"""Prize relevance under a fixed slate and full-field pilot scenarios."""
import numpy as np

from .simulate import rank_prob

THRESHOLDS = (0.05, 0.10, 0.20)


def payout(low, high, awards):
    return sum(award * rank_prob(low, high, rank) for rank, award in enumerate(awards, 1))


def relevance(league, view, field, scenarios, captured, reference, thresholds=THRESHOLDS, *,
              remaining=None):
    own = field.pids.index(league.my_pick_set)
    hits = scenarios.hits(reference)
    answer = {}
    for label, awards in (("season", league.final), ("weekly", league.payout(view.week))):
        if not any(awards):
            continue
        scores = captured[label]
        current = np.array([view.people[pid]["points"] + (view.before[pid] if label == "season" else 0)
                            for pid in field.pids])
        own_final = scores[:, own, None] + hits[:, None]
        better = scores > own_final
        tied = scores == own_final
        better[:, own] = tied[:, own] = False
        low = 1 + better.sum(axis=1)
        high = low + tied.sum(axis=1)
        original = payout(low, high, awards)
        without = payout(low[:, None] - better, high[:, None] - better - tied, awards)
        individual = (without - original[:, None]) > 1e-9
        probabilities = individual.mean(axis=0)
        mandatory = (current >= current[own]) if label == "season" else np.zeros(len(current), dtype=bool)
        mandatory[own] = False
        details = {}
        for threshold in thresholds:
            keep = mandatory | (probabilities >= threshold)
            keep[own] = False
            omit = ~keep
            omit[own] = False
            bloc = payout(low - better[:, omit].sum(axis=1),
                          high - better[:, omit].sum(axis=1) - tied[:, omit].sum(axis=1), awards)
            details[threshold] = {
                "relevant": tuple(pid for i, pid in enumerate(field.pids) if keep[i]),
                "max_omitted": float(probabilities[omit].max(initial=0)),
                "sum_omitted": float(probabilities[omit].sum()),
                "any_omitted": float(individual[:, omit].any(axis=1).mean()),
                "collective": float(((bloc - original) > 1e-9).mean()),
                "collective_ev": float(np.mean(bloc - original)),
            }
        impossible = (sum(int(current[own] - current[i]) > remaining[label]
                          for i in range(len(current))) if remaining is not None else None)
        answer[label] = {
            "cannot_catch_up": impossible,
            "current": {pid: int(current[i]) for i, pid in enumerate(field.pids)},
            "probabilities": {pid: float(probabilities[i]) for i, pid in enumerate(field.pids) if i != own},
            "beat": {pid: float((scores[:, i] < own_final[:, 0]).mean())
                     for i, pid in enumerate(field.pids) if i != own},
            "thresholds": details,
        }
    return answer
