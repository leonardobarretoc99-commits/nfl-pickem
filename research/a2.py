"""Offline nested search and three independent simulation stages."""
from dataclasses import fields, replace
import json
from time import perf_counter as clock
import numpy as np
from pickem.simulate import resolve_search
from .a1 import ROOT, CASES, frozen, inputs, rss, save, paired_search

CACHE = ROOT / ".a2-v1"
PILOTS = (4, 7, 16)
BUDGETS = (3000, 6000, 12000, 20000, 50000)
STAGES = ("search", "reference", "final")


def seed(i, stage, index):
    return i * 1000000 + STAGES.index(stage) * 100000 + index + 80000000


def prefix(sc, n):
    return replace(
        sc, **{f.name: v[:n] for f in fields(sc) if isinstance(v := getattr(sc, f.name), np.ndarray)}
    )


def verify():
    old = json.loads((ROOT / "exhaustive-search-results.json").read_text())["cases"]
    assert len(old) == 14 and {d["run"]: (d["week"], len(d["games"])) for d in old} == CASES
    return {d["run"]: d for d in old}


def pilot():
    verify()
    CACHE.mkdir(mode=0o700, exist_ok=True)
    with inputs("default") as (_, s, j):
        for i in PILOTS:
            *_, draw, starts = frozen(s, j, i)
            t = clock()
            sc = draw("M1", 10000, seed(i, "reference", 0))
            gen = clock() - t
            t = clock()
            for mask in range(100):
                sc.values(sc.hits(mask), "total").mean()
            cost = clock() - t
            test = draw("M1", 20000, seed(i, "search", 0))
            rows = [paired_search(prefix(test, n), "total", starts["M1"].values()) for n in (6000, 20000)]
            stats = [gen, cost, *[r["exhaustive"]["seconds"] for r in rows], rss()]
            print(i, stats, flush=True)
            save(CACHE / f"pilot-{i}.json", stats)


from concurrent.futures import ProcessPoolExecutor
from pickem.domain import DataError
from pickem.simulate import optimize


def budgets(width):
    allowed = []
    for n in BUDGETS:
        try:
            resolve_search(width, n, "exhaustive")
        except DataError:
            continue
        allowed.append(n)
    return allowed


def objectives(i, m):
    return ["total", "weekly", "season", "season-prize"] if i in (4, 7) and m == "M1" else ["total"]


def models(i):
    return ["M1", "M2"] + (["M5"] if i == 4 else [])


def repetitions(i):
    return 20 if i == 4 else 10


def cached(path, fn):
    if path.exists():
        return json.loads(path.read_text())
    result = fn()
    save(path, result)
    return result


def search(sc, o, starts, n):
    if n == 6000:
        return paired_search(sc, o, starts)
    t = clock()
    mask, _, count = optimize(sc, o, starts, search="exhaustive")
    elapsed = clock() - t
    if count != 1 << sc.outcomes.shape[1]:
        raise ValueError("Incomplete enumeration")
    value = sc.values(sc.hits(mask), o).mean() * (100 if o == "season-prize" else 1)
    return dict(exhaustive=dict(mask=int(mask), count=count, value=float(value), seconds=elapsed, peak=rss()))


def searches(i):
    old = verify()[i]
    with inputs("default") as (_, s, j):
        run, v, edit, _, _, rev, draw, starts = frozen(s, j, i)
        if (
            run["decision_at"] != old["at"]
            or rev != old["revision"]
            or [[g.favorite, g.underdog] for g in edit] != old["games"]
        ):
            raise ValueError("Historical evidence changed")
        sizes = budgets(len(edit))
        for k in range(repetitions(i)):
            for m in models(i):

                def generate():
                    t = clock()
                    sc = draw(m, max(sizes), seed(i, "search", k))
                    elapsed = clock() - t
                    results = {
                        o: {str(n): search(prefix(sc, n), o, starts[m].values(), n) for n in sizes}
                        for o in objectives(i, m)
                    }
                    return dict(seed=seed(i, "search", k), generation=elapsed, rows=results, peak=rss())

                cached(CACHE / f"s-{i}-{k}-{m}.json", generate)
            print("search", i, k + 1, rss(), flush=True)
        save(
            CACHE / f"meta-{i}.json",
            dict(run=i, week=v.week, at=old["at"], games=old["games"], revision=rev, benchmarks=starts),
        )


def parallel(fn):
    CACHE.mkdir(mode=0o700, exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(fn, [16, 11, 6, 13, 7, 4, 5]))


if __name__ == "__main__":
    parallel(searches)
