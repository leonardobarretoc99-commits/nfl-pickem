"""A2 research checks on in-memory scenarios only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import numpy as np

from pickem.simulate import Scenarios
from research.a2 import budgets, cached, prefix, search, seed, STAGES
from research.a2_eval import batches, candidates, estimate, moments, reference, final
from research.a2_report import distances, thresholds


def scenario(n, s):
    rng = np.random.default_rng(s)
    return Scenarios(
        rng.integers(0, 3, (n, 3)),
        np.zeros(n),
        *[rng.random((n, 4)) for _ in range(4)],
        *([None] * 4),
        rng.random(n),
        (4, 2),
        (10, 5)
    )


class A2Tests(TestCase):
    def test_streams(self):
        seeds = [seed(i, t, j) for i in (4, 7, 16) for t in STAGES for j in range(30)]
        self.assertEqual(len(set(seeds)), len(seeds))
        blocks = list(batches(4, "final", 250000))
        self.assertEqual(sum(n for _, n, _ in blocks), 250000)
        self.assertTrue({6000, 12000, 16000, 50000, 100000, 250000} <= {n for _, _, n in blocks})
        self.assertLessEqual(max(n for _, n, _ in blocks), 10000)

    def test_nested_and_reproducible(self):
        sc = scenario(120, seed(4, "search", 0))
        short = prefix(sc, 40)
        self.assertTrue(np.shares_memory(short.outcomes, sc.outcomes))
        for mask in range(8):
            np.testing.assert_equal(
                short.values(short.hits(mask), "total"), sc.values(sc.hits(mask), "total")[:40]
            )
        a = search(short, "total", [0], 40)["exhaustive"]
        b = search(prefix(scenario(120, seed(4, "search", 0)), 40), "total", [0], 40)["exhaustive"]
        self.assertEqual(a["count"], 8)
        self.assertEqual(a["mask"], b["mask"])
        self.assertEqual(a["value"], b["value"])
        self.assertIn(50000, budgets(14))
        self.assertNotIn(50000, budgets(15))
        self.assertEqual(max(budgets(16)), 20000)

    def test_paired_negative(self):
        a = np.arange(8.0)
        b = a + np.arange(8.0) ** 2
        stats = moments(a[:3], b[:3]) + moments(a[3:], b[3:])
        v = estimate(stats, 8)
        self.assertLess(v["regret"], 0)
        self.assertAlmostEqual(v["regret"], (a - b).mean())
        self.assertAlmostEqual(v["se"], (a - b).std(ddof=1) / np.sqrt(8))
        self.assertAlmostEqual(v["independent"], np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 8))
        self.assertEqual(thresholds([-4, 1, 10], [1, 5, 10]), [2, 2, 3])

    def test_distances(self):
        self.assertEqual(distances([0, 3, 3, 7]), [2, 2, 3, 0, 1, 1])

    def test_private_resume(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "block.json"
            fn = Mock(return_value={"x": 3})
            self.assertEqual(cached(path, fn), cached(path, fn))
            fn.assert_called_once()
            self.assertFalse(path.stat().st_mode & 0o077)

    def test_shared_scenarios_and_fixed_reference(self):
        d = dict(
            run=5,
            benchmarks={"M1": {"highest cover": 0, "other": 2}},
            fits={"M1": [dict(rows={"total": {"6000": dict(exhaustive=dict(mask=1))}})] * 2},
        )
        self.assertEqual(candidates(d, "total"), [0, 1, 2])
        draw = Mock(side_effect=lambda m, n, s: scenario(n, s))
        with patch("research.a2_eval.N", 40), patch("sqlite3.connect", side_effect=AssertionError):
            ref = reference(d, "M1", draw)
            best = ref["rows"]["total"]["reference"]
            result = final(d, "M1", draw, ref)
        self.assertEqual(draw.call_count, 2)
        sc = scenario(40, seed(5, "final", 0))
        self.assertEqual(ref["rows"]["total"]["reference"], best)
        for k, v in result["rows"]["total"]["scores"].items():
            diff = sc.values(sc.hits(best), "total") - sc.values(sc.hits(int(k)), "total")
            self.assertAlmostEqual(v["regret"], diff.mean())
            self.assertAlmostEqual(v["se"], diff.std(ddof=1) / np.sqrt(40))
