"""Synthetic A1 regressions with no operational inputs."""
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from pickem.simulate import Scenarios, optimize
from research import a1
from pickem.domain import DataError


def sample(seed):
    rng = np.random.default_rng(seed)
    outcomes = rng.integers(0, 3, (50, 4))
    tables = [rng.random((50, 5)) for _ in range(4)]
    low = rng.integers(1, 5, (50, 5))
    return Scenarios(outcomes, np.zeros(50), *tables, low, low, low, low, np.zeros(50), (5, 1), (10, 3))


class A1Tests(TestCase):
    def test_later_snapshot_is_rejected_before_simulation(self):
        cutoff = "2025-10-01T12:00:00+00:00"
        run = dict(decision_at=cutoff, week=4, metadata_json=json.dumps(dict(preview=False, source_ids=[1])))
        store = SimpleNamespace(league=SimpleNamespace(my_pick_set=1))
        with patch("research.impact.make_week") as build, patch("research.impact.source_ids", return_value=[2]):
            with self.assertRaisesRegex(DataError, "Source mismatch"):
                a1.reconstruct(store, None, run)
            build.assert_called_once_with(store, 4, cutoff, available_by=cutoff)

    def test_scenarios_shared_and_complete(self):
        sc = sample(12)
        with patch.object(a1, "optimize", wraps=optimize) as calls:
            result = a1.paired_search(sc, "total", [0, 15])
        self.assertEqual(len(calls.call_args_list), 2)
        self.assertTrue(all(c.args[0] is sc for c in calls.call_args_list))
        self.assertEqual(result["exhaustive"]["count"], 16)
        self.assertGreaterEqual(result["gap"], 0)
        again = a1.paired_search(sample(12), "total", [0, 15])
        for method in ("coordinate", "exhaustive"):
            for key in ("mask", "value", "count"):
                self.assertEqual(result[method][key], again[method][key])

    def test_bad_count_and_inferior_optimum_fail(self):
        sc = sample(21)
        masks = sorted(range(16), key=lambda m: sc.values(sc.hits(m), "weekly").mean())
        for mask, count in [(masks[-1], 15), (masks[0], 16)]:
            with patch.object(a1, "optimize", side_effect=[(masks[-1], "C", 9), (mask, "E", count)]):
                with self.assertRaises(ValueError):
                    a1.paired_search(sc, "weekly", [0])

    def test_point_in_time_reconstruction_rejects_wrong_width(self):
        store = SimpleNamespace(query=lambda *args: [{}], identity=(2025, 1))
        with patch.object(
            a1, "reconstruct", return_value=(SimpleNamespace(week=12), [], None, None, None, None, None, None)
        ):
            with self.assertRaises(ValueError):
                a1.frozen(store, None, 4)

    def test_draw_separation_pairing_resume_and_private_files(self):
        calls = []

        def draw(m, n, seed, capture=None):
            sc = sample(seed)
            calls.append((m, n, seed, sc))
            return sc

        models = {m: {"g": np.array([0.5])} for m in a1.CANDIDATES}
        starts = {m: {"highest cover": 0} for m in models}
        game = SimpleNamespace(key="g", favorite="A", underdog="B")
        frozen = (
            {"decision_at": "t"},
            SimpleNamespace(week=12),
            [game] * 4,
            SimpleNamespace(pids=[2]),
            models,
            1,
            draw,
            starts,
        )
        profile = SimpleNamespace(league=None, settings={"relevance": 0.05})
        rel = {"season": {"thresholds": {0.05: {"relevant": [2]}}}}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.multiple(
                a1,
                ROOT=root,
                CACHE=root / "cache",
                CASES={4: (12, 4)},
                SEEDS=(11,),
                inputs=lambda name: nullcontext((profile, None, None)),
                frozen=lambda *args: frozen,
                relevance=lambda *args: rel,
            ), patch.object(a1, "compare", wraps=a1.compare) as compare:
                a1.execute()
                self.assertEqual([(n, s) for _, n, s, _ in calls[1:]], [(6000, 11)] * 5 + [(16000, 12)] * 5)
                for _, _, _, sc in calls[-5:]:
                    self.assertEqual(sum(c.args[0] is sc for c in compare.call_args_list), 77)
                path = root / "exhaustive-search-results.json"
                original = json.loads(path.read_text())
                calls.clear()
                a1.execute()
                self.assertEqual(len(calls), 1)
                self.assertEqual(json.loads(path.read_text()), original)
                self.assertFalse(path.stat().st_mode & 0o077)
                self.assertEqual({p.name for p in root.iterdir()}, {"cache", path.name})
