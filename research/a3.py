"""Private consolidation study. All selection completes before final evaluation."""
import json
from concurrent.futures import ProcessPoolExecutor
from time import perf_counter as clock
from itertools import combinations
from statistics import mean
from types import SimpleNamespace
import numpy as np
from pickem.simulate import optimize, resolve_search
from .a1 import ROOT, CASES, frozen, inputs, rss, save
from .a2 import cached, budgets, verify
from .a2_eval import candidates

CACHE = ROOT / ".a3-v1"
MODELS = ("M1", "M2")
STAGES = ("search", "validation", "reference", "final", "pilot")


def seed(i, stage, k, j):
    return 300000000 + i * 1000000 + STAGES.index(stage) * 100000 + k * 1000 + j


def archive():
    old = verify()
    data = json.loads((ROOT / "simulation-stability-results.json").read_text())["cases"]
    assert {d["run"]: (d["week"], len(d["games"])) for d in data} == CASES
    for d in data:
        assert all(d[key] == old[d["run"]][key] for key in ("games", "revision", "at"))
    return {d["run"]: d for d in data}


class Record(np.ndarray):
    """Observe exactly the row means used in production packed_exhaustive."""

    def __array_finalize__(self, obj):
        self.blocks = getattr(obj, "blocks", None)

    def mean(self, axis):
        values = np.asarray(self).mean(axis=axis)
        self.blocks.append(values)
        return values


def rank(sc, o, k):
    blocks = []

    def table(goal):
        arr = sc.objective_table(goal).view(Record)
        arr.blocks = blocks
        return arr

    proxy = SimpleNamespace(outcomes=sc.outcomes, objective_table=table)
    start = clock()
    best, _, count = optimize(proxy, o, [], search="exhaustive")
    elapsed = clock() - start
    t = clock()
    scores = np.concatenate(blocks)
    order = np.argsort(-scores, kind="stable")[:k]
    if len(scores) != count or best != order[0] or count != 1 << sc.outcomes.shape[1]:
        raise ValueError("Exhaustive ranking mismatch")
    return dict(
        count=count, scoring=elapsed, retention=clock() - t, top=[[int(x), float(scores[x])] for x in order]
    )


def pilot():
    CACHE.mkdir(mode=0o700, exist_ok=True)
    archive()
    with inputs("default") as (_, s, j):
        for i in (4, 7, 16):
            *_, draw, _ = frozen(s, j, i)
            t = clock()
            sc = draw("M1", 20000, seed(i, "pilot", 0, 0))
            gen = clock() - t
            result = rank(sc, "total", 20)
            t = clock()
            for x, _ in result["top"]:
                sc.values(sc.hits(x), "total").mean()
            stats = [gen, result["scoring"], result["retention"], clock() - t, rss()]
            print(i, stats, flush=True)
            save(CACHE / f"pilot-{i}.json", stats)


def goals(i):
    return ("total", "weekly", "season") if i == 4 else ("total",)


def reps(i):
    return 20 if i == 4 else 10


def designs(i):
    return (
        [(1, 20000), (2, 10000), (4, 5000)]
        + ([(1, 50000)] if 50000 in budgets(CASES[i][1]) else [])
        + ([(1, 30000)] if i == 7 else [])
    )


def block(draw, i, m, k):
    searches = {}
    for count, size in designs(i):
        key = f"{count}x{size}"
        searches[key] = []
        for j in range(count):
            stream = seed(i, "search", k, {20000: 0, 10000: 1, 5000: 3, 50000: 7, 30000: 8}[size] + j)
            resolve_search(CASES[i][1], size, "exhaustive")
            t = clock()
            sc = draw(m, size, stream)
            elapsed = clock() - t
            searches[key].append(
                dict(
                    seed=stream,
                    generation=elapsed,
                    rows={o: rank(sc, o, 20 if size == 20000 else 3) for o in goals(i)},
                )
            )
            del sc
    return dict(searches=searches, peak=rss())


def replay(i, s, j, d):
    run, view, edit, _, _, rev, draw, starts = frozen(s, j, i)
    if (
        run["decision_at"] != d["at"]
        or rev != d["revision"]
        or [[g.favorite, g.underdog] for g in edit] != d["games"]
        or starts != d["benchmarks"]
    ):
        raise ValueError("Frozen inputs differ")
    return draw


def generate(job):
    i, m = job
    d = archive()[i]
    with inputs("default") as (_, s, j):
        draw = replay(i, s, j, d)
        for k in range(reps(i)):
            cached(CACHE / f"search-{i}-{m}-{k}.json", lambda: block(draw, i, m, k))
            print(i, m, k + 1, round(rss()), flush=True)


def parallel(fn):
    CACHE.mkdir(mode=0o700, exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(fn, [(i, m) for i in (16, 11, 4, 6, 13, 7, 5) for m in MODELS]))


if __name__ == "__main__":
    parallel(generate)
