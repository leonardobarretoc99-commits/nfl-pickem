"""Check the research accelerator against the released shortlists on identical paths."""
from time import perf_counter
from types import SimpleNamespace
from zipfile import ZipFile
from tempfile import TemporaryDirectory
import subprocess
import sys
from pathlib import Path
import numpy as np
from .a1 import ROOT, inputs, rss, save, CASES
from .impact import reconstruct
from .a4_engine import Paths, Policy, exhaustive, stream, GOALS

CACHE = ROOT / ".a4-v1"


def released(directory):
    path = Path(directory) / "release.zip"
    subprocess.run(["git", "archive", "--format=zip", "-o", str(path), "v0.9.0", "pickem"], check=True)
    with ZipFile(path) as z:
        z.extractall(directory)
    (Path(directory) / "pickem").rename(Path(directory) / "_a4_release")
    sys.path.insert(0, directory)
    try:
        from _a4_release.simulate import shortlist

        return shortlist
    finally:
        sys.path.pop(0)


def pilot():
    CACHE.mkdir(mode=0o700, exist_ok=True)
    with TemporaryDirectory() as tmp, inputs("default") as (p, s, j):
        shortlist = released(tmp)
        row = s.query(
            "select * from model_runs where id=? and season=? and league_id=?", (max(CASES), *s.identity)
        )[0]
        view, games, field, prices, future, models, *_ = reconstruct(s, j, row)
        own = field.pids.index(p.league.my_pick_set)
        others = [k for k in range(len(field.pids)) if k != own]
        case = SimpleNamespace(
            view=view,
            field=field,
            league=p.league,
            own=own,
            others=others,
            prices=np.array([prices[g.key]["probabilities"] for g in games]),
            future=future,
        )
        fav = np.array([models["M1"][g.key][others] for g in games])
        policy = Policy(fav, np.broadcast_to(field.submitted[others], fav.shape))
        t = perf_counter()
        paths = Paths(case, 20000, stream(row["id"], "pilot"))
        a = perf_counter()
        sc = paths.draw(policy)
        b = perf_counter()
        scores = exhaustive(sc)
        c = perf_counter()
        print("generation, draw, scoring, peak MiB", a - t, b - a, c - b, rss(), flush=True)
        for goal in GOALS:
            top, count = shortlist(sc, goal, 10)
            assert count == 2 ** len(games) and list(scores[goal]) == [m for m, _ in top]
            np.testing.assert_allclose(list(scores[goal].values()), [v for _, v in top], rtol=1e-10)
        stats = dict(
            generation=a - t,
            draw=b - a,
            scoring=c - b,
            released=perf_counter() - c,
            width=len(games),
            peak=rss(),
            draws=20000,
        )
        print(stats, flush=True)
        save(CACHE / "pilot.json", stats)


if __name__ == "__main__":
    pilot()
