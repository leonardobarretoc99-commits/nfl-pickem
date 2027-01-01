"""Synthetic checks for the offline opponent study. No profile or league database required."""
from math import log
from types import SimpleNamespace
import unittest

import numpy as np

from pickem.domain import DataError
from pickem.opponent_features import Example
from pickem.opponent_models import predictions
from pickem.opponents import train
from research.behavior import count_tail, team_residual
from research.comparison import assign_groups, counts
from research.forecast import add_terms, available, observations, predict
from research.decisions import consistent_gain
from research.impact import CANDIDATES, compare, situations


CUTOFF = "2025-09-22T10:00:00Z"


def example(week, outcome=1, public=0.7):
    game = SimpleNamespace(key="g", favorite="KC", underdog="BAL", national_fav=public, nfl=None, spread=5)
    common = dict(
        home=1.0,
        spread=0.5,
        consensus=log(public / (1 - public)) if public else 0.0,
        no_public=float(public is None),
    )
    return Example(week, game, (1, 2), CUTOFF, None, {}, common, {1: {}, 2: {}}, {2: outcome}, CUTOFF)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.field = train([1, 2], [])
        self.history = [example(1), example(2, 0, 0.4)]

    def test_training_label_requires_earlier_period_and_known_acquisition(self):
        ex = example(2)
        self.assertTrue(available(3, CUTOFF, ex))
        self.assertFalse(available(2, CUTOFF, ex))
        self.assertFalse(available(1, CUTOFF, ex))
        for ex.label_at in (None, "2025-09-22T10:00:01Z"):
            self.assertFalse(available(3, CUTOFF, ex))
        with self.assertRaises(DataError):
            predict([example(1), example(1)], self.field, [example(3)], 1)

    def test_competitive_terms_require_complete_opening_positions(self):
        ex = example(3, public=0.4)
        add_terms(ex, {1: 10}, 4)
        self.assertNotIn("pressure", ex.people[2])
        add_terms(ex, {1: 10, 2: 1}, 0)
        self.assertNotIn("pressure", ex.people[2])
        add_terms(ex, {1: 10, 2: 1}, 4)
        self.assertEqual(ex.people[1]["pressure"], 0)
        self.assertEqual(ex.people[2]["pressure"], 2)
        self.assertAlmostEqual(ex.people[2]["pressure_consensus"], 2 * log(0.4 / 0.6))
        self.assertEqual(ex.common["hinge"], 0)
        self.assertEqual(ex.common["venue_line"], 0.5)

    def test_production_probabilities_and_blend_ignore_test_outcome(self):
        test = [example(3), example(3, 0)]
        pairs, probs = predict(self.history, self.field, test, 1)
        self.assertEqual([pid for _, pid in pairs], [2, 2])
        production, _ = predictions(self.history, test, 1, ["pooled-history"])
        np.testing.assert_allclose(probs["M1"], self.field.choices(0.7)[1])
        np.testing.assert_allclose(probs["M2"], production[0][2]["pooled-history"])
        np.testing.assert_allclose(probs["M8"], 0.75 * probs["M2"] + 0.25 * 0.7)
        for values in probs.values():
            self.assertEqual(values[0], values[1])
            self.assertTrue(0 < values[0] < 1)

    def test_unavailable_public_share_excludes_national_and_blend(self):
        pairs, estimates = predict(self.history, self.field, [example(3, public=None)], 1)
        (row,) = observations(pairs, estimates, self.field)
        self.assertNotIn("M0", row.probabilities)
        self.assertNotIn("M8", row.probabilities)
        self.assertEqual(row.probabilities["M1"], self.field.favorite[1])
        self.assertIn("M2", row.probabilities)
        self.assertEqual(counts([row], "M0"), [0] + [None] * 6)

    def test_relevance_uses_latest_eligible_game_specific_pilot(self):
        (row,) = observations([(example(3), 2)], {"M0": [0.7]}, self.field)

        def pilot(at, label, week=3, key="g"):
            return dict(week=week, at=at, games=[(key,)], groups={"season": [label]})

        assign_groups(
            [row],
            [
                pilot("2025-09-22T09:00:00Z", 2),
                pilot(CUTOFF, 3, week=4),
                pilot(CUTOFF, 4, key="other"),
                pilot("2025-09-22T10:00:01Z", 5),
                pilot("2025-09-21T10:00:00Z", 6),
            ],
        )
        self.assertEqual(row.evidence["pilot"], {"season": [2]})

    def test_count_distribution_includes_blank_but_share_uses_submissions(self):
        ex = example(3)
        ex.pids = (1, 2, 3)
        ex.people[3] = {}
        ex.outcome[3] = None
        rows = list(observations([(ex, 2), (ex, 3)], {"M1": [0.8, 0.2]}, train(ex.pids, [])))
        rows[0].submission, rows[1].submission = 1.0, 0.5
        n, mae, rmse, bias, loss, coverage, width = counts(rows, "M1")
        self.assertEqual((n, coverage, width), (1, 1, 2))
        self.assertAlmostEqual(mae, 0.4)
        self.assertAlmostEqual(rmse, 0.4)
        self.assertAlmostEqual(bias, -0.4)
        self.assertAlmostEqual(loss, -log(0.74))

    def test_team_screen_uses_conditional_probabilities(self):
        items = [(1, 0.9, 0.5, week) for week in range(3)]
        self.assertEqual(team_residual(items), (3, 1.5, 1.5, 0.75))
        self.assertAlmostEqual(count_tail(items), 0.25)

    def test_latest_case_after_retry_at_previous_width(self):
        runs = [dict(week=3, width=width, id=i) for i, width in enumerate([8, 7, 8])]
        store = SimpleNamespace(identity=(2025, 1), query=lambda sql, args: runs)
        self.assertEqual([r["id"] for r in situations(store)], [1, 2])

    def test_cross_evaluation_requires_strict_lower_bound_in_every_world(self):
        result = {"matrix": {world: {"M2": [10, 2, 1, 3]} for world in CANDIDATES}}
        self.assertTrue(consistent_gain(result, "M2"))
        result["matrix"]["Shift"]["M2"][2] = 0
        self.assertFalse(consistent_gain(result, "M2"))

    def test_paired_draws_and_percentage_point_units(self):
        draws = [np.array([0.0, 1.0, 0.0, 1.0]), np.array([1.0, 1.0, 0.0, 1.0])]
        sc = SimpleNamespace(hits=lambda mask: draws[mask], values=lambda hits, obj: hits)
        self.assertEqual(compare(sc, 1, 0, "weekly-first"), [75.0, 25.0, -24.0, 74.0])
        self.assertEqual(compare(sc, 0, 0, "season-prize"), [50.0, 0.0, 0.0, 0.0])
        self.assertAlmostEqual(compare(sc, 1, 0, "total")[1], 0.25)
