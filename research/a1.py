"""Paired search audit on the original frozen decision cases."""
import json
import resource
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
from pickem.decision import baselines
from pickem.opponent_relevance import relevance
from pickem.simulate import PROBABILITIES, optimize, simulate
from pickem.update import atomic_write
from .forecast import inputs
from .impact import CANDIDATES, OBJECTIVES, SEEDS, SEARCH, EVAL, compare, reconstruct

ROOT = Path("reports/research-opponents/default")
CASES = {4: (12, 11), 5: (13, 13), 6: (14, 15), 7: (14, 14), 11: (15, 16), 13: (15, 15), 16: (16, 16)}
CACHE = ROOT / ".a1-v1"


def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1048576 if sys.platform == "darwin" else 1024
    )


def paired_search(sc, objective, starts):
    result = {}
    for method in ("coordinate", "exhaustive"):
        start = perf_counter()
        mask, _, count = optimize(sc, objective, starts, search=method)
        elapsed = perf_counter() - start
        value = sc.values(sc.hits(mask), objective).mean() * (100 if objective in PROBABILITIES else 1)
        result[method] = dict(mask=int(mask), count=count, value=float(value), seconds=elapsed, peak=rss())
    gap = result["exhaustive"]["value"] - result["coordinate"]["value"]
    if result["exhaustive"]["count"] != 1 << sc.outcomes.shape[1] or gap < -1e-8:
        raise ValueError("Exhaustive count or optimum violated")
    result["gap"] = 0 if abs(gap) <= 1e-8 else gap
    return result


def frozen(store, journal, i):
    (run,) = store.query(
        "SELECT * FROM model_runs WHERE id=? AND season=? AND league_id=?", (i, *store.identity)
    )
    view, edit, field, prices, future, models, _, rev = reconstruct(store, journal, run)
    if (view.week, len(edit)) != CASES[i]:
        raise ValueError("Wrong historical situation")

    def draw(m, n, seed, capture=None):
        return simulate(
            store.league, view, edit, prices, field, future, n, seed, selections=models[m], capture=capture
        )

    starts = {m: baselines(edit, prices, field, store.league.my_pick_set, p) for m, p in models.items()}
    return run, view, edit, field, models, rev, draw, starts


def save(path, data):
    atomic_write(path, json.dumps(data, allow_nan=False), replace=True)


def evaluate(sc, rows, world):
    for o in OBJECTIVES:
        for row in rows[o].values():
            for method in ("coordinate", "exhaustive"):
                item = row[method]
                base = rows[o]["M1"][method]["mask"]
                item.setdefault("worlds", {})[world] = compare(sc, item["mask"], base, o)
                if row["model"] == world:
                    h = sc.hits(item["mask"])
                    item["metrics"] = sc.summarize(h)
                    for k in ("weekly-prize", "season-prize"):
                        item["metrics"][k] = float(sc.values(h, k).mean())
            if row["model"] == world:
                row["evaluation"] = compare(sc, row["exhaustive"]["mask"], row["coordinate"]["mask"], o)


def execute():
    CACHE.mkdir(mode=0o700, exist_ok=True)
    results = []
    for i in CASES:
        with inputs("default") as (p, s, j):
            run, view, edit, field, models, rev, draw, starts = frozen(s, j, i)
            captured = {}
            pilot = draw("M1", 6000, (209000 + 345), captured)
            threshold = p.settings["relevance"]
            rel = relevance(
                p.league, view, field, pilot, captured, starts["M1"]["highest cover"], (threshold,)
            )
            rivals = rel["season"]["thresholds"][threshold]["relevant"]
            ix = [field.pids.index(pid) for pid in rivals]
            games = [(g.favorite, g.underdog) for g in edit]
            shifts = [
                float(np.mean(np.abs(models["M2"][g.key][ix] - models["M1"][g.key][ix]))) if ix else None
                for g in edit
            ]
            for seed in SEEDS:
                rows = {o: {} for o in OBJECTIVES}
                for m in CANDIDATES:
                    path = CACHE / f"{i}-{seed}-{m}.json"
                    if not path.exists():
                        sc = draw(m, SEARCH, seed)
                        data = {
                            o: dict(model=m, **paired_search(sc, o, starts[m].values())) for o in OBJECTIVES
                        }
                        save(path, data)
                    for o, row in json.loads(path.read_text()).items():
                        rows[o][m] = row
                path = CACHE / f"{i}-{seed}.json"
                if not path.exists():
                    for m in CANDIDATES:
                        evaluate(draw(m, EVAL, seed + 1), rows, m)
                    save(
                        path,
                        dict(
                            run=i,
                            week=view.week,
                            at=run["decision_at"],
                            revision=rev,
                            seed=seed,
                            games=games,
                            rivals=len(ix),
                            shifts=shifts,
                            rows=rows,
                        ),
                    )
                results.append(json.loads(path.read_text()))
                print(i, seed, rss(), flush=True)
    save(ROOT / "exhaustive-search-results.json", dict(search=SEARCH, evaluation=EVAL, cases=results))


if __name__ == "__main__":
    execute()
