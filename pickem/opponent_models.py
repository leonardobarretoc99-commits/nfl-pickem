"""Ridge logistic forecasts with partially pooled participant coefficients."""
from dataclasses import dataclass

import numpy as np

from .domain import TEAM_NAMES
from .opponents import logit, sigmoid


@dataclass(frozen=True)
class Spec:
    shared: tuple = ()
    individual: tuple = ()
    teams: bool = False
    histories: bool = False
    skill: bool = False
    position: bool = False
    ridge: float = 1.0


PUBLIC = ("consensus", "no_public")
GAMES = ("spread", "off", "home", "division", "primetime", "week")
MARKET = ("market", "move", "value", "no_market")
INTERCEPT = ("intercept",)
TENDENCIES = (*INTERCEPT, "consensus", "home", "spread")
HISTORIES = ("favorite_history", "consensus_history", "popularity_history", "home_history",
             "spread_history", "recent_history", "team_history", "submission_history")
SKILL = ("ats_history", "market_residual_history")

SPECS = {
    "aggregate-recal": Spec(PUBLIC),
    "aggregate-games": Spec(PUBLIC + GAMES),
    "aggregate-games-tight": Spec(PUBLIC + GAMES, ridge=4),
    "aggregate-market": Spec(PUBLIC + GAMES + MARKET),
    "pooled-intercepts": Spec(PUBLIC + GAMES, INTERCEPT),
    "pooled-tendencies": Spec(PUBLIC + GAMES, TENDENCIES),
    "pooled-lean": Spec(PUBLIC, ("intercept", "consensus")),
    "pooled-lean-tight": Spec(PUBLIC, ("intercept", "consensus"), ridge=4),
    "pooled-team": Spec(PUBLIC + GAMES, TENDENCIES, teams=True),
    "pooled-team-tight": Spec(PUBLIC + GAMES, TENDENCIES, teams=True, ridge=4),
    "pooled-team-market": Spec(PUBLIC + GAMES + MARKET, TENDENCIES, teams=True),
    "pooled-market": Spec(PUBLIC + GAMES + MARKET, (*TENDENCIES, "market", "move", "value")),
    "pooled-history": Spec(PUBLIC + GAMES, TENDENCIES, histories=True),
    "pooled-history-shared": Spec(PUBLIC + GAMES, histories=True),
    "pooled-skill": Spec(PUBLIC + GAMES + MARKET, (*TENDENCIES, "market", "move", "value"), skill=True),
    "pooled-position": Spec(PUBLIC + GAMES, TENDENCIES, position=True),
}


def rows(examples, own, *, labels=False):
    return [(ex, pid) for ex in examples for pid in ex.pids
            if pid != own and (not labels or ex.outcome[pid] is not None)]


def estimate(f, start, limit=100):
    """Limited-memory BFGS with Armijo backtracking on the convex ridge objective."""
    beta = start.copy()
    history = []
    value, gradient = f(beta)
    for _ in range(limit):
        if np.max(np.abs(gradient)) < 1e-5:
            break
        direction = gradient.copy()
        alphas = []
        for step, change, inverse in reversed(history):
            alpha = inverse * np.dot(step, direction)
            alphas.append(alpha)
            direction -= alpha * change
        if history:
            step, change, _ = history[-1]
            direction *= np.dot(step, change) / np.dot(change, change)
        for (step, change, inverse), alpha in zip(history, reversed(alphas)):
            direction += step * (alpha - inverse * np.dot(change, direction))
        slope = np.dot(gradient, direction)
        scale = min(1.0, 1 / max(1.0, np.linalg.norm(gradient))) if not history else 1.0
        for _ in range(30):
            candidate = beta - scale * direction
            loss, new_gradient = f(candidate)
            if loss <= value - 1e-4 * scale * slope:
                break
            scale *= 0.5
        else:
            break
        step = candidate - beta
        change = new_gradient - gradient
        curvature = np.dot(step, change)
        if curvature > 1e-12:
            history = [*history[-7:], (step, change, 1 / curvature)]
        beta, gradient = candidate, new_gradient
        if value - loss < 1e-9:
            break
        value = loss
    return beta


class Logistic:
    def __init__(self, spec, pids):
        self.spec = spec
        self.pids = {pid: i for i, pid in enumerate(pids)}
        self.teams = {team: i for i, team in enumerate(TEAM_NAMES)}
        self.shared = ("intercept", *spec.shared)
        if spec.histories:
            self.shared += HISTORIES
        if spec.skill:
            self.shared += SKILL
        if spec.position:
            self.shared += ("urgency", "urgent_consensus", "protected_consensus")
        self.shared_team_start = len(self.shared)
        self.person_start = len(self.shared) + (len(self.teams) if spec.teams else 0)
        self.team_start = self.person_start + len(pids) * len(spec.individual)
        size = self.team_start + (len(pids) * len(self.teams) if spec.teams else 0)
        self.penalty = np.array(
            [1.0] + [12.0] * (len(self.shared) - 1) + [50.0] * (self.person_start - len(self.shared))
            + [24.0 if name == "intercept" else 45.0 for _ in pids for name in spec.individual]
            + [100.0] * (size - self.team_start)
        ) * spec.ridge
        self.beta = np.zeros(size)
        if "consensus" in self.shared:
            self.beta[self.shared.index("consensus")] = 1.0

    def design(self, pairs):
        indices, values = [], []
        for ex, pid in pairs:
            features = {**ex.common, **ex.people.get(pid, {}), "intercept": 1.0}
            features["urgent_consensus"] = features.get("urgency", 0) * ex.common["consensus"]
            features["protected_consensus"] = features.get("protect", 0) * ex.common["consensus"]
            idx = list(range(len(self.shared)))
            value = [features.get(name, 0.0) for name in self.shared]
            person = self.pids.get(pid)
            if self.spec.individual:
                start = self.person_start + (person or 0) * len(self.spec.individual)
                idx.extend(range(start, start + len(self.spec.individual)) if self.pids else
                           [0] * len(self.spec.individual))
                value.extend(features.get(name, 0.0) if person is not None else 0
                             for name in self.spec.individual)
            if self.spec.teams:
                for name, sign in ((ex.game.favorite, 1), (ex.game.underdog, -1)):
                    team = self.teams.get(name)
                    idx.extend((self.shared_team_start + (team or 0),
                                self.team_start + (person or 0) * len(self.teams) + (team or 0)
                                if self.pids else 0))
                    value.extend((sign if team is not None else 0,
                                  sign if team is not None and person is not None else 0))
            indices.append(idx)
            values.append(value)
        return np.asarray(indices, dtype=np.intp), np.asarray(values, dtype=float)

    def fit(self, pairs):
        if not pairs:
            return self
        indices, values = self.design(pairs)
        y = np.array([ex.outcome[pid] for ex, pid in pairs])
        center = self.beta.copy()
        dimension = len(center)
        flat = indices.ravel()

        def objective(beta):
            z = (beta[indices] * values).sum(axis=1)
            delta = beta - center
            loss = np.sum(np.logaddexp(0, z) - y * z) + 0.5 * np.dot(self.penalty, delta ** 2)
            residual = sigmoid(np.clip(z, -40, 40)) - y
            gradient = np.bincount(flat, (residual[:, None] * values).ravel(), minlength=dimension)
            return loss, gradient + self.penalty * delta

        self.beta = estimate(objective, center)
        return self

    def predict(self, pairs):
        if not pairs:
            return np.array([])
        indices, values = self.design(pairs)
        return sigmoid(np.clip((self.beta[indices] * values).sum(axis=1), -40, 40))

    def team_effects(self, pid):
        if not self.spec.teams or pid not in self.pids:
            return {}
        start = self.team_start + self.pids[pid] * len(self.teams)
        return {team: float(self.beta[start + i]) for team, i in self.teams.items()}


def simple_predictions(history, examples, own):
    pids = sorted({pid for ex in examples for pid in ex.pids if pid != own})
    totals = {pid: np.zeros(3) for pid in pids}
    offsets = []
    for ex in history:
        selections = [y for y in ex.outcome.values() if y is not None]
        for pid, y in ex.outcome.items():
            if pid in totals:
                totals[pid] += [1, y is not None, y or 0]
        if ex.public is not None and selections:
            rate = (sum(selections) + 0.5) / (len(selections) + 1)
            offsets.append(float(logit(rate) - logit(ex.public)))
    seen, made, fav = sum(totals.values(), start=np.zeros(3))
    league_fav = (fav + 12) / (made + 20)
    league_sub = (made + 19) / (seen + 20)
    offset = sum(offsets) / (len(offsets) + 16)
    result = []
    for ex in examples:
        block = {}
        for pid in ex.pids:
            if pid == own:
                continue
            n, s, k = totals[pid]
            shrink = (k + 24 * league_fav) / (s + 24)
            block[pid] = {
                "submission": float((s + 24 * league_sub) / (n + 24)),
                "historical-frequency": float(k / s) if s else league_fav,
                "national": ex.public if ex.public is not None else league_fav,
                "legacy": float(sigmoid(logit(ex.public) + offset + logit(shrink) - logit(league_fav)))
                if ex.public is not None else float(shrink),
            }
        result.append(block)
    return result


def predictions(history, examples, own, names):
    blocks = simple_predictions(history, examples, own)
    people = sorted({pid for ex in history for pid in ex.pids if pid != own})
    samples = rows(history, own, labels=True)
    models = {}
    for name in names:
        spec = SPECS[name]
        model = Logistic(spec, people).fit(samples)
        models[name] = model
        for ex, block in zip(examples, blocks, strict=True):
            for pid, estimate in zip(block, model.predict([(ex, pid) for pid in block]), strict=True):
                block[pid][name] = float(estimate)
    return blocks, models
