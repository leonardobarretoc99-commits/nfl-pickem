"""Time a synthetic 48-entry decision in a fresh process per width and configuration."""
import argparse
import csv
import platform
import resource
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from benchmarks.search import synthetic
from pickem import decision
from pickem.domain import utc


CONFIGURATIONS = {
    "original": ("single", 6_000, 12_000),
    "single": ("single", 20_000, 100_000),
    "consolidated": ("consolidated", 20_000, 100_000),
}


def peak_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024)


def measure(width, configuration):
    mode, optimization, evaluation = CONFIGURATIONS[configuration]
    (league, view, games, prices, field, future), _ = synthetic(width, 1)
    clock = utc("2024-11-26T12:00:00Z")
    view.schedule = view.group = view.performance = dict(id=1, observed_at=clock.isoformat())
    view.distribution = None
    view.cumulative = view.people
    view.issues = []
    view.games = games
    view.people[0]["yahoo_rank"] = 1
    for game in games:
        game.closes = "2024-11-28T18:00:00Z"
        cover = prices[game.key]["probabilities"][0]
        prices[game.key]["favorite_cover_range"] = (cover - .02, cover + .02)

    # Record cumulative high-water marks at each stage boundary, including scorer allocations.
    boundaries = []
    simulate = decision.simulate

    def sample(*args, **kwargs):
        boundaries.append(peak_mib())
        return simulate(*args, **kwargs)

    with patch.multiple(decision, train=lambda *_: field, fit_from_store=lambda *_: None,
                        at_yahoo=lambda market, game, *args: prices[game.key],
                        future_periods=lambda *_: future, simulate=sample):
        start = perf_counter()
        result, _ = decision.evaluate_slate(
            SimpleNamespace(league=league), view, games, games, [], {}, clock, "total", evaluation, 9345,
            "live", optimization_simulations=optimization, optimization_mode=mode)
        total = perf_counter() - start
    d = result["optimization"]
    assert d["evaluated"] == 1 << width
    # The first stress draw starts after all independent candidate and benchmark scoring.
    search_peak, validation_peak, final_peak = (boundaries[1:4] if mode == "consolidated"
                                                 else (boundaries[1], None, boundaries[2]))
    metrics = [d["optimization_seconds"], d["validation_seconds"], d["evaluation_seconds"], total,
               search_peak, validation_peak, final_peak, peak_mib()]
    csv.writer(sys.stdout).writerow([width, configuration, d["evaluated"],
                                     *(f"{v:.3f}" if v is not None else "" for v in metrics)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, choices=(2, 8, 12, 16))
    parser.add_argument("--configuration", choices=CONFIGURATIONS)
    args = parser.parse_args()
    if args.width and args.configuration:
        measure(args.width, args.configuration)
        return
    print(platform.machine(), platform.python_version(), np.__version__, file=sys.stderr)
    print("games,configuration,slates,optimization_s,validation_s,evaluation_s,total_s,"
          "search_peak_mib,validation_peak_mib,final_peak_mib,process_peak_mib", flush=True)
    for width in (2, 8, 12, 16):
        for configuration in CONFIGURATIONS:
            subprocess.run([sys.executable, "-m", "benchmarks.refinement", "--width", str(width),
                            "--configuration", configuration], check=True)


if __name__ == "__main__":
    main()
