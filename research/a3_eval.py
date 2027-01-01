"""Validate, freeze references and only then evaluate A3 policies."""
import json
from itertools import combinations
from statistics import mean
from time import perf_counter as clock
import numpy as np
from .a3 import CACHE, MODELS, archive, cached, candidates, goals, inputs, replay, reps, rss, seed, parallel
from .a2_eval import moments, estimate, values


def read(name):
    return json.loads((CACHE / name).read_text())


def choose(ids, scores):
    return min(ids, key=lambda x: (-scores[x], x))


def pool(entries, o, k, bench=()):
    raw = [x for e in entries for x, v in e["rows"][o]["top"][:k]] + list(bench)
    start = clock()
    masks = sorted(set(raw))
    elapsed = clock() - start
    h = [(a ^ b).bit_count() for a, b in combinations(masks, 2)]
    first = [e["rows"][o]["top"][0][0] for e in entries]
    fit = [v for e in entries for _, v in e["rows"][o]["top"][:k]]
    return dict(
        raw=len(raw),
        ids=masks,
        hamming=mean(h) if h else 0,
        duplicates=len(first) - len(set(first)),
        spread=max(fit) - min(fit),
        dedup=elapsed,
        generation=sum(e["generation"] for e in entries),
        scoring=sum(e["rows"][o]["scoring"] for e in entries),
        retention=sum(e["rows"][o]["retention"] for e in entries) if k > 1 else 0,
    )


def methods(d, o, bench):
    a = d["1x20000"]
    result = {"A": pool(a, o, 1)}
    for n, key in ((2, "2x10000"), (4, "4x5000")):
        result[f"B{n}"] = pool(d[key], o, 1)
        result[f"D{n}"] = pool(d[key], o, 3)
    for k in (3, 5, 10, 20):
        result[f"C{k}"] = pool(a, o, k)
    result["C5+"] = pool(a, o, 5, bench)
    for n in (30000, 50000):
        if f"1x{n}" in d:
            result[f"E{n//1000}"] = pool(d[f"1x{n}"], o, 1)
    return result


def batches(i, stage, k, end):
    for j in range(end // 5000):
        yield seed(i, stage, k, j), 5000, (j + 1) * 5000


def cost(p):
    return sum(p[k] for k in ("generation", "scoring", "retention", "dedup", "validation", "selection"))


def select(i, m, k, d, draw, bench):
    sizes = (25000, 50000, 100000) if i in (4, 7, 16) else (50000,)
    policies = {o: methods(d, o, bench.values()) for o in goals(i)}
    scores = {o: {x: 0.0 for p in ps.values() for x in p["ids"]} for o, ps in policies.items()}
    times = {o: dict.fromkeys(xs, 0.0) for o, xs in scores.items()}
    results = {o: {} for o in policies}
    gen = 0
    for stream, n, total in batches(i, "validation", k, max(sizes)):
        t = clock()
        sc = draw(m, n, stream)
        gen += clock() - t
        for o, xs in scores.items():
            for x in xs:
                t = clock()
                xs[x] += float(values(sc, x, o).sum())
                times[o][x] += clock() - t
            if total not in sizes:
                continue
            for name, p in policies[o].items():
                validate = name[0] not in "AE"
                if total != 50000 and not validate:
                    continue
                t = clock()
                winner = choose(p["ids"], xs) if validate else p["ids"][0]
                elapsed = clock() - t
                vals = [xs[x] / total for x in p["ids"]]
                item = dict(
                    **p,
                    mask=winner,
                    budget=total if validate else 0,
                    valid=xs[winner] / total,
                    validation=gen + sum(times[o][x] for x in p["ids"]) if validate else 0,
                    selection=elapsed if validate else 0,
                    range=max(vals) - min(vals),
                    scores=vals,
                )
                item["seconds"] = cost(item)
                results[o][name if total == 50000 else f"{name}@{total//1000}"] = item
        del sc
    return dict(rows=results, seeds=[s for s, _, _ in batches(i, "validation", k, max(sizes))], peak=rss())


def validation(job):
    i, m = job
    d = archive()[i]
    with inputs("default") as (_, s, j):
        draw = replay(i, s, j, d)
        for k in range(reps(i)):
            fit = read(f"search-{i}-{m}-{k}.json")
            cached(
                CACHE / f"select-{i}-{m}-{k}.json",
                lambda: select(i, m, k, fit["searches"], draw, d["benchmarks"][m]),
            )
        print("validated", i, m, rss(), flush=True)


def selections(i, fold):
    return {
        m: {str(k): read(f"select-{i}-{m}-{k}.json") for k in range(reps(i)) if int(k >= reps(i) - 2) == fold}
        for m in MODELS
    }


def universe(d, selected):
    return {
        o: sorted(
            set(candidates(d, o)).union(
                x
                for runs in selected.values()
                for r in runs.values()
                for p in r["rows"][o].values()
                for x in p["ids"]
            )
        )
        for o in goals(d["run"])
    }


def reference(i, m, fold, draw, pools):
    start = clock()
    scores = {o: {x: 0.0 for x in xs} for o, xs in pools.items()}
    streams = []
    for stream, n, total in batches(i, "reference", fold, 100000):
        streams.append(stream)
        sc = draw(m, n, stream)
        for o, xs in scores.items():
            for x in xs:
                xs[x] += float(values(sc, x, o).sum()) / 100000
    return dict(
        seeds=streams,
        seconds=clock() - start,
        scores=scores,
        refs={o: choose(xs, xs) for o, xs in scores.items()},
    )


def paired(stats, n=100000):
    a = estimate(stats, n)
    return dict(delta=a["regret"], se=a["se"], lo=a["lo"], hi=a["hi"])


def final(i, m, fold, draw, selected, ref):
    start = clock()
    streams = []
    metrics = {}
    sums = {}
    evaluated = 0
    for stream, n, total in batches(i, "final", fold, 100000):
        evaluated += n
        streams.append(stream)
        sc = draw(m, n, stream)
        masks = {int(x) for xs in ref["scores"].values() for x in xs}
        hits = {x: sc.hits(x) for x in masks}
        for x, h in hits.items():
            row = sc.summarize(h)
            for key in ("weekly-prize", "season-prize"):
                row[key] = float(sc.values(h, key).mean())
            acc = metrics.setdefault(x, dict.fromkeys(row, 0.0))
            for key, v in row.items():
                acc[key] += v * n
        for o, xs in ref["scores"].items():
            vals = {int(x): sc.values(hits[int(x)], o) for x in xs}
            acc = sums.setdefault(o, {})

            def add(key, a, b):
                acc[key] = acc.get(key, 0) + moments(a, b)

            for x in vals:
                add(f"ref/{x}", vals[ref["refs"][o]], vals[x])
            pairs = set()
            for runs in selected.values():
                for run in runs.values():
                    ps = run["rows"][o]
                    for p in ps.values():
                        pairs.add((p["mask"], ps["A"]["mask"]))
            for x, y in pairs:
                add(f"{x}/{y}", vals[x], vals[y])

            def avg(model, name):
                return np.mean([vals[r["rows"][o][name]["mask"]] for r in selected[model].values()], axis=0)

            for name in next(iter(selected[m].values()))["rows"][o]:
                add("mean/" + name, avg(m, name), avg(m, "A"))
                add("switch/" + name, avg("M2", name), avg("M1", name))
    return dict(
        seeds=streams,
        metrics={x: {key: v / evaluated for key, v in row.items()} for x, row in metrics.items()},
        seconds=clock() - start,
        peak=rss(),
        effects={o: {key: paired(v, evaluated) for key, v in rows.items()} for o, rows in sums.items()},
    )


def evaluate(job):
    i, m = job
    d = archive()[i]
    with inputs("default") as (_, s, j):
        draw = replay(i, s, j, d)
        for fold in (0, 1):
            selected = selections(i, fold)
            ref = cached(
                CACHE / f"ref-{i}-{m}-{fold}.json", lambda: reference(i, m, fold, draw, universe(d, selected))
            )
            cached(CACHE / f"final-{i}-{m}-{fold}.json", lambda: final(i, m, fold, draw, selected, ref))
            print("final", i, m, fold, rss(), flush=True)


if __name__ == "__main__":
    parallel(validation)
    parallel(evaluate)
