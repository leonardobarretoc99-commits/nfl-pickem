"""Synthetic A3 scorer, sampling, validation and paired effect checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import numpy as np
from pickem.simulate import Scenarios, optimize
from research.a3 import cached, seed, STAGES, rank
from research.a3_eval import methods, cost, choose, batches, final, select, reference


def sample(n, stream):
    rng = np.random.default_rng(stream)
    a = rng.integers(0, 3, (n, 7))
    scores = [rng.random((n, 8)) for _ in range(4)]
    lo = np.ones((n, 8), dtype=int)
    return Scenarios(a, np.zeros(n), *scores, lo, lo, lo, lo, rng.random(n), (7, 2), (10, 5))


class A3Tests(TestCase):
    def test_top_matches_enumeration_and_production(self):
        sc = sample(71, 11)
        result = rank(sc, "total", 20)
        expected = sorted(range(128), key=lambda x: -sc.values(sc.hits(x), "total").mean())
        self.assertEqual(expected[:20], [x for x, _ in result["top"]])
        self.assertEqual(expected[0], optimize(sc, "total", [], search="exhaustive")[0])
        sc.outcomes[:] = 2
        self.assertEqual([x for x, _ in rank(sc, "total", 5)["top"]], list(range(5)))
        self.assertEqual(choose([4, 1], {4: 3, 1: 3}), 1)

    def test_nonoverlap(self):
        streams = [
            seed(i, stage, k, j) for i in (4, 16) for stage in STAGES for k in range(20) for j in range(20)
        ]
        self.assertEqual(len(streams), len(set(streams)))
        self.assertEqual(
            list(batches(4, "validation", 1, 25000)), list(batches(4, "validation", 1, 50000))[:5]
        )

    def test_pool_and_cost(self):
        entry = dict(generation=2, rows={"total": dict(top=[[2, 4], [5, 1]], scoring=3, retention=0.5)})
        d = {"1x20000": [entry], "2x10000": [entry] * 2, "4x5000": [entry] * 4}
        ps = methods(d, "total", {2, 6})
        self.assertEqual(ps["C5+"]["ids"], [2, 5, 6])
        self.assertEqual(ps["B4"]["duplicates"], 3)
        self.assertEqual(ps["D4"]["raw"], 8)
        self.assertAlmostEqual(cost(dict(ps["D4"], selection=1, validation=3)), 26 + ps["D4"]["dedup"])
        self.assertEqual(ps["A"]["retention"], 0)

    def test_pipeline_common_draws_and_no_database(self):
        def tiny(i, stage, k, end):
            for j in range(2):
                yield seed(i, stage, k, j), 40, end * (j + 1) // 2

        def draw(m, n, s):
            return sample(n, s)

        entry = dict(generation=2, rows={"total": dict(top=[[2, 4], [5, 1]], scoring=3, retention=0.5)})
        searches = {"1x20000": [entry], "2x10000": [entry] * 2, "4x5000": [entry] * 4}
        with patch("research.a3_eval.batches", tiny), patch("sqlite3.connect", side_effect=AssertionError):
            selected = select(5, "M1", 0, searches, draw, {"cover": 6})
            self.assertEqual(selected["rows"]["total"]["A"]["validation"], 0)
            ref = reference(5, "M1", 0, draw, {"total": [2, 5, 6]})
            fixed = ref["refs"].copy()
            both = {m: {"0": selected} for m in ("M1", "M2")}
            a = final(5, "M1", 0, draw, both, ref)
            self.assertEqual(a["effects"], final(5, "M1", 0, draw, both, ref)["effects"])
            self.assertEqual(ref["refs"], fixed)
            self.assertTrue(set(ref["seeds"]).isdisjoint(a["seeds"]))
            self.assertEqual(a["effects"]["total"]["mean/A"]["se"], 0)
            for k in (2, 5, 6):
                diffs = []
                for s in a["seeds"]:
                    sc = sample(40, s)
                    diffs.extend(sc.values(sc.hits(fixed["total"]), "total") - sc.values(sc.hits(k), "total"))
                estimate = a["effects"]["total"][f"ref/{k}"]
                self.assertAlmostEqual(estimate["delta"], np.mean(diffs))
                self.assertAlmostEqual(estimate["se"], np.std(diffs, ddof=1) / np.sqrt(80))

    def test_recovery(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint"
            with self.assertRaises(ValueError):
                cached(path, Mock(side_effect=ValueError))
            self.assertFalse(path.exists())
            fn = Mock(return_value=[1, 2])
            self.assertEqual(cached(path, fn), cached(path, fn))
            fn.assert_called_once()
            self.assertFalse(path.stat().st_mode & 0o077)
