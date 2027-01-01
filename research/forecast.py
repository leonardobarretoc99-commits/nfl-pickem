"""Offline feature reconstruction and blocked opponent forecast experiments."""
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import timedelta
import sqlite3
import time

import numpy as np

from pickem.domain import DataError, stamp, utc
from pickem.monitor_metrics import group
from pickem.monitoring import Observation
from pickem.opponent_features import (
    CONFLICTS,
    archived_views,
    deadlines,
    examples_for_view,
    history_at,
    visible_result,
)
from pickem.opponent_models import Logistic, SPECS, HISTORIES, rows
from pickem.opponents import train
from pickem.probability import at_yahoo, current_quotes, fit_from_store
from pickem.profiles import load_profile
from pickem.state import historical_views, make_week
from pickem.store import Store

BASE = SPECS["pooled-history"]
NEUTRAL = replace(
    BASE, histories=False, shared=BASE.shared + tuple(k for k in HISTORIES if k != "team_history")
)
SPECS_TEST = {
    "M2": BASE,
    "M2a": NEUTRAL,
    "M3": replace(NEUTRAL, teams=True),
    "M4": replace(BASE, shared=BASE.shared + ("venue_line",), individual=BASE.individual + ("venue_line",)),
    "M5": replace(BASE, shared=BASE.shared + ("hinge",), individual=BASE.individual + ("hinge",)),
    "M6": BASE,
    "M7": replace(BASE, shared=BASE.shared + ("pressure", "pressure_consensus")),
}
MODELS = ("M0", "M1", *SPECS_TEST, "M8")


@contextmanager
def inputs(name):
    profile = load_profile(name)
    store = Store.readonly(profile.database, profile.league)
    with closing(store.db), closing(
        sqlite3.connect((profile.folder / "journal.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as journal:
        journal.execute("PRAGMA query_only=ON")
        journal.execute("BEGIN")
        if journal.execute("SELECT identity FROM owner").fetchone()[0] != profile.identity:
            raise DataError("Profile and research journal differ")
        yield profile, store, journal


def available(week, cutoff, example):
    return example.week < week and bool(example.label_at) and example.label_at <= cutoff


def add_terms(ex, before, remaining):
    c = ex.common
    c["venue_line"] = c["home"] * c["spread"]
    c["hinge"] = max(0.0, c["consensus"])
    if before and set(ex.people) <= before.keys() and remaining:
        for pid, x in ex.people.items():
            x["pressure"] = min(2.0, (max(before.values()) - before[pid]) / remaining)
            x["pressure_consensus"] = x["pressure"] * c["consensus"]


def opportunities(store, view):
    from pickem.decision import future_periods

    return len(view.games) + sum(n for _, n in future_periods(store, view))


def archive(store, through, cutoff=None, *, operator=False):
    """The production retrospective training design. Omit unused market and ATS regressors."""
    prior, examples = [], []
    own = store.league.my_pick_set
    for view in archived_views(store, through + 1, cutoff, retrospective=True):
        pids = tuple(sorted(view.people))
        wanted = tuple(pid for pid in pids if operator or pid != own)
        records = history_at(store, prior, pids, examples)
        remaining = opportunities(store, view)
        games = examples_for_view(
            store, view, pids, records, {}, None, view.games, deadlines(store, view), retrospective=True
        )
        for ex in games:
            picks = visible_result(ex.game, wanted)
            if picks is None:
                continue
            ex.outcome = {
                pid: None if team is None else int(team == ex.game.favorite) for pid, team in picks.items()
            }
            ex.label_at = max(view.group["observed_at"], view.group["acquired_at"])
            add_terms(ex, view.before, remaining)
            examples.append(ex)
        prior.append(view)
    return examples


def training(store, week, cutoff):
    examples = archive(store, week - 1, cutoff)
    if not all(available(week, cutoff, ex) for ex in examples):
        raise DataError("Ineligible training label")
    history = list(historical_views(store, week, cutoff, available_by=cutoff))
    ids = sorted({pid for v in history for pid in v.people})
    if not ids:
        raise DataError("No earlier verified periods")
    field = train(ids, [(v.week, v.games) for v in history])
    return examples, field, history_at(store, history, ids, examples)


def fit(history, own, model, week):
    data = [ex for ex in history if model != "M6" or ex.week >= week - 5]
    pids = sorted({pid for ex in data for pid in ex.pids if pid != own})
    return Logistic(SPECS_TEST[model], pids).fit(rows(data, own, labels=True))


def predict(history, field, test, own, models=MODELS):
    if len({ex.week for ex in history}) < 2:
        raise DataError("Research folds require two earlier periods")
    index = [i for i, pid in enumerate(field.pids) if pid != own]
    pairs = [(ex, field.pids[i]) for ex in test for i in index]
    public = np.array([ex.public for ex, pid in pairs], dtype=float)
    estimates = {"M0": public, "M1": np.concatenate([field.choices(ex.public)[index] for ex in test])}
    for model in SPECS_TEST:
        if model in models or model == "M2":
            estimates[model] = fit(history, own, model, test[0].week).predict(pairs)
    if "M8" in models:
        estimates["M8"] = 0.75 * estimates["M2"] + 0.25 * public
    return pairs, estimates


def observations(pairs, estimates, field):
    for k, (ex, pid) in enumerate(pairs):
        g = ex.game
        y = ex.outcome[pid]
        home = g.nfl["home"] if g.nfl and not g.nfl["neutral"] else None
        probs = {name: float(p[k]) for name, p in estimates.items() if np.isfinite(p[k])}
        yield Observation(
            ex.week,
            g.key,
            pid,
            g.favorite,
            g.underdog,
            home,
            g.spread,
            None if y is None else g.favorite if y else g.underdog,
            probs,
            float(field.submitted[field.pids.index(pid)]),
            "blank" if y is None else "revealed",
            ex.people[pid],
            dict(
                cutoff=ex.cutoff,
                cover=ex.other.get("cover"),
                market_threshold=ex.other.get("market_home_threshold"),
                remaining=ex.other.get("remaining"),
            ),
        )


def prelock(store, through):
    """Rebuild game inputs as of lock minus one second and join verified targets afterwards."""
    from pickem.opponent_ledger import installed, prior_deadline, verified_choices

    results, prices = [], {}
    now = stamp()
    for final in archived_views(store, through + 1, now):
        ids = sorted(final.people)
        others = [pid for pid in ids if pid != store.league.my_pick_set]
        locks = deadlines(store, final)
        for actual in final.games:
            key = actual.key
            lock = locks.get(key)
            target = verified_choices(actual, others, lock, now, final.group["observed_at"], False)
            if target is None:
                continue
            prior = prior_deadline(store, key) if installed(store) else None
            t = utc(min(lock, prior or lock)) - timedelta(seconds=1)
            if not store.latest("group", final.week, as_of=t, available_by=t):
                continue
            view = make_week(store, final.week, t, available_by=t)
            game = next((g for g in view.games if g.key == key and g.status == "upcoming"), None)
            if (
                not game
                or game.visibility == "revealed"
                or deadlines(store, view).get(key) != lock
                or any(code in CONFLICTS for code, _ in view.issues)
            ):
                continue
            quotes = current_quotes(store, t, available_by=t).get(key, [])
            price = {}
            if quotes:
                sid = view.schedule["id"]
                if sid not in prices:
                    prices[sid] = fit_from_store(store, view.schedule, store.league.season)
                try:
                    price = at_yahoo(prices[sid], game, quotes)
                except DataError:
                    pass
            results.append((view, game, stamp(t), price, target))
    return results


def walk(store, through):
    forecasts, folds = [], []
    own = store.league.my_pick_set
    samples = prelock(store, through)
    for week, games in sorted(group(samples, lambda x: x[0].week).items()):
        start = time.perf_counter()
        first = min(g[2] for g in games)
        history, field, records = training(store, week, first)
        examples = []
        for view, game, t, price, actual in games:
            ex = examples_for_view(
                store, view, field.pids, records, {game.key: price}, t, [game], deadlines(store, view)
            )[0]
            add_terms(ex, view.before, opportunities(store, view))
            ex.other["market_home_threshold"] = price.get("market_home_threshold")
            examples.append(ex)
        pairs, estimates = predict(history, field, examples, own)
        for ex, (_, game, _, _, target) in zip(examples, games, strict=True):
            ex.outcome = {
                pid: None if team is None else int(team == game.favorite) for pid, team in target.items()
            }
        forecasts.extend(observations(pairs, estimates, field))
        folds.append(
            [
                week,
                first,
                len(history),
                field.games,
                len(games),
                sum(bool(g[3]) for g in games),
                round(time.perf_counter() - start, 2),
            ]
        )
    return forecasts, folds
