"""Validate candidates before opening the separate final evaluation stream."""
import json
from math import sqrt
from time import perf_counter as clock
import numpy as np
from .a2 import CACHE, PILOTS, seed, inputs, frozen, cached, models, objectives, repetitions, rss, parallel

PREFIXES = (6000, 12000, 16000, 50000, 100000)
N = 100000


def read(name):
    return json.loads((CACHE / name).read_text())


def load_run(i):
    d = read(f"meta-{i}.json")
    d["fits"] = {m: [read(f"s-{i}-{k}-{m}.json") for k in range(repetitions(i))] for m in models(i)}
    return d


def candidates(d, o):
    ids = set()
    for m, fits in d["fits"].items():
        if o not in fits[0]["rows"]:
            continue
        ids.update(d["benchmarks"][m].values())
        for fit in fits:
            for result in fit["rows"][o].values():
                ids.update(result[k]["mask"] for k in ("coordinate", "exhaustive") if k in result)
    return sorted(ids)


def batches(i, stage, end):
    n = 0
    for j in range(100):
        if n == end:
            return
        size = min(10000, end - n, next(x - n for x in (*PREFIXES, end) if x > n))
        n += size
        yield seed(i, stage, j), size, n


def values(sc, mask, o):
    return sc.values(sc.hits(mask), o) * (100 if o == "season-prize" else 1)


def moments(x, y):
    z = x - y
    return np.array([x.sum(), y.sum(), (x * x).sum(), (y * y).sum(), z.sum(), (z * z).sum()])


def estimate(stats, n):
    a, b, aa, bb, z, zz = map(float, stats)
    se = sqrt(max(0, zz - z * z / n) / (n * (n - 1)))
    independent = sqrt(max(0, aa + bb - (a * a + b * b) / n) / (n * (n - 1)))
    return dict(
        ev=b / n, regret=z / n, se=se, lo=z / n - 1.96 * se, hi=z / n + 1.96 * se, independent=independent
    )


def plans(d, m):
    i = d["run"]
    result = {}
    for o in objectives(i, m):
        pool = candidates(d, o)
        result[o] = (o, pool)
        if i == 4 and m == "M1" and o == "total":
            result["full"] = (o, list(range(2048)))
    return result


def reference(d, m, draw):
    i = d["run"]
    start = clock()
    pools = plans(d, m)
    acc = {label: np.zeros(len(pool)) for label, (_, pool) in pools.items()}
    for s, size, n in batches(i, "reference", N):
        sc = draw(m, size, s)
        for label, (o, pool) in pools.items():
            if label == "total" and "full" in pools:
                continue
            acc[label] += np.array([values(sc, x, o).sum() for x in pool])
    if "full" in pools:
        acc["total"] = acc["full"][pools["total"][1]]
    result = {}
    for label, (o, pool) in pools.items():
        best = pool[int(acc[label].argmax())]
        alternatives = [fit["rows"][o]["6000"]["exhaustive"]["mask"] for fit in d["fits"][m]]
        pair = next(x for x in alternatives + pool if x != best)
        result[label] = dict(
            reference=best, probe=pair, scores={str(x): float(v / N) for x, v in zip(pool, acc[label])}
        )
    return dict(rows=result, seconds=clock() - start)


def final(d, m, draw, ref):
    i = d["run"]
    pools = plans(d, m)
    end = 250000 if i in PILOTS and m == "M1" else N
    acc = {label: np.zeros((len(pool), 6)) for label, (_, pool) in pools.items()}
    records = {label: dict(precision={}) for label in pools}
    contrasts = {}
    start = clock()
    for s, size, n in batches(i, "final", end):
        sc = draw(m, size, s)
        for label, (o, pool) in pools.items():
            if n > N and label != "total":
                continue
            r = ref["rows"][label]
            best, probe = r["reference"], r["probe"]
            x = values(sc, best, o)
            cache = {}
            for j, k in enumerate(pool):
                if n > N and k != probe:
                    continue
                y = values(sc, k, o)
                if label == "total":
                    cache[k] = y
                acc[label][j] += moments(x, y)
            if n in (*PREFIXES, end):
                records[label]["precision"][str(n)] = dict(
                    **estimate(acc[label][pool.index(probe)], n), seconds=clock() - start
                )
            if n == N:
                records[label]["scores"] = {str(k): estimate(stats, N) for k, stats in zip(pool, acc[label])}
            if label == "total" and n <= N:
                # Pair average policy values draw by draw, retaining repeated masks.
                means = {}
                for selector, fits in d["fits"].items():
                    for budget in fits[0]["rows"][o]:
                        means[selector, budget] = np.mean(
                            [cache[f["rows"][o][budget]["exhaustive"]["mask"]] for f in fits], axis=0
                        )
                for (selector, budget), a in means.items():
                    for name, b in (
                        ("legacy", means["M1", budget]),
                        ("6k", means[selector, "6000"]),
                        ("cover", cache[d["benchmarks"][selector]["highest cover"]]),
                    ):
                        key = f"{selector}-{budget}-{name}"
                        contrasts[key] = contrasts.get(key, 0) + moments(a, b)
    return dict(
        rows=records,
        contrasts={k: estimate(v, N) for k, v in contrasts.items()},
        seconds=clock() - start,
        peak=rss(),
    )


def evaluate(i):
    d = load_run(i)
    with inputs("default") as (_, s, j):
        *_, draw, _ = frozen(s, j, i)
        for m in models(i):
            r = cached(CACHE / f"reference-{i}-{m}.json", lambda: reference(d, m, draw))
            cached(CACHE / f"final-{i}-{m}.json", lambda: final(d, m, draw, r))
            print("evaluated", i, m, rss(), flush=True)


if __name__ == "__main__":
    parallel(evaluate)
