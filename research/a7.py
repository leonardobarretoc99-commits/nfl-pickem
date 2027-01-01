"""Offline A7 driver. Independent checkpoints by experiment, stage and seed."""
from time import perf_counter as clock
import sys

from .a56 import parallel, rss, cached
from .a7_design import CACHE, read, SCHEDULE, synthetic, setup, historical, controlled, invented
from .a7_search import draw, world, validation, discover, choose

MAIN = ["H17", "H18", "H4", "B", *[x for x in SCHEDULE if x not in ("pair", "tie")], "B18", "pair", "tie"]
SETTINGS = {
    "legacy": ("M1", 0, "F0"),
    "pooled": ("M2", 0, "F0"),
    "equal": ("M1", 0, "F1"),
    "shared": ("M1", 0, "F5"),
    "plus": ("M1", 0.02, "F0"),
    "minus": ("M1", -0.02, "F0"),
}


def design(name, setting="legacy", subset=None):
    i = 17 if name == "B" or name in SCHEDULE else int(name[1:])
    d = read(f"input-{i}")
    if name in SCHEDULE:
        d = synthetic(d, name)
    model, stress, law = SETTINGS[setting]
    c = setup(d, model, stress)
    if name in ("B", "B18"):
        rows = controlled(d, c)
    elif name in SCHEDULE:
        rows = invented(d, c, name)
    else:
        rows = historical(d, c, name in MAIN)
    if subset:
        rows = [r for r in rows if r["name"] in subset]
        if len(rows) != len(subset):
            raise ValueError("Unknown scenario")
    return d, c, rows, law


def frontier(name, r):
    return (
        (name == "H17" and r in ("actual", "S+1", "S-5"))
        or (name.startswith("grid") and r in ("+0/+0", "-1/+1", "+2/-4", "-3/-1", "second"))
        or (name in ("three", "last", "late") and r == "+0/-1")
    )


def training(c, rows, law, key, name):
    start = clock()
    bank = draw(c, 20000, key + [1, 0], law)
    fits = [discover(world(c, bank, r), frontier(name, r["name"])) for r in rows]
    del bank
    search = clock()
    for block in range(5):
        bank = draw(c, 10000, key + [2, block], law)
        for r, fit in zip(rows, fits):
            fit["v"] = fit.get("v", 0) + validation(world(c, bank, r), fit) / 5
        del bank
    for fit in fits:
        choose(fit, fit.pop("v"))
    return dict(
        fits=fits,
        key=key,
        labels=[r["name"] for r in rows],
        search=search - start,
        seconds=clock() - start,
        peak=rss(),
    )


def tasks():
    return [
        (name, "legacy", 0, None)
        for name in MAIN + [f"H{i}" for i in read("archive")["runs"] if f"H{i}" not in MAIN]
    ]


def label(task):
    name, setting, rep, _ = task
    return f"{name}-{setting}-{rep}"


def work(job):
    phase, task = job
    name, setting, rep, subset = task
    d, c, rows, law = design(name, setting, subset)
    base = MAIN.index(name) + 1 if name in MAIN else 100 + int(name[1:])
    key = [707, base, rep]
    tag = label(task)
    trained = cached(CACHE / f"fit-{tag}.json", lambda: training(c, rows, law, key, name))
    if trained["labels"] != [r["name"] for r in rows]:
        raise ValueError("Stale checkpoint")
    if phase == "fit":
        result = trained
    else:
        from .a7_eval import evaluate

        result = cached(CACHE / f"eval-{tag}.json", lambda: evaluate(task, d, c, rows, law, key, trained))
    print(phase, tag, len(rows), round(result["seconds"], 2), round(result["peak"]), flush=True)


def main(phase):
    if phase not in ("fit", "main", "confirm"):
        raise ValueError("Choose fit, main or confirm")
    jobs = tasks() if phase in ("main", "fit") else [tuple(x) for x in read("plan")]
    start = clock()
    parallel(work, [(phase, t) for t in jobs])
    elapsed = clock() - start
    cached(CACHE / f"time-{phase}.json", lambda: dict(seconds=elapsed, jobs=jobs))
    print(phase, elapsed)


if __name__ == "__main__":
    main(sys.argv[1])
