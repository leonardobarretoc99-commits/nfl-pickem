import itertools
import unittest

import numpy as np

from pickem.decision import benchmark_comparison, search_simulations
from pickem.domain import DataError
from pickem.reports import decision_warnings
from pickem.simulate import Scenarios, optimize, packed_exhaustive, resolve_search


class SearchTests(unittest.TestCase):
    def test_exhaustive_against_independent_enumeration(self):
        rng = np.random.default_rng(19)
        draws, width = 79, 7  # More than one batch, including a batch boundary.
        outcomes = rng.integers(0, 3, size=(draws, width), dtype=np.int8)
        tables = [rng.random((draws, width + 1)) for _ in range(4)]
        invested = rng.integers(0, 4, size=draws)
        later = rng.random(draws)
        scenarios = Scenarios(outcomes, invested, *tables, *([None] * 4), later, (2200, 1100), (6500, 3000))

        def brute_score(slate, objective):
            values = []
            for draw, winners in enumerate(outcomes):
                hits = sum(pick == winner for pick, winner in zip(slate, winners))
                weekly = 2200 * tables[0][draw, hits] + 1100 * tables[1][draw, hits]
                season = 6500 * tables[2][draw, hits] + 3000 * tables[3][draw, hits]
                values.append({"accuracy": invested[draw] + hits, "weekly": weekly, "season": season,
                               "total": weekly + season + later[draw]}[objective])
            return sum(values) / len(values)

        for objective in ("accuracy", "weekly", "season", "total"):
            with self.subTest(objective=objective):
                slates = [tuple(reversed(bits)) for bits in itertools.product((0, 1), repeat=width)]
                best = max(slates, key=lambda slate: brute_score(slate, objective))
                mask = sum(bit << i for i, bit in enumerate(best))
                self.assertEqual(packed_exhaustive(scenarios, objective), (mask, "exhaustive", 1 << width))
                self.assertEqual(optimize(scenarios, objective, [3], search="exhaustive")[0], mask)
                self.assertAlmostEqual(scenarios.values(scenarios.hits(mask), objective).mean(),
                                       brute_score(best, objective))

    def test_sixteen_bit_masks_pushes_and_tie_break(self):
        outcomes = np.array([[1] * 15 + [2]], dtype=np.int8)
        scenarios = Scenarios(outcomes, np.zeros(1), *([None] * 8), None, (0, 0), (0, 0))
        # The top bit is a push. Changing it cannot improve the objective.
        self.assertEqual(packed_exhaustive(scenarios, "accuracy"), (32767, "exhaustive", 65536))

    def test_coordinate_can_stop_at_a_tied_single_switch_neighborhood(self):
        outcomes = np.array([[1, 1]], dtype=np.int8)
        zero = np.zeros((1, 3))
        scenarios = Scenarios(outcomes, np.zeros(1), np.array([[0, 0, 1]]), zero, zero, zero,
                              *([None] * 4), np.zeros(1), (100, 0), (0, 0))
        self.assertEqual(optimize(scenarios, "weekly", [0], search="coordinate"),
                         (0, "multi-start coordinate search", 3))
        self.assertEqual(optimize(scenarios, "weekly", [0]), (3, "exhaustive", 4))

    def test_method_and_work_limits(self):
        self.assertEqual(resolve_search(16, 6000, "auto"), "exhaustive")
        self.assertEqual(resolve_search(16, 20_000, "auto"), "exhaustive")
        self.assertEqual(resolve_search(16, 20_001, "auto"), "coordinate")
        self.assertEqual(resolve_search(16, 20_000, "exhaustive"), "exhaustive")
        self.assertEqual(resolve_search(17, 1000, "auto"), "coordinate")
        self.assertEqual(resolve_search(10, 1000, "coordinate"), "coordinate")
        self.assertEqual(search_simulations(13, "weekly", "auto", 20000), 20000)
        self.assertEqual(search_simulations(13, "total", "auto", None), 20_000)
        self.assertEqual(search_simulations(13, "accuracy", "exhaustive", None), 0)
        with self.assertRaisesRegex(DataError, "slate-simulation pairs"):
            resolve_search(16, 20_001, "exhaustive")
        with self.assertRaisesRegex(DataError, "1,000 or more optimization"):
            search_simulations(13, "weekly", "auto", 999)
        with self.assertRaisesRegex(DataError, "at most 50,000"):
            search_simulations(1, "weekly", "exhaustive", 50_001)

    def test_classifications_and_paired_error(self):
        selected = np.array([1, 2, 3, 4])
        for offsets, expected, excludes in [
            ([-1, -1, -1, -1], "selected ahead", True),
            ([1, -1, 1, 0], "benchmark ahead, inconclusive", False),
            ([1, 1, 1, 1], "benchmark ahead, interval excludes zero", True),
            ([0, 0, 0, 0], "tied", False),
        ]:
            with self.subTest(expected=expected):
                rates = benchmark_comparison(selected, selected + offsets)
                self.assertEqual(rates["classification"], expected)
                self.assertEqual(rates["excludes_zero"], excludes)
                self.assertEqual(rates["mc_se"], np.std(offsets, ddof=1) / 2)
                self.assertEqual(rates["absolute_difference"], abs(np.mean(offsets)))

    def test_warning_text_for_benchmark_and_single_switch(self):
        compared = benchmark_comparison(np.ones(3), np.full(3, 1.125))
        overall = {"objective": "accuracy", "baselines": {"highest cover": {"difference": compared}}}
        games = {"fixture": {"chosen": "KC", "alternative": "BAL", "negative_increment": True,
                             "delta": {"difference": -0.25}}}
        benchmark, switch = decision_warnings(overall, games)
        self.assertIn("0.1250 picks", benchmark)
        self.assertIn("interval excludes zero", benchmark)
        self.assertIn("switching KC to BAL", switch)
