"""Deterministic fictional observations. No profile, database, provider or model calls."""
import argparse
from pathlib import Path
from random import Random
from time import perf_counter
from types import SimpleNamespace

from pickem.monitoring import Observation, MODELS, NEUTRAL
from pickem.monitor_report import render
from pickem.opponent_features import History


def synthetic(weeks=8, count=6, games=5):
    rng = Random(88)
    people = {i: {"name": f"Sample {i:02d}"} for i in range(1, count + 1)}
    rivals = {i: {"season": dict(rank=i, gap=3 - i, relevance=0.19 / i)} for i in people}
    teams = "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LAR MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS".split()
    history = History()
    rows = []
    for w in range(1, weeks + 1):
        for j in range(games):
            fav, dog = teams[j], teams[games + (j + w) % games]
            home = fav if (j + w) % 2 else dog
            spread = rng.choice([0, 2.5, 4, 7, 8, 12])
            public = rng.uniform(0.12, 0.94)
            cells = {}
            for pid in people:
                legacy = 0.8 * public + 0.11
                neutral = max(0.05, min(0.95, legacy + (0.11 if pid % 2 else -0.13)))
                p = max(0.03, min(0.97, neutral + (0.09 if j % 2 else -0.04)))
                actual = fav if rng.random() < p else dog
                cells[pid] = {"team": actual, "cell_state": "visible"}
                evidence = dict(
                    cutoff=f"2024-10-{w:02d}T12:00:00Z",
                    cover=[0.54, 0.44, 0.02],
                    pilot={"season": [1, 2]},
                    market_threshold=(spread + 1) * (1 if home == fav else -1),
                    reveal_state="revealed",
                )
                rows.append(
                    Observation(
                        w,
                        f"game-{w}-{j}",
                        pid,
                        fav,
                        dog,
                        home,
                        spread,
                        actual,
                        dict(zip((*MODELS, NEUTRAL), (public, legacy, p, neutral))),
                        0.98,
                        features={"rank": pid, "relative": 3 - pid},
                        evidence=evidence,
                    )
                )
            history.add(
                SimpleNamespace(
                    visibility="revealed",
                    cells=cells,
                    favorite=fav,
                    underdog=dog,
                    status="graded",
                    resolved_winner=rng.choice((fav, dog)),
                    spread=spread,
                ),
                people,
                public,
                home,
            )
    return rows, people, history, rivals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    data = synthetic(18, 47, 16) if args.full else synthetic()
    start = perf_counter()
    tables, graphs = render(
        "Synthetic league · fictional observations", *data, 0.05, [1], True, "Fictional season pilot."
    )
    print(
        f"{len(data[0])} observations · {perf_counter()-start:.3f}s · {len(tables.encode())} / {len(graphs.encode())} bytes"
    )
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "opponents-tables.md").write_text(tables)
        (args.output / "opponents-graphs.html").write_text(graphs)
