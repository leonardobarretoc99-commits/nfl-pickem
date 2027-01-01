"""Synthetic sensitivity and incremental cost, excluding ATS work and I/O."""
import time
import tracemalloc
import numpy as np
from pickem.weekly_scores import sample, rank
from pickem.tiebreak import distribution


def trial(seed, n):
    rng = np.random.default_rng(seed)
    history = [(h, a, 3, 44) for h in range(7, 41) for a in range(7, 41)]
    outcomes = rng.integers(2, size=(16, n), dtype=np.int8)
    # Opposite picks in every game, equal initial points and winner-take-all.
    tied = outcomes.sum(axis=0) == 8

    def run():
        scores = {}
        for i, y in enumerate(outcomes):
            model = distribution(history, 3.5, 40 + i % 10, 0.5, 3.5, [0.5, 0.5, 0])
            scores[2 * i], scores[2 * i + 1] = sample(model, y, rng).T
        return rank(scores, tied)

    start = time.perf_counter()
    rows = run()
    elapsed = time.perf_counter() - start
    if seed == 0:
        tracemalloc.start()
        run()
        print("Seconds, peak bytes", elapsed, tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
    return [int(max(row, key=lambda r: r["conditional"])["team"] != row[0]["team"]) for row in rows.values()]


if __name__ == "__main__":
    print("Changed leaders across ten seeds", np.sum([trial(i, 100000) for i in range(10)], axis=0))
