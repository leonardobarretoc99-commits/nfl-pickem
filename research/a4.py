"""Offline A4 orchestrator. Search checkpoints precede any holdout access."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
from time import perf_counter as clock
import numpy as np

from .a1 import inputs, rss, save
from .a2 import cached
from .a3_eval import choose
from .a4_engine import GOALS, Paths, exhaustive, stream, UNKNOWN
from .a4_pilot import CACHE
from .a4_design import design, inventory, frozen, MODELS

REPS = 3
WORLDS = 4
BLOCK = 10000


def key(policy):
    data = hashlib.sha256(policy.favorite.tobytes() + policy.submit.tobytes())
    data.update(repr((policy.counts, policy.equal)).encode())
    return data.hexdigest()


def select(c, policies, rep):
    start = clock()
    paths = Paths(c, 20000, stream(c.id, "search", rep))
    pools = {name: exhaustive(paths.draw(p)) for name, p in policies.items()}
    del paths
    search = clock() - start
    totals = {name: {g: {m: 0.0 for m in pool} for g, pool in row.items()} for name, row in pools.items()}
    for block in range(5):
        paths = Paths(c, BLOCK, stream(c.id, "validation", rep, block))
        for name, p in policies.items():
            sc = paths.draw(p)
            for g, scores in totals[name].items():
                for mask in scores:
                    scores[mask] += float(sc.values(sc.hits(mask), g).mean()) / 5
        del paths
    selected = {
        name: {g: choose(scores, scores) for g, scores in row.items()} for name, row in totals.items()
    }
    return dict(
        search=search,
        validation=clock() - start - search,
        peak=rss(),
        pools=pools,
        validation_ev=totals,
        selected=selected,
    )


def metrics(sc, masks):
    hits = np.array([sc.hits(m) for m in masks])
    ix = np.arange(len(sc.outcomes)), hits
    w, s = (sc.objective_table(g)[ix] for g in GOALS[:2])
    values = [w, s, w + s + sc.future_weekly, sc.weekly_first[ix], sc.season_first[ix]]
    for scope in GOALS[:2]:
        values.append(sc.paid_rank(None, scope)[ix])
    values.append(hits + sc.invested)
    return np.array([v.mean(axis=1) for v in values]), np.array([v @ v.T for v in values[:3]])


def summarize(raw, masks, blocks):
    means = np.array(raw["means"]) / blocks
    n = blocks * BLOCK
    # Covariance of the vector of paired sample means.
    cov = (np.array(raw["cross"]) / n - means[:3, :, None] * means[:3, None, :]) / (n - 1)
    return dict(masks=masks, means=means.tolist(), cov=cov.tolist(), n=n)


def metadata(c):
    state = {
        g: {k: v for k, v in d.items() if k not in ("ahead", "probability")} for g, d in c.state.items()
    }
    relevant = (c.state["season"]["probability"] >= 0.025) | c.state["season"]["ahead"]
    if not relevant.any():
        relevant = c.state["weekly"]["probability"] >= 0.025
    disagreement = abs(c.models["M1"] - c.models["M2"])[:, relevant]
    return dict(
        id=c.id,
        week=c.view.week,
        at=c.at,
        revision=c.revision,
        timing=c.timing,
        games=[[g.favorite, g.underdog] for g in c.games],
        filled=c.filled,
        pending=[i for i, y in enumerate(c.labels) if UNKNOWN in y],
        blanks=int((c.labels == -1).sum()),
        state=state,
        disagreement=float(disagreement.mean()) if disagreement.size else None,
        relevant=int(relevant.sum()),
        remaining=sum(n for _, n in c.future),
        catchable=state["weekly"]["deficit"] <= len(c.games),
    )


def run(i):
    t = clock()
    c = frozen(i)
    policies, info = design(c, worlds=WORLDS)
    meta = metadata(c)
    unique, alias, lookup = {}, {}, {}
    for name, p in policies.items():
        alias[name] = lookup.setdefault(key(p), name)
        unique[alias[name]] = p
    fingerprint = hashlib.sha256(
        repr(
            (
                meta,
                info,
                list(lookup),
                alias,
                c.refs,
                c.prices.tolist(),
                c.future,
                c.league,
                c.view.before,
                c.field.accuracy.tolist(),
                REPS,
                BLOCK,
            )
        ).encode()
    ).hexdigest()
    folder = CACHE / f"{i}-{fingerprint[:16]}"
    folder.mkdir(mode=0o700, exist_ok=True)
    if (folder / "result.json").exists():
        return str(folder)
    print(i, "start", len(unique), "policies", meta["pending"], flush=True)
    records = []
    for rep in range(REPS):
        result = cached(folder / f"fit-{rep}.json", lambda: select(c, unique, rep))
        records.append(result)
        print(i, "rep", rep, round(result["search"] + result["validation"], 1), rss(), flush=True)
    picks = {g: {m: [r["selected"][alias[m]][g] for r in records] for m in policies} for g in GOALS}
    for row in picks.values():
        row.update({m: [v] * REPS for m, v in c.refs.items()})
        row["random"] = [
            int(np.random.default_rng(stream(i, "design", r, component=4)).integers(1 << len(c.games)))
            for r in range(REPS)
        ]
    worlds = [m for m in ("O4", *MODELS, "O2") if m in policies]
    worlds.extend(m for m in policies if m.startswith("full"))
    results = {}
    env_time = 0
    for world in worlds:
        if world.startswith("full"):
            names = ["M2", world, world.replace("full", "counts")]
        elif world == "O4":
            names = [m for m in picks["total"] if not m.startswith(("full", "counts"))]
        else:
            names = [
                m
                for m in picks["total"]
                if m in (*MODELS, "O2", "O4", *c.refs, "random") or m.startswith("equal")
            ]
        masks = sorted({x for row in picks.values() for m in names for x in row[m]})
        results[world] = dict(masks=masks, names=names)
    # Shared holdout paths across worlds. Extra draws only in the revealed environment.
    for part in range(5):
        todo = [m for m in worlds if (not part or m == "O4") and not (folder / f"{m}-{part}.json").exists()]
        if not todo:
            continue
        start = clock()
        sums = {m: [0, 0] for m in todo}
        for j in range(10):
            paths = Paths(c, BLOCK, stream(i, "final", block=10 * part + j))
            for m in todo:
                a, b = metrics(paths.draw(policies[m]), results[m]["masks"])
                sums[m][0] += a
                sums[m][1] += b
            del paths
        for m, (a, b) in sums.items():
            save(folder / f"{m}-{part}.json", dict(means=a.tolist(), cross=b.tolist()))
        env_time += clock() - start
        print(i, "holdout", part, round(clock() - start, 1), rss(), flush=True)
    for m, row in results.items():
        parts = 5 if m == "O4" else 1
        blocks = [json.loads((folder / f"{m}-{part}.json").read_text()) for part in range(parts)]
        raw = {k: np.sum([b[k] for b in blocks], axis=0) for k in ("means", "cross")}
        row.update(summarize(raw, row["masks"], 10 * parts))
    save(
        folder / "result.json",
        dict(
            **meta,
            info=info,
            picks=picks,
            worlds=results,
            fit=[{k: r[k] for k in ("search", "validation", "peak")} for r in records],
            wall=clock() - t,
            evaluation=env_time,
            peak=rss(),
            unique=len(unique),
            fingerprint=fingerprint,
        ),
    )
    return str(folder)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    pilot = json.loads((CACHE / "pilot.json").read_text())
    t = clock()
    with inputs("default") as (_, s, _):
        rows, excluded = inventory(s)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        paths = list(pool.map(run, sorted(rows)))
    save(
        CACHE / "index.json",
        dict(excluded=excluded, paths=paths, pilot=pilot, workers=args.workers, wall=clock() - t),
    )


if __name__ == "__main__":
    main()
