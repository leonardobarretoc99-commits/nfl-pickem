"""Synthetic competitive reports and separate analysis timings."""
from pathlib import Path
from types import SimpleNamespace
from time import perf_counter
from .search import synthetic
from .refinement import peak_mib
from pickem.competitive import compare, render
from pickem.simulate import simulate


def study(width=4, gap=1, weekly=0, draws=3000, frontier=True):
    common, _ = synthetic(width, 2)
    league, v, games, prices, field, future = common
    for i in field.pids:
        v.people[i].update(name=f"Entry {i}", points=0 if width == 16 else max(0, 7 - i))
        v.before[i] = 110 - i // 2 - v.people[i]["points"]
    v.people[0]["points"] = 0 if width == 16 else 6 + weekly
    v.before[0] = 110 + gap - v.people[0]["points"]
    if gap == -20:
        v.before[0] += 20
        v.before[1] += 20
    for i, g in enumerate(games):
        g.favorite, g.underdog = f"F{i}", f"D{i}"
        g.cells[0]["team"] = g.favorite
        prices[i]["home"] = g.favorite
    args = SimpleNamespace(
        seed=12,
        relevance_threshold=0.05,
        optimization_simulations=draws,
        optimization_mode="consolidated",
        validation_simulations=draws,
    )
    start = perf_counter()
    cap = {}
    bank = simulate(*common, draws, 13, capture=cap)
    base = perf_counter()
    from pickem.decision import select_slate, baselines

    mask = select_slate(
        common, {}, baselines(games, prices, field, 0), "total", 12, (draws, "exhaustive", None), 10, draws
    )[0]
    end = perf_counter()
    result = compare(common, games, None, args, mask, bank, cap, frontier, 2 if frontier else None)
    print(
        width,
        frontier,
        "evaluation",
        base - start,
        "ordinary selection",
        end - base,
        "added",
        perf_counter() - end,
        "MiB",
        peak_mib(),
        flush=True,
    )
    return result


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        study(16, draws=6000, frontier=sys.argv[1] == "frontier")
    else:
        examples = []
        for title, gap, w in [
            ("Small lead", 1, 1),
            ("Weekly chase", 0, -1),
            ("Conflicting opportunities", 2, -2),
            ("Contest second", -20, 0),
        ]:
            examples.append("## " + title + "\n\n" + render(study(4, gap, w)))
        Path("docs/examples/competitive.md").write_text("# Synthetic positions\n\n" + "\n".join(examples).rstrip() + "\n")
