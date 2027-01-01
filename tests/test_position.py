import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import numpy as np
import test_application
from benchmarks.search import synthetic
from benchmarks.position import study
from pickem import competitive as cp
from pickem.cli import main
from pickem.decision import validate_objective
from pickem.domain import DataError
from pickem.simulate import simulate, exhaustive_scores
from pickem.frontier import surface, pareto
from pickem.policy_archive import V09, archived_policy


class Competitive(unittest.TestCase):
    def test_weights(self):
        common, _ = synthetic(4, 2)
        sc = simulate(*common, 1000, 1)
        w, s = surface(sc)
        for g, v in [("weekly", w), ("weighted:0", s), ("weighted:1", w + s), ("weighted:2", 2 * w + s)]:
            np.testing.assert_allclose(exhaustive_scores(sc, g), v, atol=1e-8)
        self.assertEqual(archived_policy(V09).implementation_version(), V09)
        for bad in ["nan", "inf", "-1"]:
            self.assertEqual(main(["run", "--weekly-weight", bad]), 1)
        with self.assertRaises(DataError):
            validate_objective(common[0], 19, "weighted:2")
        validate_objective(common[0], 19, "weighted:0")

    def test_rank(self):
        def bounds(x, locks=[]):
            return cp.position({0: x, 1: 5, 2: 1}, 0, locks, 1, [3, 1])

        self.assertEqual(bounds(4)["first"], "tie only")
        self.assertEqual(bounds(3)["paid"], [2])
        self.assertTrue(bounds(3)["secured"])
        self.assertEqual(bounds(3)["first"], "unreachable")
        lock = NS(
            status="locked",
            favorite="F",
            underdog="D",
            spread=3,
            cells={i: dict(team=t) for i, t in enumerate(["F", "F", None])},
        )
        self.assertEqual(bounds(4, [lock])["first"], "tie only")
        lock.cells[1]["team"] = "D"
        self.assertEqual(bounds(4, [lock])["first"], "outright possible")

    def test_comparison(self):
        self.assertEqual(pareto([[0, 4], [1, 2], [4, 0], [0, 1]]), ([0, 1, 2], [0, 2]))
        for gap, w, conflict in [(1, 1, False), (2, -2, True)]:
            with patch("pickem.competitive.simulate", wraps=simulate) as sim:
                data = study(4, gap, w)
            self.assertEqual([x.args[-1] for x in sim.call_args_list], [12, 15])
            r = {x["label"]: x for x in data["rows"]}
            self.assertEqual(r["weekly"]["mask"] != r["season"]["mask"], conflict)
            self.assertEqual(r["Recommendation"]["mask"], r["total"]["mask"])
            self.assertEqual(r["total"]["vsT"]["mc_95"], [0, 0])
            self.assertTrue(all(0 <= x[5] <= 1 for x in r["total"]["rivals"]))
            self.assertEqual(r["Weekly endpoint"]["interval"][1], None)


class Offline(unittest.TestCase):
    setUp = test_application.ProfileTests.setUp
    tearDown = test_application.ProfileTests.tearDown
    for key in ("save", "cli", "before_first", "configure", "captures", "mock_provider"):
        locals()[key] = getattr(test_application.ProfileTests, key)

    def test_override(self):
        profile = self.before_first()
        settings = profile.folder / "preferences.json"
        before = settings.read_bytes()
        code, out = self.cli(
            "run",
            "--dry-run",
            "--weekly-weight",
            "2",
            "--optimization-mode",
            "consolidated",
            "--optimization-simulations",
            "1000",
            "--validation-simulations",
            "1000",
            "--simulations",
            "1000",
        )
        self.assertEqual(code, 0, out)
        calls = len(self.calls)
        code, out = self.cli("report", "--weekly-weight", "2", "--markdown")
        self.assertEqual(code, 0, out)
        self.assertIn("Weekly versus season frontier", out)
        self.assertIn("Preference", out)
        self.assertEqual(len(self.calls), calls)
        self.assertEqual(settings.read_bytes(), before)
