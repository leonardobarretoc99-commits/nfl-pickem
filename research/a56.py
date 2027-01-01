"""Shared, read-only A5–A6 reconstruction and paired evaluation infrastructure."""
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
import json
from time import perf_counter as clock
import numpy as np
from pickem.domain import utc
from pickem.state import historical_views, make_week
from pickem.simulate import rank_prob, Scenarios
from .a1 import ROOT, inputs, save, rss
from .a2 import cached
from .a4_design import frozen, inventory
from .a4_engine import nfl, ranks, GOALS
from .a4_synthetic import scenario

CACHE = ROOT / ".a56-v1"
METRICS = (*GOALS, "weekly_first", "season_first", "weekly_paid", "season_paid", "rank")
STAGES = ("pilot", "search", "validation", "final", "inner", "rollout", "outer", "check", "oracle")


def seed(i, stage, rep=0, block=0, component=0):
    return [506, int(i), STAGES.index(stage), rep, block, component]


def read(name):
    return json.loads((CACHE / name).read_text())


def parallel(fn, ids):
    with ProcessPoolExecutor(max_workers=2) as workers:
        list(workers.map(fn, ids))


def windows(times):
    return [(t, [j for j, k in enumerate(times) if k == t]) for t in sorted(set(times))]


def counts(league, week, periods):
    if [w for w, n in periods] != list(range(week + 1, league.periods + 1)):
        raise ValueError("Missing or duplicate future period")
    for w, n in periods:
        if n <= 0 or (w > league.regular_weeks and n != league.playoff_games[w - league.regular_weeks - 1]):
            raise ValueError("Unexpected future game count")
    return sum(n for _, n in periods)


def records(views, pids):
    wins = np.zeros(len(pids))
    made = wins.copy()
    for v in views:
        for g in v.games:
            if g.status != "graded":
                continue
            for j, p in enumerate(pids):
                cell = g.cells.get(p)
                if cell and cell["team"] is not None:
                    made[j] += 1
                    wins[j] += cell["mark"] == "correct"
    return wins, made


def timeline(s, c):
    rows = []
    for t, _ in windows(c.times):
        if not s.latest("group", c.view.week, as_of=t, available_by=t):
            continue
        v = make_week(s, c.view.week, t, available_by=t)
        keys = {g.key for g in c.games if utc(g.closes) < t}
        previous = [g for g in v.games if g.key in keys]
        rows.append(
            [
                t.isoformat(),
                v.group["observed_at"],
                v.group["acquired_at"],
                len(keys),
                sum(g.visibility == "revealed" for g in previous),
                sum(g.status in ("graded", "push") for g in previous),
            ]
        )
    return rows


def check_schedule(snapshot, cutoff):
    if max(snapshot["observed_at"], snapshot["acquired_at"]) > cutoff:
        raise ValueError("Later schedule")


def load(i):
    if i >= 1000:
        with inputs("default") as (p, _, _):
            from dataclasses import replace

            c, prior = scenario(replace(p.league, my_pick_set=0), i - 1000)
        c.models = {"M1": prior.favorite}
        c.times = [utc("2030-12-01T18:00:00Z") + timedelta(hours=6 * j) for j in range(len(c.prices))]
        c.made = np.full(len(c.others) + 1, 180.0)
        c.wins = c.field.accuracy * (90 + c.made) - 45
        c.relevant = np.arange(len(c.others)) < 3
    else:
        c = frozen(i)
        c.times = [utc(g.closes) for g in c.games]
        with inputs("default") as (_, s, _):
            history = list(historical_views(s, c.view.week, c.at, available_by=c.at))
            c.wins, c.made = records(history, c.field.pids)
            if not np.allclose((c.wins + 45) / (c.made + 90), c.field.accuracy):
                raise ValueError("Skill history differs from frozen production")
            check_schedule(c.view.schedule, c.at)
            c.observed = timeline(s, c)
        c.relevant = (
            (c.state["weekly"]["probability"] >= 0.025)
            | (c.state["season"]["probability"] >= 0.025)
            | c.state["season"]["ahead"]
        )
    c.order = [c.own, *c.others]
    c.base = np.array([c.view.people[p]["points"] for p in c.field.pids], dtype="i2")[c.order]
    c.before = np.array([c.view.before[p] for p in c.field.pids], dtype="i2")[c.order]
    counts(c.league, c.view.week, c.future)
    return c


def current(c, n, key, model="M1"):
    rng = np.random.default_rng(key + [1])
    outcomes = nfl(c.prices, rng.random((n, len(c.prices))), False)
    size = (n, *c.models[model].shape)
    picks = (rng.random(size) >= c.models[model]).astype("i1")
    picks[rng.random(size) >= c.field.submitted[c.others]] = -1
    return outcomes, picks


def scenarios(c, outcomes, weekly, season, later):
    w = outcomes.shape[1]
    a, b = ranks(weekly, w)
    d, e = ranks(season, w)
    return Scenarios(
        outcomes,
        weekly[:, 0],
        rank_prob(a, b, 1),
        rank_prob(a, b, 2),
        rank_prob(d, e, 1),
        rank_prob(d, e, 2),
        a,
        b,
        d,
        e,
        later,
        c.league.payout(c.view.week),
        c.league.final,
    )


def measure(sc, hits):
    ix = (np.arange(len(sc.outcomes)), hits)
    w, s = (sc.objective_table(g)[ix] for g in GOALS[:2])
    return np.stack(
        (
            w,
            s,
            w + s + sc.future_weekly,
            sc.weekly_first[ix],
            sc.season_first[ix],
            sc.paid_rank(None, "weekly")[ix],
            sc.paid_rank(None, "season")[ix],
            (sc.season_low[ix] + sc.season_high[ix]) / 2,
        ),
        axis=-1,
    )


def moments(values):
    # paths x policies x metrics. Preserve paired covariance for arbitrary contrasts.
    a = np.asarray(values, dtype=float)
    return a.sum(axis=0), np.einsum("npm,nqm->mpq", a, a, optimize=True)


def finish(names, sums, cross, n):
    means = sums / n
    cov = (cross / n - means.T[:, :, None] * means.T[:, None, :]) / (n - 1)
    return dict(names=names, n=n, means=means.tolist(), cov=cov.tolist())


def delta(row, a, b, k=2):
    i, j = (row["names"].index(x) for x in (a, b))
    d = row["means"][i][k] - row["means"][j][k]
    v = row["cov"][k]
    return d, max(0, v[i][i] + v[j][j] - 2 * v[i][j]) ** 0.5
