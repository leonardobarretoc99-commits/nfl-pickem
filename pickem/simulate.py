"""Shared NFL outcomes, common random numbers and fractional tie payouts."""
from dataclasses import dataclass

import numpy as np

from .opponents import logit, sigmoid

OBJECTIVES = ("accuracy", "weekly", "season", "total")


@dataclass
class Scenarios:
    outcomes: np.ndarray
    invested: np.ndarray
    weekly_first: np.ndarray
    weekly_second: np.ndarray
    season_first: np.ndarray
    season_second: np.ndarray
    weekly_low: np.ndarray
    weekly_high: np.ndarray
    season_low: np.ndarray
    season_high: np.ndarray
    future_weekly: np.ndarray
    weekly_payout: tuple
    season_payout: tuple

    def choices(self, mask):
        return ((mask >> np.arange(self.outcomes.shape[1])) & 1).astype("int8")

    def hits(self, mask):
        return (self.outcomes == self.choices(mask)).sum(axis=1)

    def metrics(self, hits):
        ix = (np.arange(len(hits)), hits)
        return (self.weekly_first[ix], self.weekly_second[ix], self.season_first[ix], self.season_second[ix])

    def values(self, hits, objective):
        if objective == "accuracy":
            return self.invested + hits
        w1, w2, s1, s2 = self.metrics(hits)
        weekly = self.weekly_payout[0] * w1 + self.weekly_payout[1] * w2
        season = self.season_payout[0] * s1 + self.season_payout[1] * s2
        if objective == "weekly":
            return weekly
        if objective == "season":
            return season
        return weekly + season + self.future_weekly

    def summarize(self, hits):
        w1, w2, s1, s2 = self.metrics(hits)
        result = {
            "weekly_first": float(w1.mean()), "weekly_second": float(w2.mean()),
            "season_first": float(s1.mean()), "season_second": float(s2.mean()),
            "weekly_ev": float(self.values(hits, "weekly").mean()),
            "season_ev": float(self.values(hits, "season").mean()),
            "future_weekly_ev": float(self.future_weekly.mean()),
            "total_ev": float(self.values(hits, "total").mean()),
            "accuracy": float(self.values(hits, "accuracy").mean()),
        }
        return result

    def rank_dist(self, hits):
        ix = (np.arange(len(hits)), hits)
        result = {}
        for label, low, high in (("weekly", self.weekly_low[ix], self.weekly_high[ix]),
                                 ("season", self.season_low[ix], self.season_high[ix])):
            result[label] = [float(np.mean(((low <= r) & (high >= r)) / (high - low + 1)))
                             for r in range(1, max(high) + 1)]
        return result


def tie_range(scores, own, secondary=None):
    own_points = scores[:, own, None]
    better = scores > own_points
    equal = scores == own_points
    if secondary is not None:
        own_secondary = secondary[:, own, None]
        better |= equal & (secondary > own_secondary)
        equal &= secondary == own_secondary
    return better.sum(axis=1) + 1, better.sum(axis=1) + equal.sum(axis=1)


def rank_prob(low, high, rank):
    return ((low <= rank) & (high >= rank)) / (high - low + 1)


def lookup(scores, own, opens, secondary=None, secondary_is_current=False):
    lo, hi = [], []
    for extra in range(opens + 1):
        score_with_extra = scores.copy()
        score_with_extra[:, own] += extra
        extra_secondary = secondary
        if secondary is not None and secondary_is_current:
            extra_secondary = secondary.copy()
            extra_secondary[:, own] += extra
        first, last = tie_range(score_with_extra, own, extra_secondary)
        lo.append(first)
        hi.append(last)
    return np.stack(lo, axis=1), np.stack(hi, axis=1)


def simulate(league, view, games, probabilities, field, future, n, seed,
             *, stress=0):
    """For future games, use shared abstract outcomes and a shared noisy pick signal."""
    rng = np.random.default_rng(seed)
    pids = field.pids
    own = pids.index(league.my_pick_set)
    size = len(pids)
    open_games = [game for game in games if game.status == "upcoming"]
    base = np.array([view.people[pid]["points"] for pid in pids], dtype="int16")
    running = np.broadcast_to(base, (n, size)).copy()
    fixed_hits = np.zeros(n, dtype="int16")
    open_outcomes = np.empty((n, len(open_games)), dtype="int8")
    open_index = 0
    for game in games:
        market = probabilities[game.key]
        values = np.array(market["probabilities"], dtype=float)
        if stress:
            low, high = market["favorite_cover_range"]
            potential = min(low, values[0] - 0.02) if stress < 0 else max(high, values[0] + 0.02)
            favorite = np.clip(potential, 0.002, 1 - values[2] - 0.002)
            values[0], values[1] = favorite, 1 - favorite - values[2]
        event = rng.random(n)
        outcome = np.where(event < values[0], 0, np.where(event < values[0] + values[1], 1, 2))
        if game.status == "locked":
            picks = np.array([0 if game.cells[pid]["team"] == game.favorite else
                              1 if game.cells[pid]["team"] == game.underdog else -1 for pid in pids])
        else:
            favorite = field.choices(game.national_fav)
            if stress:
                shock = 0.45 * rng.standard_normal((n, 1))
                favorite = sigmoid(logit(favorite) + shock)
            else:
                rng.standard_normal((n, 1))  # Keep comparable random numbers in all sensitivity runs.
            picks = np.where(rng.random((n, size)) < favorite, 0, 1)
            picks[rng.random((n, size)) >= field.submitted] = -1
            picks[:, own] = -1
            open_outcomes[:, open_index] = outcome
            open_index += 1
        correct = picks == outcome[:, None]
        running += correct
        fixed_hits += correct[:, own]

    season = running + np.array([view.before[pid] for pid in pids], dtype="int16")
    later_ev = np.zeros(n)
    last_week = running
    for week, count in future:
        if count == 0:
            continue
        weekly = np.zeros_like(running)
        skill = field.accuracy.copy()
        skill[own] += 0.02 * stress
        skill = np.clip(skill, 0.40, 0.65)
        follows_common = 0.38 if stress == 0 else 0.57
        signal_accuracy = 0.55
        private_accuracy = (skill - follows_common * signal_accuracy) / (1 - follows_common)
        for _ in range(count):
            outcome = rng.integers(0, 2, size=(n, 1))
            push = rng.random((n, 1)) < 0.025
            signal = np.where(rng.random((n, 1)) < signal_accuracy, outcome, 1 - outcome)
            private = np.where(rng.random((n, size)) < private_accuracy, outcome, 1 - outcome)
            choice = np.where(rng.random((n, size)) < follows_common, signal, private)
            submission = rng.random((n, size)) < field.submitted
            submission[:, own] = True  # Future plan assumes Leo enters each pick.
            weekly += (choice == outcome) & submission & ~push
        season += weekly
        last_week = weekly
        if week <= league.regular_weeks:
            lo, hi = tie_range(weekly, own)
            first, second = league.weekly
            later_ev += first * rank_prob(lo, hi, 1) + second * rank_prob(lo, hi, 2)
    w_lo, w_hi = lookup(running, own, len(open_games))
    # Baseline uniform. Stress changes the season tie rule to last scoring-period points,
    # then uniform within the remaining tie.
    s_lo, s_hi = lookup(season, own, len(open_games), last_week if stress else None,
                        secondary_is_current=last_week is running)
    return Scenarios(open_outcomes, base[own] + fixed_hits, rank_prob(w_lo, w_hi, 1), rank_prob(w_lo, w_hi, 2),
                     rank_prob(s_lo, s_hi, 1), rank_prob(s_lo, s_hi, 2), w_lo, w_hi, s_lo, s_hi,
                     later_ev, league.payout(view.week), league.final)


def optimize(scenarios, objective, starting, exhaustive_limit=11):
    n_games = scenarios.outcomes.shape[1]
    cache = {}

    def value(mask):
        if mask not in cache:
            cache[mask] = float(scenarios.values(scenarios.hits(mask), objective).mean())
        return cache[mask]

    if n_games <= exhaustive_limit:
        choice = max(range(1 << n_games), key=value)
        return choice, "exhaustive", len(cache)

    def ascend(mask):
        while True:
            best = max((mask, *(mask ^ (1 << i) for i in range(n_games))), key=value)
            if best == mask:
                return mask
            mask = best

    finalists = [ascend(mask) for mask in dict.fromkeys(starting)]
    return max(finalists, key=value), "multi-start coordinate search", len(cache)


def paired(a, b):
    diff = a - b
    estimate = float(diff.mean())
    se = float(diff.std(ddof=1) / np.sqrt(len(diff))) if len(diff) > 1 else 0
    return {"difference": estimate, "mc_se": se, "mc_95": [estimate - 1.96 * se, estimate + 1.96 * se]}
