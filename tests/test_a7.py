import unittest
import numpy as np
from research.a7_design import describe, setup, state, synthetic, invented, SCHEDULE
from research.a7_search import draw, world, packed, discover, pareto, validation, choose
from research.a4_engine import exhaustive


def example(name="grid2"):
    d = synthetic(
        dict(regular=18, playoffs=[6, 4, 2, 1], accuracy=[0.5] * 15, prizes=[4, 2], final=[10, 3]), name
    )
    c = setup(d)
    return d, c, invented(d, c, name)


class Position(unittest.TestCase):
    def test_constraints(self):
        for name in SCHEDULE:
            d, c, rows = example(name)
            for r in rows:
                np.testing.assert_array_equal(np.add(r["before"], r["w"]), r["s"])
                self.assertLessEqual(max(r["w"]), d["settled"])
            if c.view.week > 18:
                self.assertFalse(any(c.league.payout(c.view.week)))
        d, c, rows = example()
        r = rows[0]
        d["weekly"] = r["w"]
        with self.assertRaises(ValueError):
            state(d, "bad", rows[-2]["w"], r["s"], "modified")
        with self.assertRaises(ValueError):
            state(d, "bad", [d["settled"] + 1] * 15, r["s"])
        with self.assertRaises(ValueError):
            state(d, "bad", r["w"], [0] * 15)
        d["locked"] = 1
        with self.assertRaises(ValueError):
            setup(d)

    def test_ties(self):
        a = describe([4, 7, 4, 3], 2, [5, 1])
        self.assertEqual((a["gap"], a["second"], a["rank"], a["ties"], a["reachable"]), (-3, 0, 2, 1, [2]))
        self.assertTrue(describe([8, 4, 3], 2, [1])["safe"])

    def test_front(self):
        f, h = pareto([[0, 5], [2, 1], [4, 0], [1, 1], [0, 5]])
        self.assertEqual(set(f), {0, 1, 2, 4})
        self.assertEqual(len(h), 2)

    def test_packed(self):
        d, c, rows = example("grid5")
        bank = draw(c, 600, [707, 1])
        sc = world(c, bank, rows[8])
        values = packed(sc, ["weekly", "season", "total"])
        for j, (goal, scores) in enumerate(exhaustive(sc).items()):
            for mask, v in scores.items():
                self.assertAlmostEqual(v, values[mask, j])
        fit = discover(sc, True)
        choose(fit, validation(sc, fit))
        self.assertTrue(set(fit["front"]) <= set(fit["ids"]))
        self.assertTrue(set(fit["supported"]) <= set(fit["efficient"]))
        self.assertEqual(sorted(fit["breaks"]), fit["breaks"])

    def test_one_game(self):
        d, c, rows = example("final")
        scores = [10, 9] + [0] * 13
        y = np.array([[0], [1], [2]])
        a = np.zeros((3, 15), int)
        a[0, 1] = 1
        for gap, better in [(1, 0), (-1, 1)]:
            scores[0] = 9 + gap
            sc = world(c, (y, a, a, np.zeros(3)), dict(w=[0] * 15, s=scores))
            self.assertEqual(packed(sc, ["total"]).argmax(), better)
            self.assertEqual(sc.hits(1)[-1], 0)


class Evaluation(unittest.TestCase):
    def test_capture_flags_and_signed_cost(self):
        from research.a7_stats import ratio, trade

        self.assertEqual(ratio([3, 0], [0, 0])[0], None)
        self.assertIn("negative", ratio([3, 0], [-2, 0])[1])
        self.assertIn("uncertain", ratio([3, 0], [2, 3])[1])
        self.assertEqual(ratio([3, 0], [2, 0]), (1.5, ["outside"]))
        r = dict(
            picks=dict(weekly=0, season=1, total=2),
            eval=dict(
                names=[0, 1, 2], means=[[4, 0, 104], [0, 6, 106], [2, 1, 103]], cov=np.zeros((3, 3, 3))
            ),
        )
        t = trade(r)
        self.assertEqual(t["Wcapture"], 0.5)
        self.assertAlmostEqual(t["Scapture"], 1 / 6)
        self.assertEqual(t["Scost"][0], -3)

    def test_common_paths_and_metrics(self):
        from research.a7_eval import scores, relevance
        from research.a56 import moments, finish, delta

        d, c, rows = example()
        bank = draw(c, 500, [707, 1, 2, 3])
        same = draw(c, 500, [707, 1, 2, 3])
        for a, b in zip(bank, same):
            np.testing.assert_array_equal(a, b)
        self.assertFalse(np.array_equal(bank[0], draw(c, 500, [707, 1, 2, 4])[0]))
        sc = world(c, bank, rows[0])
        v = scores(sc, [0, 1])
        for k, g in enumerate(["weekly", "season", "total", "weekly-first", "season-first"]):
            np.testing.assert_allclose(v[:, 1, k], sc.values(sc.hits(1), g))
        a, b = moments(v)
        stats = finish([0, 1], a, b, 500)
        dv = v[:, 1, 2] - v[:, 0, 2]
        np.testing.assert_allclose(
            delta(stats, 1, 0), [dv.mean(), dv.std(ddof=1) / np.sqrt(500)], atol=1e-10
        )
        np.testing.assert_allclose(relevance(np.array([[1, 1, 0]]), np.array([0]), [1, 0]), [1, 0])

    def test_frontier_weights_and_scopes(self):
        from research.a7_design import controlled

        d, c, rows = example("grid5")
        d.update(weekly=rows[0]["w"], season=rows[0]["s"])
        controls = {r["name"]: r for r in controlled(d, c)}
        self.assertEqual(sorted(controls["consensus"]["s"]), sorted(controls["contrary"]["s"]))
        for rank in [2, 3, 6, 11]:
            pos = describe(controls[f"rank{rank}"]["s"], 5, [1, 1])
            self.assertEqual((pos["rank"], pos["gap"]), (rank, -2))
        v = np.array([[0, 5], [1, 1], [2, 4], [4, 0]])
        f = choose(dict(ids=[0, 1, 2, 3], pools={}, front=[]), v)
        self.assertEqual(f["breaks"], [0.5, 2.0])
        self.assertEqual(f["supported"], [0, 2, 3])

    def test_horizon_boundaries(self):
        from research.a7_eval import diagnostics, risk

        for name in SCHEDULE:
            d, c, rows = example(name)
            self.assertEqual(len(rows), len(set(r["name"] for r in rows)))
            if name == "pair":
                self.assertEqual(c.horizon, 2)
        d, c, rows = example("final")
        bank = draw(c, 100, [707, 15])
        r = rows[0]
        diagnostics(c, r, bank, [0, 1])
        risk(r, bank, 0)
        self.assertEqual(sum(r["sdist"].values()), 100)
        self.assertTrue(r["spos"]["safe"])
        self.assertEqual(r["wpos"]["reachable"], [])
        self.assertEqual(r["style"]["1"]["dogs"], 1)
        self.assertTrue(np.all(world(c, bank, r).objective_table("weekly") == 0))
