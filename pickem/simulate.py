"""Shared NFL outcomes, common random numbers and fractional tie payouts."""
from dataclasses import dataclass

import numpy as np

from .domain import DataError
from .opponents import logit, sigmoid

PROBABILITIES = ("weekly-first", "season-first", "weekly-prize", "season-prize")
OBJECTIVES = ("accuracy", "weekly", "season", "total", *PROBABILITIES)
EXHAUSTIVE_MAX_GAMES = 16
EXHAUSTIVE_WORK_LIMIT = (1 << EXHAUSTIVE_MAX_GAMES) * 20_000
AUTO_EXHAUSTIVE_WORK_LIMIT = EXHAUSTIVE_WORK_LIMIT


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
    target_gap: np.ndarray | None = None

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
        if objective in PROBABILITIES or objective in ("beat", "catch"):
            return self.probability(hits, objective)
        return self._payout_values(*self.metrics(hits), self.future_weekly, objective,
                                   (np.arange(len(hits)), hits))

    def probability(self, hits, objective):
        """Per-draw first-place share, positive split, or points comparison."""
        if objective in ("beat", "catch"):
            if self.target_gap is None:
                raise DataError("Missing target points")
            gap = (self.target_gap[:, None] + np.arange(self.outcomes.shape[1] + 1)
                   if hits is None else self.target_gap + hits)
            return (gap >= int(objective == "beat")).astype(float)
        scope, event = objective.split("-")
        ix = ... if hits is None else (np.arange(len(hits)), hits)
        if event == "first":
            return getattr(self, scope + "_first")[ix]
        return (self.paid_rank(hits, scope) > 0).astype(float)

    def paid_rank(self, hits, scope):
        """Fraction of tied positions that pay, distinct from any positive split."""
        ix = ... if hits is None else (np.arange(len(hits)), hits)
        lo = getattr(self, scope + "_low")[ix]
        hi = getattr(self, scope + "_high")[ix]
        mass = np.zeros_like(lo, dtype=float)
        for rank, amount in enumerate(getattr(self, scope + "_payout"), 1):
            if amount > 0:
                mass += rank_prob(lo, hi, rank)
        return mass

    def _payout_values(self, w1, w2, s1, s2, future_weekly, objective, ix=...):
        weekly = self.weekly_payout[0] * w1 + self.weekly_payout[1] * w2
        season = self.season_payout[0] * s1 + self.season_payout[1] * s2
        for rank, award in enumerate(self.weekly_payout[2:], 3):
            weekly += award * rank_prob(self.weekly_low[ix], self.weekly_high[ix], rank)
        for rank, award in enumerate(self.season_payout[2:], 3):
            season += award * rank_prob(self.season_low[ix], self.season_high[ix], rank)
        if objective == "weekly":
            return weekly
        if objective == "season":
            return season
        if objective.startswith("weighted:"):
            return float(objective.split(":")[1]) * weekly + season
        if objective != "total":
            raise DataError(f"Unknown objective {objective}")
        return weekly + season + future_weekly

    def objective_table(self, objective):
        """Objective values by scenario and number of editable picks won."""
        if objective == "accuracy":
            return self.invested[:, None] + np.arange(self.outcomes.shape[1] + 1)
        if objective in PROBABILITIES or objective in ("beat", "catch"):
            return self.probability(None, objective)
        return self._payout_values(self.weekly_first, self.weekly_second, self.season_first,
                                   self.season_second, self.future_weekly[:, None], objective)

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
             *, stress=0, selections=None, capture=None, target=None, scope="weekly"):
    """For future games, use shared abstract outcomes and a shared noisy pick signal."""
    rng = np.random.default_rng(seed)
    pids = field.pids
    own = pids.index(league.my_pick_set)
    rival = pids.index(target) if target is not None else None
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
        if capture is not None:
            capture.setdefault("outcomes", {})[game.key] = outcome.astype("int8")
        if game.status == "locked":
            picks = np.array([0 if game.cells[pid]["team"] == game.favorite else
                              1 if game.cells[pid]["team"] == game.underdog else -1 for pid in pids])
        else:
            favorite = (selections[game.key] if selections is not None and game.key in selections
                        else field.choices(game.national_fav))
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
        if rival is not None and capture is not None:
            capture.setdefault("target", {})[game.key] = (
                np.full(n, picks[rival], dtype="int8") if picks.ndim == 1
                else picks[:, rival].astype("int8")
            )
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
            submission[:, own] = True  # The user's future plan assumes full participation.
            weekly += (choice == outcome) & submission & ~push
        season += weekly
        last_week = weekly
        if week <= league.regular_weeks:
            lo, hi = tie_range(weekly, own)
            later_ev += sum(amount * rank_prob(lo, hi, rank)
                            for rank, amount in enumerate(league.weekly, 1))
    if capture is not None:
        capture.update(weekly=running, season=season)
    w_lo, w_hi = lookup(running, own, len(open_games))
    # Baseline uniform. Stress changes the season tie rule to last scoring-period points,
    # then uniform within the remaining tie.
    s_lo, s_hi = lookup(season, own, len(open_games), last_week if stress else None,
                        secondary_is_current=last_week is running)
    scores = running if scope == "weekly" else season
    gap = scores[:, own] - scores[:, rival] if rival is not None else None
    return Scenarios(open_outcomes, base[own] + fixed_hits, rank_prob(w_lo, w_hi, 1), rank_prob(w_lo, w_hi, 2),
                     rank_prob(s_lo, s_hi, 1), rank_prob(s_lo, s_hi, 2), w_lo, w_hi, s_lo, s_hi,
                     later_ev, league.payout(view.week), league.final, gap)


BYTE_POPCOUNT = np.array([i.bit_count() for i in range(256)], dtype=np.uint8)


def packed_exhaustive(scenarios, objective):
    """Score up to 16 editable games in bounded batches with a uint16 mask per draw."""
    scores = exhaustive_scores(scenarios, objective)
    return int(scores.argmax()), "exhaustive", len(scores)


def exhaustive_scores(scenarios, objective):
    """Keep one mean per mask, never a full mask-by-draw matrix."""
    outcomes = scenarios.outcomes
    width = outcomes.shape[1]
    resolve_search(width, len(outcomes), "exhaustive")
    bits = np.left_shift(np.uint16(1), np.arange(width, dtype=np.uint16))
    dogs = (outcomes == 1) @ bits
    decided = (outcomes != 2) @ bits
    row = np.arange(len(outcomes))
    table = scenarios.objective_table(objective)
    combinations = 1 << width
    scores = np.empty(combinations)
    for start in range(0, combinations, 64):
        masks = np.arange(start, min(start + 64, combinations), dtype=np.uint16)
        matches = ~(masks[:, None] ^ dogs) & decided
        hits = BYTE_POPCOUNT[matches & 255] + BYTE_POPCOUNT[matches >> 8]
        scores[start:start + len(masks)] = table[row, hits].mean(axis=1)
    return scores


def shortlist(scenarios, objective, count):
    if count < 1:
        raise DataError("Retain at least one candidate")
    scores = exhaustive_scores(scenarios, objective)
    # Stable ordering preserves the first (lowest) mask on a tie.
    order = np.argsort(-scores, kind="stable")[:count]
    return [(int(mask), float(scores[mask])) for mask in order], len(scores)


def exhaustive_limit_reason(width, simulations, limit=EXHAUSTIVE_WORK_LIMIT):
    if width > EXHAUSTIVE_MAX_GAMES:
        return f"{width} editable games exceed the {EXHAUSTIVE_MAX_GAMES}-game limit"
    work = (1 << width) * simulations
    if work > limit:
        return f"{work:,} slate-simulation pairs exceed the {limit:,} limit"
    return None


def resolve_search(width, simulations, requested):
    if requested == "coordinate":
        return requested
    if requested not in ("auto", "exhaustive"):
        raise DataError(f"Unknown search method {requested!r}")
    work_limit = AUTO_EXHAUSTIVE_WORK_LIMIT if requested == "auto" else EXHAUSTIVE_WORK_LIMIT
    reason = exhaustive_limit_reason(width, simulations, work_limit)
    if requested == "exhaustive" and reason:
        raise DataError(f"Exhaustive search unavailable because {reason}. "
                        "Reduce --optimization-simulations or use single mode with --search coordinate.")
    return "coordinate" if reason else "exhaustive"


def optimize(scenarios, objective, starting, *, search="auto"):
    n_games = scenarios.outcomes.shape[1]
    if resolve_search(n_games, len(scenarios.outcomes), search) == "exhaustive":
        return packed_exhaustive(scenarios, objective)

    cache = {}

    def value(mask):
        if mask not in cache:
            cache[mask] = float(scenarios.values(scenarios.hits(mask), objective).mean())
        return cache[mask]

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
