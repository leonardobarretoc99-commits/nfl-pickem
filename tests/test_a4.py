"""Synthetic A4 tests. No league, network, or database required."""
from types import SimpleNamespace as NS
from unittest import TestCase
import numpy as np

from pickem.domain import League
from pickem.simulate import lookup, paired
from research.a4 import metrics, summarize
from research.a4_engine import (
    condition,
    Paths,
    Policy,
    GOALS,
    stream,
    nfl,
    ranks,
    exhaustive,
    BLANK,
    UNKNOWN,
    DOG,
    FAV,
)
from research.a4_design import aggregate, nested, revealed, reveal, signal, groups, design, quality
from research.a4_stats import diff, pool, factorial
from research.a4_synthetic import scenario


def toy(current=(0, 0, 0), favorite=0.6):
    size = len(current)
    league = League(2025, 0, "test", 0, size, 1, (), 5, (10, 0), (20, 0))
    view = NS(
        week=1,
        people={i: dict(points=x) for i, x in enumerate(current)},
        before=dict.fromkeys(range(size), 0),
    )
    field = NS(pids=list(range(size)), submitted=np.ones(size), accuracy=np.full(size, 0.51))
    return NS(
        league=league,
        view=view,
        field=field,
        own=0,
        others=list(range(1, size)),
        future=[],
        prices=np.array([[favorite, 1 - favorite, 0]]),
    )


def exact(scores, choices):
    paths = Paths(toy(scores), 10, [1])
    paths.events[0][:, 0] = [0] * 6 + [1] * 4
    sc = paths.draw(Policy(np.array([choices]), np.ones((1, len(choices)))))
    return np.array([sc.values(sc.hits(m), "weekly").mean() for m in (0, 1)])


class A4Tests(TestCase):
    def test_analytic_examples(self):
        # Insurmountable lead, then a tied contest where a block guarantees a split.
        for p in [0, 1]:
            np.testing.assert_allclose(exact([3, 0], [p]), [10, 10])
        np.testing.assert_allclose(exact([0, 0], [1]), [5, 4])
        np.testing.assert_allclose(exact([0, 0], [0]), [6, 5])
        # Trailing by one: only fading the leader can earn a share.
        np.testing.assert_allclose(exact([0, 1], [1]), [0, 2])
        np.testing.assert_allclose(exact([0, 1], [0]), [3, 0])
        # Counts suffice for tied opponents. With asymmetric standings identities matter.
        np.testing.assert_allclose(exact([0, 0, 0], [1, 0]), exact([0, 0, 0], [0, 1]))
        np.testing.assert_allclose(exact([0, 1, -2], [1, 0]), [0, 2])
        np.testing.assert_allclose(exact([0, 1, -2], [0, 1]), [3, 0])

    def test_labels_gate_ignores_nfl_and_missing(self):
        game = NS(key="x", favorite="A", underdog="B", spread=2, closes="02")
        actual = NS(
            **vars(game),
            visibility="revealed",
            cells={1: dict(team="B", cell_state="team"), 2: dict(team=None, cell_state="blank")}
        )
        final = NS(games=[actual], issues=[], group={"observed_at": "03"})

        def labels():
            return revealed([game], [1, 2], final, {"x": "02"})

        np.testing.assert_equal(labels(), [[DOG, BLANK]])
        actual.yahoo_winner = "A"
        actual.nfl = {"home_score": 72}
        np.testing.assert_equal(labels(), [[DOG, BLANK]])
        final.group["observed_at"] = "01"
        np.testing.assert_equal(labels(), [[UNKNOWN, UNKNOWN]])
        final.group["observed_at"] = "03"
        actual.cells[2]["cell_state"] = "mask"
        np.testing.assert_equal(labels(), [[UNKNOWN, UNKNOWN]])
        del actual.cells[2]
        np.testing.assert_equal(labels(), [[UNKNOWN, UNKNOWN]])
        self.assertEqual(aggregate(labels()), (None,))

    def test_ordinary_inputs_and_blank_submission(self):
        case = toy()
        case.labels = np.array([[FAV, BLANK]])
        case.models = {
            "M2": np.array([[0.3, 0.4]]),
            "N0": np.array([[0.5, 0.5]]),
            "M1": np.array([[0.6, 0.6]]),
            "M5": np.array([[0.35, 0.45]]),
        }
        first = design(case, False)[0]
        np.testing.assert_equal(first["O4"].submit, [[1, 0]])
        case.labels = np.array([[UNKNOWN, DOG]])
        second = design(case, False)[0]
        for m in case.models:
            np.testing.assert_equal(first[m].favorite, second[m].favorite)
            np.testing.assert_equal(second[m].submit, [[1.0, 1.0]])
        np.testing.assert_equal(second["O4"].favorite, [[0.3, 0.0]])
        case.labels[:] = UNKNOWN
        self.assertNotIn("O4", design(case, False)[0])

    def test_conditional_pmf_and_identity_invariance(self):
        u = np.random.default_rng(42).random((20000, 2))
        a = aggregate(np.array([[FAV, DOG]]))
        b = aggregate(np.array([[DOG, FAV]]))
        self.assertEqual(a, b)
        p = np.array([0.8, 0.2])
        x = condition(p, np.ones(2), a[0], u)
        self.assertAlmostEqual((x[:, 0] == FAV).mean(), 16 / 17, delta=0.006)
        np.testing.assert_equal(x, condition(p, np.ones(2), b[0], u))
        self.assertTrue(np.all((x == FAV).sum(axis=1) == 1))
        x = condition(p, np.array([0.5, 0.8]), (1, 1), u)
        self.assertTrue(np.all((x == BLANK).sum(axis=1) == 1))
        self.assertAlmostEqual((x[:, 0] == FAV).mean(), 0.08 / (0.08 + 0.08), delta=0.012)
        with self.assertRaises(ValueError):
            condition(p, np.ones(2), (0, 1), u)

    def test_nested_signal_and_scoring(self):
        ok = np.ones((4, 8), bool)
        ok[0] = False
        order = nested(ok, np.random.default_rng(2))
        np.testing.assert_equal(order, nested(ok, np.random.default_rng(2)))
        self.assertTrue(set(np.flatnonzero(order < 6)) < set(np.flatnonzero(order < 12)))
        self.assertEqual(int((order < 12).sum()), 12)
        self.assertFalse((order < 24)[0].any())
        prior = Policy(np.array([[0.5, 0.5]]), np.ones((1, 2)))
        labels = np.array([[0, 1]])
        np.testing.assert_equal(signal(prior, labels, 0.75, np.zeros((2, 1, 2))).favorite, [[0.75, 0.25]])
        self.assertEqual(quality(reveal(prior, labels, True).favorite, labels)["brier"], 0)

    def test_threshold_and_full_field(self):
        v = dict(probability=np.array([0.05, 0.01, 0.001]), ahead=np.array([False, False, True]))
        groups_by_name = dict(groups(dict(season=v, weekly=v)))
        np.testing.assert_equal(groups_by_name["season5"], [True, False, False])
        np.testing.assert_equal(groups_by_name["union5"], [True, False, True])
        rng = np.random.default_rng(3)
        scores = rng.integers(0, 10, (60, 8))
        for a, b in zip(ranks(scores, 4), lookup(scores, 0, 4)):
            np.testing.assert_equal(a, b)

    def test_independent_stages_common_outcomes_and_prizes(self):
        seeds = {
            tuple(stream(7, s, r, b))
            for s in ("search", "validation", "final")
            for r in range(3)
            for b in range(10)
        }
        self.assertEqual(len(seeds), 90)
        c = toy()
        paths = Paths(c, 100, stream(7, "final"))
        p = Policy(np.array([[0.4, 0.5]]), np.ones((1, 2)))
        a = paths.draw(p)
        b = paths.draw(reveal(p, np.array([[FAV, BLANK]]), True))
        np.testing.assert_equal(a.outcomes, b.outcomes)
        self.assertEqual((a.weekly_payout, a.season_payout), (b.weekly_payout, b.season_payout))
        np.testing.assert_equal(a.outcomes, Paths(c, 100, stream(7, "final")).draw(p).outcomes)
        self.assertFalse(np.array_equal(a.outcomes, Paths(c, 100, stream(7, "search")).draw(p).outcomes))
        np.testing.assert_equal(
            nfl(np.array([[0.6, 0.2, 0.2]]), np.array([[0.39], [0.44], [0.9]]), True), [[0], [1], [2]]
        )

    def test_exhaustive_push_parity_and_paired_errors(self):
        league = League(2025, 0, "test", 0, 12, 18, (2,), 5, (9, 5, 1), (15, 9, 4))
        c, p = scenario(league, 3)
        c.prices = np.tile([0.35, 0.35, 0.3], (6, 1))
        p = Policy(np.tile(p.favorite, (2, 1)), np.tile(p.submit, (2, 1)))
        sc = Paths(c, 10000, [4]).draw(p)
        result = exhaustive(sc)
        for goal in GOALS:
            true = {m: sc.values(sc.hits(m), goal).mean() for m in range(64)}
            self.assertEqual(list(result[goal]), sorted(true, key=lambda m: -round(true[m], 9))[:10])
            for m, v in result[goal].items():
                self.assertAlmostEqual(v, true[m])
        a, b = metrics(sc, [0, 1])
        summary = summarize(dict(means=a, cross=b), [0, 1], 1)
        case = dict(picks={"total": {"a": [1, 0], "b": [0, 0]}}, worlds={"O4": summary})
        effect = diff(case, "total", "a", "b")
        expected = paired(sc.values(sc.hits(1), "total") / 2, sc.values(sc.hits(0), "total") / 2)
        self.assertAlmostEqual(effect["delta"], expected["difference"])
        self.assertAlmostEqual(effect["se"], expected["mc_se"])
        self.assertEqual(pool([effect])["wins"][1], int(effect["delta"] > 5))
        self.assertEqual(sum(factorial("M2")["interaction"].values()), 0)
