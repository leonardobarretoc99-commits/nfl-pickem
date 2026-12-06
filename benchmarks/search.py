"""Synthetic search and sample-size experiments. Run with python -m benchmarks.search."""
import argparse
import csv
import platform
import resource
import sys
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from pickem.decision import baselines
from pickem.domain import League
from pickem.opponents import Field
from pickem.simulate import packed_exhaustive, paired, simulate


def synthetic(width, state):
    rng = np.random.default_rng(321 + state)
    pids = list(range(48))
    league = League(2024, 1, "Synthetic", 0, len(pids), 18, (6, 4, 2, 1), 5,
                    (2400, 1200), (7200, 3600))
    week = (4, 13, 18)[state]
    prior = rng.integers(45, 70, len(pids)) + week * 4
    prior[0] = np.percentile(prior, (30, 82, 98)[state])
    view = SimpleNamespace(week=week, before=dict(zip(pids, prior)), people={
        pid: {"points": int(rng.integers(0, (2, 4, 3)[state]))} for pid in pids
    })
    favorite = rng.uniform(0.51, 0.71, len(pids))
    field = Field(pids, rng.uniform(0.87, 1, len(pids)), favorite,
                  rng.uniform(0.48, 0.55, len(pids)), 0.60, 0.08,
                  rng.normal(0, 0.27, len(pids)), 0, 0)
    games, markets = [], {}
    for index in range(width):
        public = rng.uniform(0.36, (0.75, 0.94, 0.85)[state])
        cover = rng.uniform((0.43, 0.38, 0.45)[state], (0.60, 0.65, 0.58)[state])
        push = rng.choice([0, 0, 0.035, 0.07])
        threshold = rng.choice([3, 3.5, 5.5, 7])
        market_threshold = threshold + rng.choice([-1, 0, 1])
        games.append(SimpleNamespace(key=index, status="upcoming", favorite="F", underdog="D",
                                     national_fav=public, home_threshold=threshold,
                                     cells={0: {"team": rng.choice(["F", "D"])}}))
        markets[index] = {"probabilities": [cover, 1 - cover - push, push],
                          "market_home_threshold": market_threshold, "home": "F"}
    future = [(w, 14 if w <= 18 else league.playoff_games[w - 19])
              for w in range(week + 1, league.periods + 1)]
    masks = list(baselines(games, markets, field, 0).values())
    return (league, view, games, markets, field, future), masks


def reference_search(scenarios, starts, mode):
    """Original per-mask scoring and single-switch search, plus a two-switch experiment."""
    width = scenarios.outcomes.shape[1]
    cache = {}

    def score(mask):
        if mask not in cache:
            cache[mask] = scenarios.values(scenarios.hits(mask), "total").mean()
        return cache[mask]

    if mode == "legacy exhaustive":
        winner = max(range(1 << width), key=score)
    else:
        steps = [1 << i for i in range(width)]

        def climb(mask, moves):
            while True:
                best = max((mask, *(mask ^ move for move in moves)), key=score)
                if best == mask:
                    return mask
                mask = best

        winner = max((climb(mask, steps) for mask in dict.fromkeys(starts)), key=score)
        if mode == "two-switch":
            moves = steps + [step | other for j, step in enumerate(steps) for other in steps[:j]]
            winner = climb(winner, moves)
    return winner, len(cache)


def search_trials(writer, widths, include_legacy):
    writer.writerow(("games", "state", "seed", "method", "candidates", "build_s", "search_s",
                     "train_EV", "train_gap", "holdout_EV", "holdout_gap", "holdout_gap_SE"))
    for width in widths:
        for state, seed in ((0, 27), (1, 83), (2, 131)):
            fixture, starts = synthetic(width, state)
            start = perf_counter()
            training = simulate(*fixture, 6000, seed)
            build = perf_counter() - start
            holdout = simulate(*fixture, 24000, seed + 1)

            def values(scenarios, mask):
                return scenarios.values(scenarios.hits(mask), "total")

            start = perf_counter()
            exact, _, count = packed_exhaustive(training, "total")
            exact_time = perf_counter() - start
            exact_train, exact_test = values(training, exact).mean(), values(holdout, exact)
            methods = ["coordinate", "two-switch"]
            if include_legacy and state == 1:
                methods.append("legacy exhaustive")
            results = [("packed exhaustive", exact, count, exact_time)]
            for method in methods:
                start = perf_counter()
                chosen, count = reference_search(training, starts, method)
                results.append((method, chosen, count, perf_counter() - start))
            for method, chosen, count, seconds in results:
                train = values(training, chosen).mean()
                test = values(holdout, chosen)
                gap = paired(exact_test, test)
                writer.writerow((width, state, seed, method, count, f"{build:.3f}", f"{seconds:.3f}",
                                 f"{train:.3f}", f"{exact_train - train:.3f}", f"{test.mean():.3f}",
                                 f"{gap['difference']:.3f}", f"{gap['mc_se']:.3f}"))
            sys.stdout.flush()


def sample_trials(writer):
    writer.writerow(("games", "state", "seed", "train_n", "mask", "build_s", "search_s",
                     "train_EV", "ev_6000", "ev_12000", "ev_36000", "se_vs_highest_6000",
                     "se_vs_highest_12000", "se_vs_highest_36000"))
    for width, state in [(13, 0), (13, 1), (16, 2)]:
        fixture, starts = synthetic(width, state)
        evaluation = simulate(*fixture, 36000, 92631 + state)
        reference = evaluation.values(evaluation.hits(starts[0]), "total")
        for seed in (27, 83, 131):
            for n in (6000, 12000, 20000):
                start = perf_counter()
                training = simulate(*fixture, n, seed)
                build = perf_counter() - start
                start = perf_counter()
                chosen, _, _ = packed_exhaustive(training, "total")
                search = perf_counter() - start
                train = training.values(training.hits(chosen), "total").mean()
                vals = evaluation.values(evaluation.hits(chosen), "total")
                sizes = (6000, 12000, 36000)
                writer.writerow((width, state, seed, n, chosen, f"{build:.3f}", f"{search:.3f}", f"{train:.3f}",
                                 *(f"{vals[:m].mean():.3f}" for m in sizes),
                                 *(f"{paired(vals[:m], reference[:m])['mc_se']:.3f}" for m in sizes)))
                sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=("search", "samples"))
    parser.add_argument("--games", nargs="+", type=int, choices=range(11, 17), default=range(11, 17))
    parser.add_argument("--legacy-exhaustive", action="store_true")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    if args.experiment == "search":
        search_trials(writer, args.games, args.legacy_exhaustive)
    else:
        sample_trials(writer)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mib = rss / (1024 ** (2 if sys.platform == "darwin" else 1))
    print(f"{platform.machine()} Python {platform.python_version()} NumPy {np.__version__} · "
          f"process peak RSS {mib:.1f} MiB", file=sys.stderr)


if __name__ == "__main__":
    main()
