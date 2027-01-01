"""Late-week mechanism checks. Fictional scores and forecasts, same prize schedule."""
from types import SimpleNamespace
from time import perf_counter
import numpy as np
from .a1 import inputs, rss, save
from .a2 import cached
from .a4 import CACHE, GOALS, BLOCK, REPS, Paths
from .a4_engine import Policy, stream
from .a4_design import reveal
from .a4_stats import diff
from .a4 import select, metrics, summarize

STATES = ("weekly chase", "tight season", "safe lead", "weekly out", "aligned rivals", "split rivals")
TRIALS = 12


def scenario(league, index):
    width = (2, 1, 1, 3, 2, 2)[index]
    size = league.participants
    others = list(range(1, size))
    week = league.regular_weeks
    weekly = np.full(size, 6)
    weekly[:4] = [9, 10, 9, 8]
    season = np.full(size, 115)
    season[:4] = [132, 132, 131, 130]
    if index == 2:
        season[0] += 10
    if index == 3:
        weekly[0] = 4
        weekly[1:5] = 10
    field = SimpleNamespace(
        pids=list(range(size)), submitted=np.full(size, 0.99), accuracy=np.full(size, 0.51)
    )
    view = SimpleNamespace(
        week=week,
        before=dict(enumerate(season - weekly)),
        people={k: dict(points=int(x)) for k, x in enumerate(weekly)},
    )
    case = SimpleNamespace(
        id=1000 + index,
        field=field,
        view=view,
        league=league,
        own=0,
        others=others,
        prices=np.array([[0.52, 0.46, 0.02], [0.49, 0.51, 0], [0.48, 0.49, 0.03]])[:width],
        future=list(enumerate(league.playoff_games, week + 1)),
    )
    p = np.full((width, size - 1), 0.59)
    if index in (4, 5):
        p[:, :3] = [0.85, 0.85, 0.85] if index == 4 else [0.85, 0.15, 0.50]
    base = Policy(p, np.full_like(p, 0.99))
    return case, base


def experiment(league, index):
    t = perf_counter()
    c, base = scenario(league, index)
    policies = {"base": base}
    for r in range(TRIALS):
        rng = np.random.default_rng(stream(c.id, "design", r))
        y = np.where(
            rng.random(base.submit.shape) < base.submit, rng.random(base.submit.shape) >= base.favorite, -1
        )
        policies[str(r)] = reveal(base, y, True)
    fits = [select(c, policies, r) for r in range(REPS)]
    picks = {g: {m: [fit["selected"][m][g] for fit in fits] for m in policies} for g in GOALS}
    masks = list(range(1 << len(c.prices)))
    raw = {str(r): dict(means=0, cross=0) for r in range(TRIALS)}
    for b in range(10):
        paths = Paths(c, BLOCK, stream(c.id, "final", block=b))
        for name, row in raw.items():
            a, both = metrics(paths.draw(policies[name]), masks)
            row["means"] += a
            row["cross"] += both
    data = dict(picks=picks, worlds={m: summarize(row, masks, 10) for m, row in raw.items()})
    effects = {g: [diff(data, g, m, "base", m) for m in raw] for g in GOALS}
    return dict(
        name=STATES[index],
        width=len(c.prices),
        seconds=perf_counter() - t,
        peak=rss(),
        effects=effects,
        picks=picks,
    )


def main():
    from dataclasses import replace

    with inputs("default") as (p, _, _):
        league = replace(p.league, my_pick_set=0, id=0, name="Synthetic")
    for j, state in enumerate(STATES):
        row = cached(CACHE / f"synthetic-{j}.json", lambda: experiment(league, j))
        print(state, round(row["seconds"], 1), row["peak"], flush=True)


if __name__ == "__main__":
    main()
