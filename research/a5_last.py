"""High-precision Monday validation. All earlier games must have settled."""
import numpy as np
from pickem.opponent_relevance import payout
from .a56 import load, seed, current, clock, rss, read, save, cached, CACHE, parallel
from .a5 import stages
from .a6 import future


def last_bank(c, j, n, key):
    rng = np.random.default_rng(key + [1])
    made = rng.random((n, len(c.others))) < c.field.submitted[c.others]
    dog = rng.random(made.shape) >= c.models["M1"][j]
    tail = future(c, n, key, ["F0"])["F0"][0]
    return [(made & (dog == side), tail[:, 1:] - tail[:, :1]) for side in (0, 1)]


def extra(gaps, awards):
    # Gain for 1 hit instead of 0, including changes from tied rank intervals.
    tied = (gaps == 0).sum(axis=1)
    above = (gaps > 0).sum(axis=1)
    one = (gaps == 1).sum(axis=1)
    return payout(1 + above - one, 1 + above, awards) - payout(1 + above, 1 + above + tied, awards)


def incentive(c, j, gaps, bank):
    # Expected payout if taking the favorite minus taking the dog. A push cancels.
    before = c.before[1:] - c.before[0]
    value = 0
    for side, (earned, tail) in enumerate(bank):
        weekly = earned + gaps
        season = weekly + before + tail
        increment = extra(weekly, c.league.payout(c.view.week)) + extra(season, c.league.final)
        value += (-1) ** side * c.prices[j, side] * increment
    return value


def experiment(c):
    start = clock()
    end = stages(c)[-1]
    if end.night != "Monday" or len(end.opened) != 1 or len(end.done) != len(c.prices) - 1:
        raise ValueError("Requires one Monday game and all earlier outcomes known")
    j = end.opened[0]
    initial = read(f"{c.id}/M1-fit0.json")["selected"]["total"]["F0"]
    choice = (initial >> np.arange(len(c.prices))) & 1
    bank = last_bank(c, j, 50000, seed(c.id, "validation", 90))
    clusters = []
    for b in range(24):
        y, p = current(c, 8, seed(c.id, "outer", 90, b))
        ev = last_bank(c, j, 4096, seed(c.id, "check", 90, b))
        results = []
        for path, opp in zip(y, p):
            earned = (path[end.done, None] == opp[end.done]).sum(axis=0)
            ours = (choice[end.done] == path[end.done]).sum()
            gap = (c.base[1:] - c.base[0] + earned - ours).astype("i2")
            training = incentive(c, j, gap, bank)
            diff = incentive(c, j, gap, ev).mean()
            row = []
            for k in (4096, 50000):
                dog = int(training[:k].mean() < 0)
                row.extend([(int(choice[j]) - dog) * diff, int(choice[j] != dog)])
            results.append(row)
        clusters.append(np.mean(results, axis=0))
    return dict(
        mean=np.mean(clusters, axis=0).tolist(),
        clusters=np.array(clusters).tolist(),
        seconds=clock() - start,
        peak=rss(),
    )


def run(i):
    d = cached(CACHE / str(i) / "last.json", lambda: experiment(load(i)))
    print(i, d["mean"], round(d["seconds"], 1), d["peak"], flush=True)


if __name__ == "__main__":
    t = clock()
    parallel(run, [i for i in read("index.json")["ids"] if i < 1000])
    save(CACHE / "last.json", dict(seconds=clock() - t))
