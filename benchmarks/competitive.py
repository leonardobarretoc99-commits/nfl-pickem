"""Synthetic timing. Use a fresh process for each peak RSS measurement."""
import argparse
import resource
import sys
from time import perf_counter

from benchmarks.search import synthetic
from pickem import target
from pickem.simulate import optimize, simulate


def run(mode, width, draws, search):
    common, starts = synthetic(width, 1)
    league, view, games, markets, field, future = common
    for pid, row in view.people.items():
        row["name"] = f"Entry {pid}"
    for game in games:
        game.cells[1] = {"team": None}
    options = dict(scope="weekly", objective="catch", training=6000, draws=draws,
                   seed=9345, search=search, id=1)
    inputs = view, field, games, games, {g.key: field.choices(g.national_fav) for g in games}
    data = dict(replay=dict(games=markets), future=future, games=[])
    if mode == "target":
        def measure():
            result = target.analyze(league, data, inputs, options)
            return result["searches"]["catch"]["count"]
    else:
        sc = simulate(*common, 6000, 9345, target=1)
        def measure():
            return optimize(sc, mode, starts, search=search)[2]
    t = perf_counter()
    count = measure()
    elapsed = perf_counter() - t
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024)
    print(mode, width, draws, search, count, f"{elapsed:.4f}s {rss:.1f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["catch", "total", "target"])
    parser.add_argument("--width", type=int, default=16)
    parser.add_argument("--draws", type=int, default=12000)
    parser.add_argument("--search", default="auto", choices=["auto", "coordinate", "exhaustive"])
    run(**vars(parser.parse_args()))
