"""Only fictional players, prices, scores and schedules."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

import numpy as np

from pickem.domain import League, utc
from research import a5, a6, a56
from research.a5_exact import examples
from research.a6_skill import estimates, eb_prior


def toy():
    l = League(2030, 0, "fiction", 0, 3, 2, (2,), 5, (4.0, 2.0), (10.0, 2.0))
    field = NS(pids=[0, 1, 2], submitted=np.ones(3), accuracy=np.array([0.51, 0.55, 0.45]))
    return NS(
        id=10,
        league=l,
        field=field,
        order=[0, 1, 2],
        own=0,
        others=[1, 2],
        wins=np.array([57, 65, 45]),
        made=np.array([110.0] * 3),
        view=NS(week=1),
        base=np.array([1, 2, 3]),
        before=np.array([3, 1, 2]),
        prices=np.array([[0.55, 0.43, 0.02], [0.5, 0.5, 0], [0.25, 0.75, 0], [0.5, 0.5, 0]]),
        models={"M1": np.full((4, 2), 0.55)},
        future=[(2, 3), (3, 2)],
        relevant=np.array([True, False]),
        times=[utc("2030-12-01T18:00:00Z") + timedelta(minutes=x) for x in (0, 0, 185, 430)],
    )


class Exact(unittest.TestCase):
    def test_value_of_recourse(self):
        ex = {d["name"]: d["result"] for d in examples()}
        for row in ex.values():
            self.assertGreaterEqual(row["S2"][0] + 1e-12, row["S0"][0])
        self.assertEqual(ex["single"]["S2"][0], 0.5)
        self.assertAlmostEqual(ex["rolling"]["S1"][0], 0.79)
        self.assertEqual(ex["rolling"]["S1"], ex["rolling"]["S2"])
        self.assertAlmostEqual(ex["anticipation"]["S1"][0], 0.7)
        self.assertAlmostEqual(ex["anticipation"]["S2"][0], 0.74)
        self.assertNotEqual(ex["anticipation"]["S1"][1], ex["anticipation"]["S2"][1])
        self.assertAlmostEqual(ex["overlap"]["S2"][0], 0.7)
        self.assertEqual(ex["unreachable"]["S2"][0], 0)
        self.assertAlmostEqual(ex["three"]["S2"][0], 0.396)

    def test_simultaneous_and_unresolved(self):
        c = toy()
        a, b, d = a5.stages(c)
        self.assertEqual(a.group, [0, 1])
        self.assertEqual((b.seen, b.done), ([0, 1], []))
        self.assertEqual(d.done, [0, 1, 2])
        self.assertEqual(a5.stages(c, 5)[2].done, [0, 1])
        c.times[2] = c.times[0] + timedelta(minutes=3)
        self.assertFalse(a5.stages(c)[1].seen)

    def test_invisible_future_has_no_effect(self):
        c = toy()
        y, p = a56.current(c, 1, [123])
        bank = a5.Bank(c, 80, [888], ["F0"])
        s = a5.stages(c)[1]
        seen = a5.observe(s, y[0], p[0])
        first = bank.tables(seen)["F0"]
        y[:] = 1
        p[:, 2:] = -1
        c.market = {"later": dict(probabilities=[1, 0, 0])}
        second = bank.tables(a5.observe(s, y[0], p[0]))["F0"]
        np.testing.assert_equal(first.outcomes, second.outcomes)
        np.testing.assert_equal(first.season_low, second.season_low)
        for prior in range(16):
            ids = a5.pool(s, prior, [0, 15])
            self.assertEqual(len(ids), 4)
            self.assertTrue(all((x ^ prior) & s.mask == 0 for x in ids))
            self.assertEqual(a5.optimize(first, "total", ids, 40), a5.optimize(second, "total", ids, 40))

    def test_reveal_blank_push_and_settlement(self):
        c = toy()
        bank = a5.Bank(c, 125, [39], ["F0"])
        settled = np.array([1, 2, 0, 2])
        p = np.array([[1, -1], [0, 1], [0, 0], [0, 1]])
        sc = bank.tables((settled, p))["F0"]
        self.assertTrue(np.all(sc.outcomes == settled))
        self.assertTrue(np.all(sc.weekly_low[:, 0] == 3))
        np.testing.assert_equal(a5.hits(sc.outcomes, [1])[0], np.full(125, 2))
        self.assertFalse(a5.moved(c, a5.stages(c)[1], (settled, p), 0))
        data = bank.complete((settled, p))[1]
        np.testing.assert_equal(data[0], c.base + [0, 2, 1])

    def test_small_conditional_optimizer_vs_manual_tree(self):
        c = toy()
        c.order = [0, 1]
        c.others = [1]
        c.field.submitted = np.ones(2)
        c.field.accuracy = np.full(2, 0.5)
        c.future = []
        c.prices = np.array([[0.3, 0.7, 0], [0.4, 0.6, 0]])
        c.base = c.before = np.zeros(2, dtype=int)
        c.models = {"M1": np.ones((2, 1))}
        c.league = League(2030, 0, "f", 0, 2, 2, (2,), 5, (1.0, 0.0), (1.0, 0.0))
        bank = a5.Bank(c, 15000, [501], ["F0"])
        v = 0
        for first, weight in enumerate([0.3, 0.7]):
            sc = bank.tables((np.array([first, -2]), np.array([[0], [-2]])))["F0"]
            ids = [1, 3]
            winner = ids[a5.optimize(sc, "weekly", ids, 5000)]
            self.assertEqual(winner, 3 if first == 0 else 1)
            v += weight * sc.values(sc.hits(winner), "weekly").mean()
        self.assertAlmostEqual(v, 0.79, delta=0.01)


class Future(unittest.TestCase):
    def test_skill_and_variation(self):
        c = toy()
        rng = np.random.default_rng(123)
        p = {m: a6.skills(c, 5000, rng, m) for m in a6.WORLDS}
        np.testing.assert_equal(p["F1"], [0.5] * 3)
        self.assertTrue(0.5 < p["F2"][1] < p["F0"][1])
        self.assertGreater(p["F3"][:, 0].std(), 0.01)
        self.assertAlmostEqual(p["F4"][0] - p["F0"][0], 0.02)
        self.assertEqual(a6.loading(c, 3, 2, "F6"), 0.55)
        self.assertTrue(eb_prior(c.wins, c.made) > 0)
        self.assertAlmostEqual(estimates(c.wins, c.made)["F0"][1], 0.55)

    def test_skill_drops_pushes_and_blanks(self):
        cells = {1: dict(team="A", mark="correct"), 2: dict(team=None, mark=None)}
        games = [NS(status=x, cells=cells) for x in ("graded", "push", "locked")]
        w, n = a56.records([NS(games=games)], [1, 2])
        np.testing.assert_equal(n, [1, 0])
        np.testing.assert_equal(w, [1, 0])

    def test_counts_and_unavailable_schedule(self):
        c = toy()
        self.assertEqual(a56.counts(c.league, 1, c.future), 5)
        for invalid in [[(3, 2)], [(2, 3), (3, 1)], [(2, 0), (3, 2)]]:
            with self.assertRaises(ValueError):
                a56.counts(c.league, 1, invalid)
        with self.assertRaises(ValueError):
            a56.check_schedule(dict(observed_at="01", acquired_at="03"), "02")

    def test_shared_outcomes_and_playoff_points(self):
        c = toy()
        c.future = [(3, 2)]
        scores, weekly = a6.future(c, 30000, [32], ["F1"])["F1"]
        self.assertTrue(np.all(weekly == 0))
        self.assertTrue(np.all(scores <= 2))
        self.assertAlmostEqual(scores.mean(), 0.975, delta=0.012)
        self.assertGreater(np.corrcoef(scores.T)[0, 1], 0.10)
        c.future = [(2, 2)]
        scores2, weekly = a6.future(c, 30000, [32], ["F1"])["F1"]
        np.testing.assert_equal(scores, scores2)
        self.assertGreater(np.mean(weekly), 0)
        c.field.submitted[1] = 0
        scores, _ = a6.future(c, 100, [45], ["F0"])["F0"]
        self.assertTrue(np.all(scores[:, 1] == 0))

    def test_streams_pairing_and_covariance(self):
        c = toy()
        streams = [tuple(a56.seed(7, s, r, b)) for s in a56.STAGES for r in range(2) for b in range(5)]
        self.assertEqual(len(set(streams)), len(streams))
        key = a56.seed(c.id, "final")
        first, second = list(a6.draw(c, 200, key, ["F0", "F1"]))
        np.testing.assert_equal(first[1].outcomes, second[1].outcomes)
        np.testing.assert_equal(first[1].weekly_low, second[1].weekly_low)
        np.testing.assert_equal(first[2], next(a6.draw(c, 200, key, ["F0"]))[2])
        a = np.arange(20.0) ** 2
        values = np.stack([a, 0.7 * a], axis=1)[:, :, None]
        row = a56.finish(["a", "b"], *a56.moments(values), len(a))
        d, se = a56.delta(row, "a", "b", 0)
        self.assertAlmostEqual(d, 0.3 * a.mean())
        self.assertAlmostEqual(se, 0.3 * a.std(ddof=1) / np.sqrt(len(a)))

    def test_recovery(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "a5.json"
            with self.assertRaises(InterruptedError):
                a56.cached(path, Mock(side_effect=InterruptedError))
            self.assertFalse(path.exists())
            a56.cached(path, lambda: [3])
            self.assertEqual(a56.cached(path, Mock(side_effect=AssertionError)), [3])
            self.assertFalse(path.stat().st_mode & 0o077)

    def test_monday_increment_respects_tie_mass(self):
        from research.a5_last import extra
        from pickem.simulate import tie_range
        from pickem.opponent_relevance import payout

        gaps = np.random.default_rng(20).integers(-2, 4, (200, 7))
        scores = np.column_stack((np.zeros(len(gaps)), gaps))
        awards = (50, 30, 20)
        v = payout(*tie_range(scores, 0), awards)
        scores[:, 0] += 1
        np.testing.assert_allclose(extra(gaps, awards), payout(*tie_range(scores, 0), awards) - v)

    def test_policy_identical_when_no_second_lock(self):
        c = toy()
        c.times = [c.times[0]] * 4
        fit = dict(selected={g: {"F0": 3} for g in a56.GOALS})
        result = a5.experiment(c, fit, ["F0"], "main", {}, 2, 2, 20)
        self.assertEqual(a56.delta(result["worlds"]["F0"], "F0totalevery", "F0totalstatic"), (0.0, 0.0))
        self.assertTrue(np.all(np.array(result["counts"]) == 0))
